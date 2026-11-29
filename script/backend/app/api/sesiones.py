"""RF001 · CU-001 Iniciar sesión (incluye el autorregistro, alternativa 2a).

GET    /api/v1/sesiones/config     indica si el autorregistro está abierto
POST   /api/v1/sesiones/registro   crea una cuenta de «usuario de consulta» e inicia la sesión
POST   /api/v1/sesiones            valida credenciales y crea la sesión con el perfil del usuario
GET    /api/v1/sesiones/actual     devuelve el usuario de la sesión
POST   /api/v1/sesiones/password   cambia la contraseña (obligatorio en el primer ingreso, alt. 5a)
DELETE /api/v1/sesiones            cierra la sesión
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import config
from ..db import monitoreo, usuarios
from ..seguridad.auth import poner_cookie, quitar_cookie, usuario_actual

router = APIRouter(prefix="/api/v1/sesiones", tags=["RF001 Sesiones"])


class Credenciales(BaseModel):
    correo: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class Registro(BaseModel):
    nombre: str = Field(default="", max_length=120)
    correo: str = Field(default="", max_length=200)
    password: str = Field(default="", max_length=200)


class CambioPassword(BaseModel):
    actual: str = Field(max_length=200)
    nueva: str = Field(max_length=200)


_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_registros: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _ip(request: Request) -> str:
    # A través de Cloudflare la IP real llega en esta cabecera.
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")


@router.get("/config")
def configuracion():
    return {"registro_abierto": config.REGISTRO_ABIERTO, "plataforma": config.NOMBRE_PLATAFORMA,
            "longitud_min_password": config.LONGITUD_MIN_PASSWORD}


@router.post("/registro")
def registrarse(datos: Registro, request: Request, response: Response):
    """CU-001 alt. 2a: la persona crea su propia cuenta con perfil «usuario de consulta»."""
    if not config.REGISTRO_ABIERTO:
        raise HTTPException(403, "El registro está cerrado. Pide una cuenta al administrador.")
    faltan = [c for c, v in (("nombre", datos.nombre), ("correo", datos.correo), ("password", datos.password))
              if not v.strip()]
    if faltan:
        raise HTTPException(400, {"mensaje": "Faltan datos obligatorios.", "campos": faltan})
    if not _CORREO.match(datos.correo.strip()):
        raise HTTPException(400, {"mensaje": "El correo no es válido.", "campos": ["correo"]})
    if len(datos.password) < config.LONGITUD_MIN_PASSWORD:
        raise HTTPException(400, {"mensaje": f"La contraseña debe tener al menos {config.LONGITUD_MIN_PASSWORD} "
                                             "caracteres.", "campos": ["password"]})
    ip = _ip(request)
    with _lock:  # límite de cuentas nuevas por IP y por hora
        cola = _registros[ip]
        while cola and time.time() - cola[0] > 3600:
            cola.popleft()
        if len(cola) >= config.MAX_REGISTROS_POR_HORA:
            raise HTTPException(429, "Demasiadas cuentas creadas desde esta conexión. Intenta más tarde.")
        cola.append(time.time())
    if usuarios.obtener_por_correo(datos.correo):
        raise HTTPException(409, {"mensaje": "Ese correo ya tiene una cuenta. Inicia sesión.", "campos": ["correo"]})
    try:
        u = usuarios.crear(datos.nombre, datos.correo, "usuario", datos.password, debe_cambiar=False)
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, {"mensaje": "Ese correo ya tiene una cuenta. Inicia sesión.", "campos": ["correo"]}) from e
    token = usuarios.crear_sesion(u["id"], ip, request.headers.get("user-agent"))
    poner_cookie(response, request, token)
    monitoreo.registrar_evento(u["id"], "registro_usuario", {"origen": "autorregistro"})
    return {"usuario": u}


@router.post("")
def iniciar_sesion(datos: Credenciales, request: Request, response: Response):
    try:
        u = usuarios.autenticar(datos.correo, datos.password)  # CU-001 paso 4
    except usuarios.ErrorAcceso as e:  # excepciones 4a, 4b, 4c
        monitoreo.registrar_evento(None, "inicio_sesion_fallido", {"correo": datos.correo.lower()[:200],
                                                                   "motivo": str(e)})
        raise HTTPException(401, str(e)) from e
    token = usuarios.crear_sesion(u["id"], request.client.host if request.client else None,
                                  request.headers.get("user-agent"))  # paso 5
    poner_cookie(response, request, token)
    monitoreo.registrar_evento(u["id"], "inicio_sesion", {})  # postcondición: acceso registrado
    return {"usuario": u}


@router.get("/actual")
def sesion_actual(u: dict = Depends(usuario_actual)):
    return {"usuario": u, "plataforma": config.NOMBRE_PLATAFORMA}


@router.post("/password")
def cambiar_password(datos: CambioPassword, u: dict = Depends(usuario_actual)):
    completo = usuarios.obtener_por_correo(u["correo"])
    if not completo or not usuarios.verificar_password(datos.actual, completo["password_hash"]):
        raise HTTPException(400, "La contraseña actual no es correcta.")
    if len(datos.nueva) < config.LONGITUD_MIN_PASSWORD:
        raise HTTPException(400, f"La nueva contraseña debe tener al menos {config.LONGITUD_MIN_PASSWORD} caracteres.")
    if datos.nueva == datos.actual:
        raise HTTPException(400, "La nueva contraseña debe ser distinta de la actual.")
    usuarios.cambiar_password(u["id"], datos.nueva)
    monitoreo.registrar_evento(u["id"], "cambio_password", {})
    return {"usuario": usuarios.obtener(u["id"])}


@router.delete("")
def cerrar_sesion(request: Request, response: Response, u: dict = Depends(usuario_actual)):
    usuarios.cerrar_sesion(request.state.token)
    quitar_cookie(response)
    monitoreo.registrar_evento(u["id"], "cierre_sesion", {})
    return {"ok": True}
