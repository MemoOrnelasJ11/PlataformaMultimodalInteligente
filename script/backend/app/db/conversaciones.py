"""Base de datos de CONVERSACIONES: historial de chats por usuario.

Archivo: script/databases/conversaciones/conversaciones.db
Requisitos: RF009 (listar, abrir, renombrar y eliminar conversaciones propias)
            CU-005 postcondición (la pregunta y su respuesta quedan en el historial)
"""
from __future__ import annotations

from .. import config
from .base import a_json, ahora, conectar, de_json, fila, filas

ESQUEMA = """
CREATE TABLE IF NOT EXISTS conversaciones (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id  INTEGER NOT NULL,
    titulo      TEXT NOT NULL,
    creada      TEXT NOT NULL,
    actualizada TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_usuario ON conversaciones(usuario_id, actualizada DESC);

CREATE TABLE IF NOT EXISTS mensajes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversacion_id INTEGER NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
    rol             TEXT NOT NULL CHECK (rol IN ('user','assistant')),
    contenido       TEXT NOT NULL,
    adjuntos        TEXT,      -- JSON: [{id, nombre, modalidad, formato}]
    fuentes         TEXT,      -- JSON: fragmentos citados (RF006)
    ruta            TEXT,      -- JSON: ruta de procesamiento, p. ej. ["Documento","Imagen"]
    modo            TEXT,      -- analisis | instruccion | consulta | aviso
    solicitud_id    TEXT,      -- enlace con la traza en monitoreo.db
    prompt          TEXT,      -- JSON del prompt usado (se aprovecha para el ajuste fino)
    calificacion    INTEGER,   -- 1 = útil, -1 = no útil (retroalimentación del usuario)
    creado          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON mensajes(conversacion_id, id);
"""


def inicializar() -> None:
    with conectar(config.CONVERSACIONES_DB) as con:
        con.executescript(ESQUEMA)


def crear(usuario_id: int, titulo: str) -> dict:
    t = ahora()
    with conectar(config.CONVERSACIONES_DB) as con:
        cur = con.execute("INSERT INTO conversaciones (usuario_id, titulo, creada, actualizada) VALUES (?,?,?,?)",
                          (usuario_id, titulo[:120] or "Nueva conversación", t, t))
        return obtener(cur.lastrowid)  # type: ignore[return-value]


def obtener(conv_id: int) -> dict | None:
    with conectar(config.CONVERSACIONES_DB) as con:
        return fila(con.execute("SELECT * FROM conversaciones WHERE id=?", (conv_id,)).fetchone())


def listar(usuario_id: int) -> list[dict]:
    with conectar(config.CONVERSACIONES_DB) as con:
        rs = filas(con.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM mensajes m WHERE m.conversacion_id=c.id) AS mensajes,"
            " (SELECT group_concat(adjuntos, '|') FROM mensajes m WHERE m.conversacion_id=c.id"
            "  AND adjuntos IS NOT NULL AND adjuntos != '[]') AS adj"
            " FROM conversaciones c WHERE usuario_id=? ORDER BY actualizada DESC", (usuario_id,)))
    for r in rs:  # número de archivos distintos adjuntados en la conversación
        ids = {a.get("id") for parte in (r.pop("adj") or "").split("|") if parte for a in de_json(parte, [])}
        r["archivos"] = len(ids)
    return rs


def archivos_de(conv_id: int) -> list[dict]:
    """Archivos adjuntados en una conversación, sin repetir, en orden de aparición."""
    vistos, salida = set(), []
    for m in mensajes(conv_id):
        for a in m["adjuntos"]:
            if a.get("id") not in vistos:
                vistos.add(a.get("id"))
                salida.append(a)
    return salida


def renombrar(conv_id: int, titulo: str) -> None:
    with conectar(config.CONVERSACIONES_DB) as con:
        con.execute("UPDATE conversaciones SET titulo=?, actualizada=? WHERE id=?", (titulo[:120], ahora(), conv_id))


def eliminar(conv_id: int) -> None:
    with conectar(config.CONVERSACIONES_DB) as con:
        con.execute("DELETE FROM conversaciones WHERE id=?", (conv_id,))


def agregar_mensaje(conv_id: int, rol: str, contenido: str, *, adjuntos=None, fuentes=None, ruta=None,
                    modo: str | None = None, solicitud_id: str | None = None, prompt=None) -> int:
    t = ahora()
    with conectar(config.CONVERSACIONES_DB) as con:
        cur = con.execute(
            "INSERT INTO mensajes (conversacion_id, rol, contenido, adjuntos, fuentes, ruta, modo, solicitud_id,"
            " prompt, creado) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (conv_id, rol, contenido, a_json(adjuntos or []), a_json(fuentes or []), a_json(ruta or []), modo,
             solicitud_id, a_json(prompt) if prompt is not None else None, t),
        )
        con.execute("UPDATE conversaciones SET actualizada=? WHERE id=?", (t, conv_id))
        return cur.lastrowid  # type: ignore[return-value]


def _decodificar(m: dict) -> dict:
    for k, d in (("adjuntos", []), ("fuentes", []), ("ruta", [])):
        m[k] = de_json(m.get(k), d)
    m.pop("prompt", None)
    return m


def mensajes(conv_id: int) -> list[dict]:
    with conectar(config.CONVERSACIONES_DB) as con:
        return [_decodificar(m) for m in filas(
            con.execute("SELECT * FROM mensajes WHERE conversacion_id=? ORDER BY id", (conv_id,)))]


def ultimos_mensajes(conv_id: int, n: int) -> list[dict]:
    with conectar(config.CONVERSACIONES_DB) as con:
        rs = filas(con.execute(
            "SELECT rol, contenido, adjuntos FROM mensajes WHERE conversacion_id=? ORDER BY id DESC LIMIT ?",
            (conv_id, n)))
    return [_decodificar(m) for m in reversed(rs)]


def mensaje(msg_id: int) -> dict | None:
    with conectar(config.CONVERSACIONES_DB) as con:
        return fila(con.execute(
            "SELECT m.*, c.usuario_id FROM mensajes m JOIN conversaciones c ON c.id=m.conversacion_id WHERE m.id=?",
            (msg_id,)).fetchone())


def calificar(msg_id: int, valor: int) -> None:
    with conectar(config.CONVERSACIONES_DB) as con:
        con.execute("UPDATE mensajes SET calificacion=? WHERE id=?", (valor, msg_id))


def mensajes_para_ajuste(minimo: int = 1) -> list[dict]:
    """Respuestas calificadas como útiles, con su prompt (finetuning/preparar_dataset.py)."""
    with conectar(config.CONVERSACIONES_DB) as con:
        return filas(con.execute(
            "SELECT id, contenido, prompt, modo FROM mensajes WHERE rol='assistant' AND calificacion>=?"
            " AND prompt IS NOT NULL ORDER BY id", (minimo,)))


def estadisticas_calificacion(desde: str | None = None) -> dict:
    q = "SELECT SUM(calificacion=1) AS utiles, SUM(calificacion=-1) AS no_utiles FROM mensajes WHERE rol='assistant'"
    args: tuple = ()
    if desde:
        q += " AND creado >= ?"
        args = (desde,)
    with conectar(config.CONVERSACIONES_DB) as con:
        r = con.execute(q, args).fetchone()
    return {"utiles": r["utiles"] or 0, "no_utiles": r["no_utiles"] or 0}
