"""Base de datos de USUARIOS: cuentas, perfiles y sesiones.

Archivo: script/databases/usuarios/usuarios.db
Requisitos: RF001 (iniciar sesión, perfiles, bloqueo por intentos, contraseña temporal)
            RF008 (registrar, modificar y desactivar cuentas)
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from .. import config
from .base import ahora, conectar, fila, filas, transaccion

PERFILES = ("usuario", "administrador")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre                TEXT NOT NULL,
    correo                TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash         TEXT NOT NULL,
    perfil                TEXT NOT NULL CHECK (perfil IN ('usuario','administrador')),
    activo                INTEGER NOT NULL DEFAULT 1,
    debe_cambiar_password INTEGER NOT NULL DEFAULT 1,
    intentos_fallidos     INTEGER NOT NULL DEFAULT 0,
    bloqueado_hasta       TEXT,
    creado                TEXT NOT NULL,
    actualizado           TEXT NOT NULL,
    ultimo_acceso         TEXT
);
CREATE TABLE IF NOT EXISTS sesiones (
    token_hash  TEXT PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creada      TEXT NOT NULL,
    expira      TEXT NOT NULL,
    ip          TEXT,
    agente      TEXT
);
CREATE INDEX IF NOT EXISTS idx_sesiones_usuario ON sesiones(usuario_id);
"""


def inicializar() -> None:
    with conectar(config.USUARIOS_DB) as con:
        con.executescript(ESQUEMA)


# ------------------------------------------------------------------ contraseñas
_ITERACIONES = 240_000


def hash_password(password: str) -> str:
    """PBKDF2-SHA256 con sal aleatoria (nunca se guarda la contraseña en claro)."""
    sal = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), sal, _ITERACIONES)
    return f"pbkdf2_sha256${_ITERACIONES}${sal.hex()}${dk.hex()}"


def verificar_password(password: str, guardado: str) -> bool:
    try:
        _, it, sal, dk = guardado.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sal), int(it))
        return hmac.compare_digest(calc.hex(), dk)
    except (ValueError, TypeError):
        return False


def password_temporal() -> str:
    alfabeto = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alfabeto) for _ in range(12))


# ------------------------------------------------------------------ cuentas (RF008)
_PUBLICOS = (
    "id, nombre, correo, perfil, activo, debe_cambiar_password, bloqueado_hasta, "
    "creado, actualizado, ultimo_acceso"
)


def crear(nombre: str, correo: str, perfil: str, password: str, debe_cambiar: bool = True) -> dict:
    if perfil not in PERFILES:
        raise ValueError("Perfil no válido.")
    t = ahora()
    with conectar(config.USUARIOS_DB) as con:
        cur = con.execute(
            "INSERT INTO usuarios (nombre, correo, password_hash, perfil, debe_cambiar_password, creado, actualizado)"
            " VALUES (?,?,?,?,?,?,?)",
            (nombre.strip(), correo.strip().lower(), hash_password(password), perfil, int(debe_cambiar), t, t),
        )
        return obtener(cur.lastrowid)  # type: ignore[arg-type]


def obtener(usuario_id: int) -> dict | None:
    with conectar(config.USUARIOS_DB) as con:
        return fila(con.execute(f"SELECT {_PUBLICOS} FROM usuarios WHERE id=?", (usuario_id,)).fetchone())


def obtener_por_correo(correo: str) -> dict | None:
    with conectar(config.USUARIOS_DB) as con:
        return fila(con.execute("SELECT * FROM usuarios WHERE correo=?", (correo.strip().lower(),)).fetchone())


def listar() -> list[dict]:
    with conectar(config.USUARIOS_DB) as con:
        return filas(con.execute(f"SELECT {_PUBLICOS} FROM usuarios ORDER BY nombre COLLATE NOCASE"))


def nombres(ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    marcas = ",".join("?" * len(ids))
    with conectar(config.USUARIOS_DB) as con:
        return {r["id"]: r["nombre"] for r in con.execute(f"SELECT id, nombre FROM usuarios WHERE id IN ({marcas})", tuple(ids))}


def contar_administradores_activos() -> int:
    with conectar(config.USUARIOS_DB) as con:
        return con.execute("SELECT COUNT(*) FROM usuarios WHERE perfil='administrador' AND activo=1").fetchone()[0]


def total() -> int:
    with conectar(config.USUARIOS_DB) as con:
        return con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]


