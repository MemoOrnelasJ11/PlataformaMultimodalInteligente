"""Base de datos de MONITOREO: solicitudes, trazas paso a paso y bitácora de auditoría.

Archivo: script/databases/monitoreo/monitoreo.db
Requisitos: RF007 (registro de solicitudes, consumo, costo, errores, indicadores de calidad)
            CU-001/CU-003/CU-004/CU-008 (las operaciones quedan registradas)
"""
from __future__ import annotations

from .. import config
from .base import a_json, ahora, conectar, de_json, fila, filas

ESQUEMA = """
CREATE TABLE IF NOT EXISTS solicitudes (
    id              TEXT PRIMARY KEY,
    usuario_id      INTEGER,
    tipo            TEXT NOT NULL,       -- consulta | analisis | instruccion | ingesta
    inicio          TEXT NOT NULL,
    latencia_ms     INTEGER,
    estado          TEXT NOT NULL,       -- ok | error | rechazada | sin_informacion
    ruta            TEXT,                -- JSON
    modelo          TEXT,
    llamadas_modelo INTEGER DEFAULT 0,
    tokens_entrada  INTEGER DEFAULT 0,
    tokens_salida   INTEGER DEFAULT 0,
    costo           REAL DEFAULT 0,
    fragmentos      INTEGER DEFAULT 0,
    relevancia      REAL,                -- similitud media de los fragmentos usados (0-1)
    apego           REAL,                -- proporción de citas válidas / respuesta fundamentada (0-1)
    error           TEXT,
    resumen         TEXT
);
CREATE INDEX IF NOT EXISTS idx_sol_inicio ON solicitudes(inicio DESC);

CREATE TABLE IF NOT EXISTS pasos (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    solicitud_id TEXT NOT NULL REFERENCES solicitudes(id) ON DELETE CASCADE,
    orden        INTEGER NOT NULL,
    nombre       TEXT NOT NULL,
    desfase_ms   INTEGER NOT NULL,
    duracion_ms  INTEGER NOT NULL,
    detalle      TEXT
);
CREATE INDEX IF NOT EXISTS idx_pasos_sol ON pasos(solicitud_id, orden);

CREATE TABLE IF NOT EXISTS eventos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    momento     TEXT NOT NULL,
    usuario_id  INTEGER,
    accion      TEXT NOT NULL,
    detalle     TEXT
);
CREATE INDEX IF NOT EXISTS idx_eventos_momento ON eventos(momento DESC);
"""


def inicializar() -> None:
    with conectar(config.MONITOREO_DB) as con:
        con.executescript(ESQUEMA)


def guardar_solicitud(s: dict, pasos: list[dict]) -> None:
    with conectar(config.MONITOREO_DB) as con:
        con.execute(
            "INSERT OR REPLACE INTO solicitudes (id, usuario_id, tipo, inicio, latencia_ms, estado, ruta, modelo,"
            " llamadas_modelo, tokens_entrada, tokens_salida, costo, fragmentos, relevancia, apego, error, resumen)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (s["id"], s.get("usuario_id"), s["tipo"], s["inicio"], s.get("latencia_ms"), s["estado"],
             a_json(s.get("ruta", [])), s.get("modelo"), s.get("llamadas_modelo", 0), s.get("tokens_entrada", 0),
             s.get("tokens_salida", 0), s.get("costo", 0.0), s.get("fragmentos", 0), s.get("relevancia"),
             s.get("apego"), s.get("error"), (s.get("resumen") or "")[:300]),
        )
        con.execute("DELETE FROM pasos WHERE solicitud_id=?", (s["id"],))
        con.executemany(
            "INSERT INTO pasos (solicitud_id, orden, nombre, desfase_ms, duracion_ms, detalle) VALUES (?,?,?,?,?,?)",
            [(s["id"], i, p["nombre"], p["desfase_ms"], p["duracion_ms"], a_json(p.get("detalle", {})))
             for i, p in enumerate(pasos)],
        )


