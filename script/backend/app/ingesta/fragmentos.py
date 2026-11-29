"""Fragmentación del contenido extraído (CU-003 paso 4).

Divide cada segmento en fragmentos de ~1 200 caracteres con traslape, cortando en párrafos
u oraciones, y conserva su origen (archivo, página, imagen o minuto del audio). Los
segmentos de audio consecutivos se agrupan para que cada fragmento tenga contexto suficiente.
También marca los fragmentos con posibles instrucciones maliciosas (inyección indirecta).
"""
from __future__ import annotations

import re

from .. import config
from ..seguridad.guardrails import detectar_inyeccion
from .audio import mmss

_ORACION = re.compile(r"(?<=[.!?…])\s+")


def _partir(texto: str, maximo: int, traslape: int) -> list[str]:
    texto = re.sub(r"[ \t]+", " ", texto).strip()
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    if len(texto) <= maximo:
        return [texto] if texto else []
    unidades: list[str] = []
    for parrafo in texto.split("\n\n"):
        if len(parrafo) <= maximo:
            unidades.append(parrafo)
        else:
            for oracion in _ORACION.split(parrafo):
                while len(oracion) > maximo:
                    unidades.append(oracion[:maximo])
                    oracion = oracion[maximo - traslape:]
                unidades.append(oracion)
    trozos: list[str] = []
    actual = ""
    for u in unidades:
        if actual and len(actual) + len(u) + 2 > maximo:
            trozos.append(actual)
            cola = actual[-traslape:]
            cola = cola[cola.find(" ") + 1:] if " " in cola else cola
            actual = f"{cola} {u}".strip()
        else:
            actual = f"{actual}\n\n{u}".strip() if actual else u
    if actual:
        trozos.append(actual)
    return trozos


def _agrupar_audio(segmentos: list[dict], maximo: int) -> list[dict]:
    grupos: list[dict] = []
    for s in segmentos:
        if grupos and len(grupos[-1]["texto"]) + len(s["texto"]) < maximo:
            g = grupos[-1]
            g["texto"] += f"\n[{mmss(s['inicio_s'])}] {s['texto']}"
            g["fin_s"] = s["fin_s"]
        else:
            grupos.append({**s, "texto": f"[{mmss(s['inicio_s'])}] {s['texto']}"})
    for g in grupos:
        base = g["etiqueta"].split(" · ")[0]
        g["etiqueta"] = f"{base} · {mmss(g['inicio_s'])}–{mmss(g['fin_s'])}"
    return grupos


def fragmentar(segmentos: list[dict], maximo: int | None = None, traslape: int | None = None) -> list[dict]:
    maximo = maximo or config.FRAGMENTO_MAX_CARACTERES
    traslape = traslape if traslape is not None else config.FRAGMENTO_TRASLAPE
    audio = [s for s in segmentos if s["tipo_origen"] == "audio"]
    otros = [s for s in segmentos if s["tipo_origen"] != "audio"]
    salida: list[dict] = []
    for s in otros:
        for t in _partir(s["texto"], maximo, traslape):
            salida.append({**s, "texto": t})
    salida.extend(_agrupar_audio(audio, maximo))
    for f in salida:
        f["sospechoso"] = detectar_inyeccion(f["texto"]) is not None
    return salida
