"""RF005 · RF006 · RF010 — CU-005 Realizar consulta, CU-006 Generar respuesta, CU-010 Analizar adjunto.

POST /api/v1/consultas                         pregunta (con o sin adjuntos) -> respuesta en streaming (NDJSON)
POST /api/v1/consultas/{mensaje_id}/calificacion  retroalimentación 👍/👎 (indicador de calidad y ajuste fino)

Eventos NDJSON (una línea JSON por evento):
    conversacion | estado | aviso | ruta | token | reemplazo | fuentes | error | fin
"""
from __future__ import annotations

import asyncio
import json
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import servicios
from ..db import archivos, conversaciones
from ..seguridad.auth import usuario_con_password_vigente

router = APIRouter(prefix="/api/v1/consultas", tags=["RF005-RF006 Consultas"])


class Consulta(BaseModel):
    conversacion_id: int | None = None
    pregunta: str = Field(default="", max_length=4000)
    documentos: list[int] = Field(default_factory=list, max_length=10)


class Calificacion(BaseModel):
    valor: int = Field(ge=-1, le=1)


@router.post("")
async def consultar(c: Consulta, u: dict = Depends(usuario_con_password_vigente)):
    if not c.pregunta.strip() and not c.documentos:  # CU-005 exc. 1b
        raise HTTPException(400, "Escribe una pregunta o adjunta un archivo.")
    if c.conversacion_id is not None:
        conv = conversaciones.obtener(c.conversacion_id)
        if conv is None or conv["usuario_id"] != u["id"]:
            raise HTTPException(404, "Conversación no encontrada.")
    for doc_id in c.documentos:  # solo se pueden adjuntar archivos propios
        d = archivos.obtener(doc_id)
        if d is None or d["usuario_id"] != u["id"]:
            raise HTTPException(404, "Archivo adjunto no encontrado.")

    cancelar = threading.Event()
    eventos = servicios.orquestador.turno(u, c.conversacion_id, c.pregunta, c.documentos, cancelar)

    async def flujo():
        try:
            while True:
                evento = await asyncio.to_thread(next, eventos, None)
                if evento is None:
                    break
                yield json.dumps(evento, ensure_ascii=False) + "\n"
        finally:
            cancelar.set()  # si el navegador se desconecta, se detiene la generación

    # Sin compresión ni búfer para que el texto fluya también a través del túnel de Cloudflare.
    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    return StreamingResponse(flujo(), media_type="application/x-ndjson", headers=headers)


@router.post("/{mensaje_id}/calificacion")
def calificar(mensaje_id: int, datos: Calificacion, u: dict = Depends(usuario_con_password_vigente)):
    m = conversaciones.mensaje(mensaje_id)
    if m is None or m["usuario_id"] != u["id"] or m["rol"] != "assistant":
        raise HTTPException(404, "Mensaje no encontrado.")
    conversaciones.calificar(mensaje_id, datos.valor)
    return {"ok": True}