def registrar_evento(usuario_id: int | None, accion: str, detalle: dict | None = None) -> None:
    with conectar(config.MONITOREO_DB) as con:
        con.execute("INSERT INTO eventos (momento, usuario_id, accion, detalle) VALUES (?,?,?,?)",
                    (ahora(), usuario_id, accion, a_json(detalle or {})))


def listar_solicitudes(desde: str | None, hasta: str | None, tipo: str | None, limite: int = 200) -> list[dict]:
    q, args = "SELECT * FROM solicitudes WHERE 1=1", []
    if desde:
        q += " AND inicio >= ?"
        args.append(desde)
    if hasta:
        q += " AND inicio <= ?"
        args.append(hasta)
    if tipo:
        q += " AND tipo = ?"
        args.append(tipo)
    q += " ORDER BY inicio DESC LIMIT ?"
    args.append(limite)
    with conectar(config.MONITOREO_DB) as con:
        rs = filas(con.execute(q, args))
    for r in rs:
        r["ruta"] = de_json(r["ruta"], [])
    return rs


def resumen(desde: str | None, hasta: str | None) -> dict:
    q = ("SELECT COUNT(*) AS solicitudes, SUM(estado='error') AS errores, SUM(estado='rechazada') AS rechazadas,"
         " SUM(estado='sin_informacion') AS sin_informacion,"
         " AVG(latencia_ms) AS latencia_media, MAX(latencia_ms) AS latencia_max,"
         " SUM(tokens_entrada) AS tokens_entrada, SUM(tokens_salida) AS tokens_salida, SUM(costo) AS costo,"
         " AVG(relevancia) AS relevancia, AVG(apego) AS apego, SUM(llamadas_modelo) AS llamadas_modelo"
         " FROM solicitudes WHERE 1=1")
    args: list = []
    if desde:
        q += " AND inicio >= ?"
        args.append(desde)
    if hasta:
        q += " AND inicio <= ?"
        args.append(hasta)
    with conectar(config.MONITOREO_DB) as con:
        r = dict(con.execute(q, args).fetchone())
        lat = [x[0] for x in con.execute(
            "SELECT latencia_ms FROM solicitudes WHERE latencia_ms IS NOT NULL AND tipo!='ingesta'"
            + (" AND inicio >= ?" if desde else "") + (" AND inicio <= ?" if hasta else "")
            + " ORDER BY latencia_ms", args)]
        por_tipo = {x[0]: x[1] for x in con.execute(
            "SELECT tipo, COUNT(*) FROM solicitudes WHERE 1=1"
            + (" AND inicio >= ?" if desde else "") + (" AND inicio <= ?" if hasta else "")
            + " GROUP BY tipo", args)}
    r = {k: (v if v is not None else 0) for k, v in r.items()}
    r["p95_latencia_ms"] = lat[min(len(lat) - 1, int(len(lat) * 0.95))] if lat else 0
    r["tasa_errores"] = (r["errores"] / r["solicitudes"]) if r["solicitudes"] else 0.0
    r["por_tipo"] = por_tipo
    return r


def traza(solicitud_id: str) -> dict | None:
    with conectar(config.MONITOREO_DB) as con:
        s = fila(con.execute("SELECT * FROM solicitudes WHERE id=?", (solicitud_id,)).fetchone())
        if s is None:
            return None
        s["ruta"] = de_json(s["ruta"], [])
        s["pasos"] = filas(con.execute("SELECT * FROM pasos WHERE solicitud_id=? ORDER BY orden", (solicitud_id,)))
    for p in s["pasos"]:
        p["detalle"] = de_json(p["detalle"], {})
    return s


def listar_eventos(limite: int = 100) -> list[dict]:
    with conectar(config.MONITOREO_DB) as con:
        rs = filas(con.execute("SELECT * FROM eventos ORDER BY id DESC LIMIT ?", (limite,)))
    for r in rs:
        r["detalle"] = de_json(r["detalle"], {})
    return rs


def ping() -> bool:
    with conectar(config.MONITOREO_DB) as con:
        con.execute("SELECT 1").fetchone()
    return True
