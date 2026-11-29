"""Utilidades comunes para las bases SQLite.

Cada base vive en su propio archivo dentro de `script/databases/`. Se abre una
conexión por operación (SQLite en modo WAL), lo que es seguro entre hilos.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def ahora() -> str:
    """Fecha y hora UTC en ISO 8601 (se guarda así en todas las bases)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conectar(ruta: Path) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(ruta, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    try:
        yield con
    finally:
        con.close()


@contextmanager
def transaccion(ruta: Path) -> Iterator[sqlite3.Connection]:
    """Bloque atómico: o se aplica todo o nada."""
    with conectar(ruta) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise


def fila(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


def filas(rs) -> list[dict[str, Any]]:
    return [dict(r) for r in rs]


def a_json(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False)


def de_json(texto: str | None, defecto: Any = None) -> Any:
    if not texto:
        return defecto
    try:
        return json.loads(texto)
    except (TypeError, ValueError):
        return defecto
