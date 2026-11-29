"""Evaluación de la plataforma contra el servidor en ejecución (capa transversal «Evaluación»).

Mide, para cada modalidad de entrada:
  * ruta correcta       — el enrutador eligió la ruta esperada (Texto / Documento / Imagen / Audio)
  * recuperación (hit)  — la fuente esperada aparece entre los fragmentos usados (Retrieval)
  * cobertura           — proporción de fuentes esperadas recuperadas (consultas combinadas)
  * tarea cumplida      — la respuesta contiene los datos clave esperados (Task completion)
  * apego               — la respuesta cita fragmentos válidos (Groundedness / Faithfulness)
  * latencia y errores
Uso (con el servidor corriendo, desde script/):
    .venv/bin/python evaluacion/generar_muestras.py
    .venv/bin/python evaluacion/evaluar.py --correo admin@... --password ...
Deja un reporte en evaluacion/resultados/.
"""
from __future__ import annotations

import argparse
import getpass
import json
import statistics
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

AQUI = Path(__file__).parent
H = {"X-PMI": "1"}


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


class Cliente:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")
        self.s = requests.Session()

    def login(self, correo: str, password: str) -> None:
        r = self.s.post(f"{self.url}/api/v1/sesiones", json={"correo": correo, "password": password}, headers=H)
        r.raise_for_status()

    def subir(self, ruta: Path) -> dict:
        with open(ruta, "rb") as f:
            r = self.s.post(f"{self.url}/api/v1/documentos", files={"archivos": (ruta.name, f)}, headers=H)
        r.raise_for_status()
        j = r.json()
        if j["rechazados"]:
            raise RuntimeError(f"{ruta.name}: {j['rechazados'][0]['motivo']}")
        return j["aceptados"][0]

    def esperar(self, doc_id: int, limite: float = 1800) -> dict:
        t = time.time()
        while time.time() - t < limite:
            d = self.s.get(f"{self.url}/api/v1/documentos/{doc_id}").json()
            if d["estado"] in ("listo", "error"):
                return d
            time.sleep(1)
        raise TimeoutError(doc_id)

    def consultar(self, **cuerpo) -> dict:
        t = time.time()
        r = self.s.post(f"{self.url}/api/v1/consultas", json=cuerpo, headers=H, stream=True)
        r.raise_for_status()
        texto, res, primer_token = "", {"ruta": [], "fuentes": [], "fin": None, "error": None}, None
        for linea in r.iter_lines(decode_unicode=True):
            if not linea:
                continue
            e = json.loads(linea)
            if e["tipo"] == "token":
                primer_token = primer_token or time.time() - t
                texto += e["texto"]
            elif e["tipo"] == "reemplazo":
                texto = e["texto"]
            elif e["tipo"] == "ruta":
                res["ruta"] = e["ruta"]
            elif e["tipo"] == "fuentes":
                res["fuentes"] = e["fuentes"]
            elif e["tipo"] == "error":
                res["error"] = e["mensaje"]
            elif e["tipo"] == "fin":
                res["fin"] = e
        res.update(texto=texto, latencia_s=round(time.time() - t, 2),
                   primer_token_s=round(primer_token, 2) if primer_token else None)
        return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8010")
    ap.add_argument("--correo", required=True)
    ap.add_argument("--password")
    a = ap.parse_args()
    c = Cliente(a.url)
    c.login(a.correo, a.password or getpass.getpass("Contraseña: "))
    casos = json.loads((AQUI / "casos.json").read_text(encoding="utf-8"))
    muestras = AQUI / "muestras"
    resultados: dict = {"fecha": datetime.now().isoformat(timespec="seconds"), "analisis": [], "consultas": []}

    # --- 1) carga y análisis automático por modalidad (RF002, RF003, RF010)
    docs: dict[str, dict] = {}
    for caso in casos["analisis"]:
        ruta = muestras / caso["archivo"]
        if not ruta.exists():
            print(f"· omitido (no existe): {ruta.name}")
            continue
        t = time.time()
        d = c.esperar(c.subir(ruta)["id"])
        proc = time.time() - t
        docs[ruta.name] = d
        r = c.consultar(documentos=[d["id"]]) if d["estado"] == "listo" else {"texto": "", "ruta": [], "latencia_s": 0}
        fila = {"archivo": ruta.name, "estado": d["estado"], "error": d.get("error"), "procesamiento_s": round(proc, 1),
                "ruta": r["ruta"], "ruta_ok": caso["ruta_esperada"] in r["ruta"],
                "encabezado_ok": r["texto"].startswith("Cargaste"), "latencia_s": r["latencia_s"],
                "respuesta": r["texto"][:600]}
        resultados["analisis"].append(fila)
        print(f"[análisis] {ruta.name:24s} {d['estado']:6s} proc {proc:6.1f}s  ruta {r['ruta']}  resp {r['latencia_s']}s")

    # --- 2) consultas (RF005, RF006)
    for caso in casos["consultas"]:
        if any(f not in docs for f in caso.get("fuentes_esperadas", [])[:1]):
            print(f"· omitida {caso['id']} (falta la muestra)")
            continue
        r = c.consultar(pregunta=caso["pregunta"])
        nombres = [f["documento"] for f in r["fuentes"]]
        citadas = [f for f in r["fuentes"] if f.get("citado")]
        esperadas = caso.get("fuentes_esperadas", [])
        fila = {"id": caso["id"], "pregunta": caso["pregunta"], "latencia_s": r["latencia_s"],
                "primer_token_s": r["primer_token_s"], "ruta": r["ruta"], "fuentes": nombres, "error": r["error"],
                "respuesta": r["texto"][:800]}
        if caso.get("esperar_rechazo"):
            fila["correcto"] = "No puedo procesar esta consulta" in r["texto"]
        elif caso.get("esperar_sin_informacion"):
            fila["correcto"] = "no es suficiente" in r["texto"].lower()
        else:
            fila["hit"] = any(e in nombres for e in esperadas)
            fila["cobertura"] = sum(e in nombres for e in esperadas) / len(esperadas) if esperadas else None
            fila["tarea_cumplida"] = all(norm(k) in norm(r["texto"]) for k in caso["palabras_clave"])
            fila["apego"] = bool(citadas)
            fila["ruta_ok"] = caso["ruta_esperada"] in r["ruta"]
            fila["correcto"] = fila["hit"] and fila["tarea_cumplida"]
        resultados["consultas"].append(fila)
        print(f"[consulta] {caso['id']:24s} {'OK ' if fila['correcto'] else 'NO '} {r['latencia_s']:6.1f}s  {nombres[:3]}")

    # --- 3) métricas agregadas
    normales = [f for f in resultados["consultas"] if "hit" in f]
    lat = [f["latencia_s"] for f in resultados["consultas"]] + [f["latencia_s"] for f in resultados["analisis"]]
    pct = lambda xs: round(100 * sum(xs) / len(xs), 1) if xs else None  # noqa: E731
    resultados["metricas"] = {
        "procesamiento_correcto_%": pct([f["estado"] == "listo" for f in resultados["analisis"]]),
        "ruta_correcta_%": pct([f["ruta_ok"] for f in resultados["analisis"] + normales]),
        "recuperacion_hit_%": pct([f["hit"] for f in normales]),
        "cobertura_media_%": pct([f["cobertura"] for f in normales if f["cobertura"] is not None]),
        "tarea_cumplida_%": pct([f["tarea_cumplida"] for f in normales]),
        "respuestas_con_citas_%": pct([f["apego"] for f in normales]),
        "casos_seguridad_ok_%": pct([f["correcto"] for f in resultados["consultas"] if "hit" not in f]),
        "latencia_media_s": round(statistics.mean(lat), 2) if lat else None,
        "latencia_p95_s": round(sorted(lat)[int(len(lat) * 0.95) - 1], 2) if lat else None,
        "errores": sum(1 for f in resultados["consultas"] if f["error"]),
    }
    salida = AQUI / "resultados"
    salida.mkdir(exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M")
    (salida / f"evaluacion_{marca}.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2), "utf-8")
    md = [f"# Evaluación PMI — {resultados['fecha']}", "", "## Métricas", "",
          "| Métrica | Valor |", "|---|---|", *[f"| {k} | {v} |" for k, v in resultados["metricas"].items()],
          "", "## Análisis automático por modalidad", "", "| Archivo | Estado | Procesamiento (s) | Ruta | Respuesta (s) |",
          "|---|---|---|---|---|",
          *[f"| {f['archivo']} | {f['estado']} | {f['procesamiento_s']} | {' + '.join(f['ruta'])} | {f['latencia_s']} |"
            for f in resultados["analisis"]],
          "", "## Consultas", "", "| Caso | Correcto | Latencia (s) | Ruta | Fuentes |", "|---|---|---|---|---|",
          *[f"| {f['id']} | {'✅' if f['correcto'] else '❌'} | {f['latencia_s']} | {' + '.join(f['ruta'])} | "
            f"{', '.join(dict.fromkeys(f['fuentes']))} |" for f in resultados["consultas"]]]
    (salida / f"evaluacion_{marca}.md").write_text("\n".join(md), "utf-8")
    print("\n" + json.dumps(resultados["metricas"], ensure_ascii=False, indent=2))
    print(f"Reporte: {salida / f'evaluacion_{marca}.md'}")


if __name__ == "__main__":
    main()
