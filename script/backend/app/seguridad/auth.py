"""Control de acceso: sesión por cookie y permisos por perfil (RF001, RNF001).

* La sesión viaja en una cookie HttpOnly + SameSite=Lax (Secure cuando llega por HTTPS,
  como ocurre a través del túnel de Cloudflare).
* Toda petición que modifica datos debe traer la cabecera `X-PMI: 1` (defensa CSRF).
* `usuario_actual` y `solo_administrador` se usan como dependencias en cada endpoint.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, Response, status

from .. import config
from ..db import usuarios


def es_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"


def poner_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(config.COOKIE_SESION, token, max_age=config.SESION_HORAS * 3600, httponly=True,
                        samesite="lax", secure=es_https(request), path="/")


def quitar_cookie(response: Response) -> None:
    response.delete_cookie(config.COOKIE_SESION, path="/")


def usuario_actual(request: Request) -> dict:
    token = request.cookies.get(config.COOKIE_SESION)
    u = usuarios.usuario_de_sesion(token) if token else None
    if u is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Inicia sesión para continuar.")
    request.state.token = token
    return u


def usuario_con_password_vigente(u: dict = Depends(usuario_actual)) -> dict:
    """CU-001 alt. 5a: con contraseña temporal solo se permite cambiarla."""
    if u["debe_cambiar_password"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Debes definir una nueva contraseña antes de continuar.")
    return u


def solo_administrador(u: dict = Depends(usuario_con_password_vigente)) -> dict:
    if u["perfil"] != "administrador":  # CU-007 exc. 2a
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Esta función es solo para administradores.")
    return u


def puede_ver(u: dict, propietario_id: int) -> bool:
    return u["perfil"] == "administrador" or u["id"] == propietario_id