def actualizar(usuario_id: int, *, nombre: str | None = None, perfil: str | None = None,
               activo: bool | None = None) -> dict | None:
    cambios: dict[str, Any] = {}
    if nombre is not None:
        cambios["nombre"] = nombre.strip()
    if perfil is not None:
        if perfil not in PERFILES:
            raise ValueError("Perfil no válido.")
        cambios["perfil"] = perfil
    if activo is not None:
        cambios["activo"] = int(activo)
    if not cambios:
        return obtener(usuario_id)
    cambios["actualizado"] = ahora()
    sets = ", ".join(f"{k}=?" for k in cambios)
    with transaccion(config.USUARIOS_DB) as con:
        con.execute(f"UPDATE usuarios SET {sets} WHERE id=?", (*cambios.values(), usuario_id))
        if activo is False:  # CU-008 alt. 3b: al desactivar se cierran sus sesiones
            con.execute("DELETE FROM sesiones WHERE usuario_id=?", (usuario_id,))
    return obtener(usuario_id)


def restablecer_password(usuario_id: int) -> str:
    temporal = password_temporal()
    with transaccion(config.USUARIOS_DB) as con:
        con.execute(
            "UPDATE usuarios SET password_hash=?, debe_cambiar_password=1, intentos_fallidos=0,"
            " bloqueado_hasta=NULL, actualizado=? WHERE id=?",
            (hash_password(temporal), ahora(), usuario_id),
        )
        con.execute("DELETE FROM sesiones WHERE usuario_id=?", (usuario_id,))
    return temporal


def cambiar_password(usuario_id: int, nueva: str) -> None:
    with conectar(config.USUARIOS_DB) as con:
        con.execute(
            "UPDATE usuarios SET password_hash=?, debe_cambiar_password=0, actualizado=? WHERE id=?",
            (hash_password(nueva), ahora(), usuario_id),
        )


# ------------------------------------------------------------------ inicio de sesión (RF001)
class ErrorAcceso(Exception):
    """Mensaje pensado para mostrarse tal cual al usuario (CU-001, excepciones 4a-4c)."""


def _ahora_dt() -> datetime:
    return datetime.now(timezone.utc)


def autenticar(correo: str, password: str) -> dict:
    u = obtener_por_correo(correo)
    if u is None:
        verificar_password(password, hash_password("x"))  # tiempo similar: no revela si existe
        raise ErrorAcceso("Usuario o contraseña incorrectos.")
    if not u["activo"]:
        raise ErrorAcceso("La cuenta no está activa. Contacta al administrador.")
    if u["bloqueado_hasta"] and datetime.fromisoformat(u["bloqueado_hasta"]) > _ahora_dt():
        raise ErrorAcceso(
            f"Cuenta bloqueada temporalmente por intentos fallidos. Intenta en {config.MINUTOS_BLOQUEO} minutos."
        )
    if not verificar_password(password, u["password_hash"]):
        intentos = u["intentos_fallidos"] + 1
        bloqueo = None
        if intentos >= config.MAX_INTENTOS_LOGIN:
            bloqueo = (_ahora_dt() + timedelta(minutes=config.MINUTOS_BLOQUEO)).isoformat(timespec="seconds")
            intentos = 0
        with conectar(config.USUARIOS_DB) as con:
            con.execute("UPDATE usuarios SET intentos_fallidos=?, bloqueado_hasta=? WHERE id=?",
                        (intentos, bloqueo, u["id"]))
        if bloqueo:
            raise ErrorAcceso(
                f"Se superó el número de intentos permitido ({config.MAX_INTENTOS_LOGIN}). "
                f"La cuenta quedó bloqueada {config.MINUTOS_BLOQUEO} minutos."
            )
        raise ErrorAcceso("Usuario o contraseña incorrectos.")
    with conectar(config.USUARIOS_DB) as con:
        con.execute("UPDATE usuarios SET intentos_fallidos=0, bloqueado_hasta=NULL, ultimo_acceso=? WHERE id=?",
                    (ahora(), u["id"]))
    return obtener(u["id"])  # type: ignore[return-value]


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def crear_sesion(usuario_id: int, ip: str | None, agente: str | None) -> str:
    token = secrets.token_urlsafe(32)
    expira = (_ahora_dt() + timedelta(hours=config.SESION_HORAS)).isoformat(timespec="seconds")
    with conectar(config.USUARIOS_DB) as con:
        con.execute("DELETE FROM sesiones WHERE expira < ?", (ahora(),))
        con.execute("INSERT INTO sesiones VALUES (?,?,?,?,?,?)",
                    (_hash_token(token), usuario_id, ahora(), expira, ip, (agente or "")[:200]))
    return token


def usuario_de_sesion(token: str) -> dict | None:
    with conectar(config.USUARIOS_DB) as con:
        r = con.execute(
            f"SELECT {', '.join('u.' + c.strip() for c in _PUBLICOS.split(','))} FROM sesiones s"
            " JOIN usuarios u ON u.id = s.usuario_id WHERE s.token_hash=? AND s.expira > ? AND u.activo=1",
            (_hash_token(token), ahora()),
        ).fetchone()
        return fila(r)


def cerrar_sesion(token: str) -> None:
    with conectar(config.USUARIOS_DB) as con:
        con.execute("DELETE FROM sesiones WHERE token_hash=?", (_hash_token(token),))
