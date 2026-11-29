"""RF008 · CU-008 Gestionar usuarios (solo administrador).

GET   /api/v1/usuarios                   lista cuentas con su perfil y estado
POST  /api/v1/usuarios                   registra una cuenta (devuelve la contraseña temporal)
PATCH /api/v1/usuarios/{id}              modifica nombre o perfil, o desactiva / reactiva
POST  /api/v1/usuarios/{id}/restablecer  genera una nueva contraseña temporal
"""
from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import monitoreo, usuarios
from ..seguridad.auth import solo_administrador

router = APIRouter(prefix="/api/v1/usuarios", tags=["RF008 Usuarios"])
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class NuevoUsuario(BaseModel):
    nombre: str = Field(default="", max_length=120)
    correo: str = Field(default="", max_length=200)
    perfil: str = Field(default="usuario")


class CambioUsuario(BaseModel):
    nombre: str | None = Field(default=None, max_length=120)
    perfil: str | None = None
    activo: bool | None = None


@router.get("")
def listar(_: dict = Depends(solo_administrador)):
    return {"usuarios": usuarios.listar()}


@router.post("")
def registrar(datos: NuevoUsuario, admin: dict = Depends(solo_administrador)):
    faltan = [c for c, v in (("nombre", datos.nombre), ("correo", datos.correo)) if not v.strip()]
    if faltan:  # CU-008 exc. 5b
        raise HTTPException(400, {"mensaje": "Faltan datos obligatorios.", "campos": faltan})
    if not _CORREO.match(datos.correo.strip()):
        raise HTTPException(400, {"mensaje": "El correo no es válido.", "campos": ["correo"]})
    if datos.perfil not in usuarios.PERFILES:
        raise HTTPException(400, {"mensaje": "Perfil no válido.", "campos": ["perfil"]})
    if usuarios.obtener_por_correo(datos.correo):  # CU-008 exc. 5a
        raise HTTPException(409, {"mensaje": "El correo ya está registrado.", "campos": ["correo"]})
    temporal = usuarios.password_temporal()
    try:
        u = usuarios.crear(datos.nombre, datos.correo, datos.perfil, temporal, debe_cambiar=True)
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, {"mensaje": "El correo ya está registrado.", "campos": ["correo"]}) from e
    monitoreo.registrar_evento(admin["id"], "usuario_creado", {"usuario_id": u["id"], "perfil": u["perfil"]})
    return {"usuario": u, "password_temporal": temporal}  # CU-008 paso 6


@router.patch("/{usuario_id}")
def modificar(usuario_id: int, datos: CambioUsuario, admin: dict = Depends(solo_administrador)):
    actual = usuarios.obtener(usuario_id)
    if actual is None:
        raise HTTPException(404, "Usuario no encontrado.")
    if usuario_id == admin["id"] and (datos.activo is False or datos.perfil == "usuario"):
        # CU-008 exc. 3c (y evita quedarse sin administrador)
        raise HTTPException(400, "No puedes desactivar tu propia cuenta ni quitarte el perfil de administrador.")
    try:
        u = usuarios.actualizar(usuario_id, nombre=datos.nombre, perfil=datos.perfil, activo=datos.activo)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    monitoreo.registrar_evento(admin["id"], "usuario_modificado",
                               {"usuario_id": usuario_id, **datos.model_dump(exclude_none=True)})
    return {"usuario": u}


@router.post("/{usuario_id}/restablecer")
def restablecer(usuario_id: int, admin: dict = Depends(solo_administrador)):
    if usuarios.obtener(usuario_id) is None:
        raise HTTPException(404, "Usuario no encontrado.")
    temporal = usuarios.restablecer_password(usuario_id)
    monitoreo.registrar_evento(admin["id"], "password_restablecida", {"usuario_id": usuario_id})
    return {"password_temporal": temporal}
