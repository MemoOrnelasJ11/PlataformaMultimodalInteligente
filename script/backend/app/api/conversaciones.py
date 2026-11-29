"""RF009 · CU-009 Gestionar conversaciones (cada usuario solo ve las suyas).

GET    /api/v1/conversaciones          lista las conversaciones del usuario
GET    /api/v1/conversaciones/{id}     abre una conversación con todos sus mensajes
PATCH  /api/v1/conversaciones/{id}     cambia el título
DELETE /api/v1/conversaciones/{id}     elimina la conversación (los archivos se conservan)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import archivos, conversaciones, monitoreo
from ..seguridad.auth import usuario_con_password_vigente

router = APIRouter(prefix="/api/v1/conversaciones", tags=["RF009 Conversaciones"])


class Titulo(BaseModel):
    titulo: str = Field(min_length=1, max_length=120)


def _propia(conv_id: int, u: dict) -> dict:
    c = conversaciones.obtener(conv_id)
    if c is None or c["usuario_id"] != u["id"]:
        raise HTTPException(404, "Conversación no encontrada.")
    return c


@router.get("")
def listar(u: dict = Depends(usuario_con_password_vigente)):
    return {"conversaciones": conversaciones.listar(u["id"])}


@router.get("/{conv_id}")
def abrir(conv_id: int, u: dict = Depends(usuario_con_password_vigente)):
    c = _propia(conv_id, u)
    msgs = conversaciones.mensajes(conv_id)
    # Marca las fuentes cuyo archivo ya fue eliminado (CU-005 alt. 6a: «Fuente ya no disponible»)
    docs = {d["id"]: d for d in archivos.listar(u["id"])}
    for m in msgs:
        for f in m["fuentes"]:
            f["disponible"] = f.get("documento_id") in docs
        for a in m["adjuntos"]:
            a["disponible"] = a.get("id") in docs
    adjuntos = []  # archivos de esta conversación con su estado actual
    for a in conversaciones.archivos_de(conv_id):
        d = docs.get(a.get("id"))
        adjuntos.append({**a, "disponible": d is not None, "estado": d["estado"] if d else "eliminado",
                         "tamano": d["tamano"] if d else None})
    return {"conversacion": c, "mensajes": msgs, "archivos": adjuntos}


@router.patch("/{conv_id}")
def renombrar(conv_id: int, datos: Titulo, u: dict = Depends(usuario_con_password_vigente)):
    _propia(conv_id, u)
    conversaciones.renombrar(conv_id, datos.titulo.strip())
    return {"conversacion": conversaciones.obtener(conv_id)}


@router.delete("/{conv_id}")
def eliminar(conv_id: int, u: dict = Depends(usuario_con_password_vigente)):
    c = _propia(conv_id, u)
    conversaciones.eliminar(conv_id)
    monitoreo.registrar_evento(u["id"], "conversacion_eliminada", {"conversacion_id": conv_id, "titulo": c["titulo"]})
    return {"ok": True}
