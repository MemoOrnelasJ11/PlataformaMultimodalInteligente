"""Prepara el conjunto de datos para el ajuste fino (LoRA) del modelo único.

Idea («un poquito de fine-tuning»): no se entrena desde cero. Se toma el modelo de Hugging Face y se
le enseña, con pocos ejemplos, el ESTILO de respuesta que queremos (resúmenes claros, en español, que
citan sus fuentes). Los ejemplos salen de la propia plataforma con un humano en el ciclo:

  1. Usa la plataforma normalmente y marca con 👍 las respuestas que te gusten.
  2. Este script toma esas respuestas (con el prompt exacto que las produjo) y arma train/valid.jsonl.
  3. Opcional: agrega ejemplos escritos a mano en finetuning/data/manual.jsonl (mismo formato).
  4. ./entrenar.sh entrena el adaptador LoRA y lo deja en finetuning/adapters/.

Uso (desde script/):  .venv/bin/python finetuning/preparar_dataset.py [--minimo 1] [--incluir-sin-calificar]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent / "backend"))

from app.db import conversaciones, inicializar_todo  # noqa: E402
from app.db.base import conectar, de_json  # noqa: E402
from app import config  # noqa: E402
from app.modelo.motor import _normalizar_mensajes  # noqa: E402


def objetivo(contenido: str, modo: str | None) -> str:
    """En el modo análisis el encabezado («Cargaste una imagen…») lo pone el código, no el modelo."""
    if modo == "analisis" and contenido.startswith("Cargaste"):
        lineas = contenido.split("\n")
        i = 0
        while i < len(lineas) and (lineas[i].startswith(("Cargaste", ">")) or not lineas[i].strip()):
            i += 1
        return "\n".join(lineas[i:]).strip()
    return contenido.strip()


def fila(prompt: list[dict], respuesta: str) -> dict:
    mensajes = _normalizar_mensajes(prompt)  # igual que en inferencia
    return {"messages": [*mensajes, {"role": "assistant", "content": respuesta}]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minimo", type=int, default=1, help="calificación mínima (1 = 👍)")
    ap.add_argument("--incluir-sin-calificar", action="store_true",
                    help="incluye también respuestas sin calificar (no recomendado)")
    ap.add_argument("--validacion", type=float, default=0.1)
    a = ap.parse_args()
    inicializar_todo()

    filas = []
    if a.incluir_sin_calificar:
        with conectar(config.CONVERSACIONES_DB) as con:
            rs = [dict(r) for r in con.execute(
                "SELECT contenido, prompt, modo FROM mensajes WHERE rol='assistant' AND prompt IS NOT NULL"
                " AND COALESCE(calificacion, 0) >= 0")]
    else:
        rs = conversaciones.mensajes_para_ajuste(a.minimo)
    for r in rs:
        prompt = de_json(r["prompt"], None)
        resp = objetivo(r["contenido"], r["modo"])
        if prompt and resp:
            filas.append(fila(prompt, resp))

    manual = AQUI / "data" / "manual.jsonl"
    if manual.exists():
        for linea in manual.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                filas.append(json.loads(linea))

    if len(filas) < 2:
        sys.exit(f"Solo hay {len(filas)} ejemplos. Califica con 👍 más respuestas en la plataforma "
                 "(se recomiendan 30 o más) o agrega ejemplos en finetuning/data/manual.jsonl.")
    random.seed(7)
    random.shuffle(filas)
    n_val = max(1, int(len(filas) * a.validacion))
    destino = AQUI / "data"
    destino.mkdir(exist_ok=True)
    for nombre, parte in (("valid", filas[:n_val]), ("train", filas[n_val:])):
        with open(destino / f"{nombre}.jsonl", "w", encoding="utf-8") as f:
            for x in parte:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(f"Ejemplos: {len(filas) - n_val} de entrenamiento y {n_val} de validación en {destino}")
    if len(filas) < 30:
        print("Aviso: con menos de 30 ejemplos el efecto del ajuste será pequeño.")


if __name__ == "__main__":
    main()
