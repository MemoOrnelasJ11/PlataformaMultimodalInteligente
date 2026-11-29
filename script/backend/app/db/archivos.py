"""Base de datos de ARCHIVOS: metadatos de cada archivo cargado y sus fragmentos.

Archivo: script/databases/archivos/archivos.db
Originales: script/databases/archivos/almacen/<usuario_id>/  (nunca se modifican, RNF001)
Requisitos: RF002 (registro de archivos válidos con estado «En cola»)
            RF003 (contenido extraído y fragmentado con su origen)
            RF004 (lista con nombre, tipo, propietario, fecha y estado; eliminación)
"""
from __future__ import annotations

from .. import config
from .base import a_json, ahora, conectar, de_json, fila, filas, transaccion

ESTADOS = ("en_cola", "procesando", "listo", "error", "cancelado")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS documentos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id  INTEGER NOT NULL,
    nombre      TEXT NOT NULL,
    ruta        TEXT NOT NULL,           -- ruta relativa dentro de almacen/
    modalidad   TEXT NOT NULL,           -- texto | imagen | documento | audio
    formato     TEXT NOT NULL,           -- PDF, DOCX, TXT, JPG, PNG, MP3, ...
    mime        TEXT NOT NULL,
    tamano      INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    estado      TEXT NOT NULL DEFAULT 'en_cola',
    progreso    INTEGER NOT NULL DEFAULT 0,
    etapa       TEXT,
    error       TEXT,
    meta        TEXT,                    -- JSON: páginas, dimensiones, duración, palabras, ...
    ruta_proc   TEXT,                    -- JSON: pasos/ruta de procesamiento seguida (transparencia)
    resumen     TEXT,                    -- descripción breve generada al procesar
    creado      TEXT NOT NULL,
    actualizado TEXT NOT NULL,
    procesado   TEXT
);
CREATE INDEX IF NOT EXISTS idx_doc_usuario ON documentos(usuario_id, creado DESC);

CREATE TABLE IF NOT EXISTS fragmentos (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL REFERENCES documentos(id) ON DELETE CASCADE,
    usuario_id   INTEGER NOT NULL,
    orden        INTEGER NOT NULL,
    texto        TEXT NOT NULL,
    tipo_origen  TEXT NOT NULL,          -- texto | tabla | imagen | ocr | audio
    pagina       INTEGER,
    imagen       INTEGER,
    inicio_s     REAL,
    fin_s        REAL,
    etiqueta     TEXT NOT NULL,          -- origen legible: «reporte.pdf · p. 4»
    sospechoso   INTEGER NOT NULL DEFAULT 0  -- posible instrucción maliciosa incrustada
);
CREATE INDEX IF NOT EXISTS idx_frag_doc ON fragmentos(documento_id, orden);
CREATE INDEX IF NOT EXISTS idx_frag_usuario ON fragmentos(usuario_id);
"""


def inicializar() -> None:
    with conectar(config.ARCHIVOS_DB) as con:
        con.executescript(ESQUEMA)
        # Si el servidor se apagó a media ingesta, esos archivos vuelven a la cola.
        con.execute("UPDATE documentos SET estado='en_cola', progreso=0, etapa='Reanudando' WHERE estado='procesando'")


def _decodificar(d: dict | None) -> dict | None:
    if d is None:
        return None
    d["meta"] = de_json(d.get("meta"), {})
    d["ruta_proc"] = de_json(d.get("ruta_proc"), [])
    return d


def crear(usuario_id: int, nombre: str, ruta: str, modalidad: str, formato: str, mime: str, tamano: int,
          sha256: str, meta: dict) -> dict:
    t = ahora()
    with conectar(config.ARCHIVOS_DB) as con:
        cur = con.execute(
            "INSERT INTO documentos (usuario_id, nombre, ruta, modalidad, formato, mime, tamano, sha256, meta,"
            " etapa, creado, actualizado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (usuario_id, nombre, ruta, modalidad, formato, mime, tamano, sha256, a_json(meta), "En cola", t, t),
        )
        return obtener(cur.lastrowid)  # type: ignore[return-value]


def obtener(doc_id: int) -> dict | None:
    with conectar(config.ARCHIVOS_DB) as con:
        return _decodificar(fila(con.execute("SELECT * FROM documentos WHERE id=?", (doc_id,)).fetchone()))


def listar(usuario_id: int | None = None) -> list[dict]:
    """usuario_id=None devuelve todos (solo para el administrador, CU-004 alt. 4a)."""
    with conectar(config.ARCHIVOS_DB) as con:
        q = ("SELECT d.*, (SELECT COUNT(*) FROM fragmentos f WHERE f.documento_id=d.id) AS fragmentos"
             " FROM documentos d")
        if usuario_id is None:
            rs = con.execute(q + " ORDER BY creado DESC")
        else:
            rs = con.execute(q + " WHERE usuario_id=? ORDER BY creado DESC", (usuario_id,))
        return [_decodificar(d) for d in filas(rs)]  # type: ignore[misc]


def pendientes() -> list[int]:
    with conectar(config.ARCHIVOS_DB) as con:
        return [r[0] for r in con.execute("SELECT id FROM documentos WHERE estado='en_cola' ORDER BY id")]


def actualizar_estado(doc_id: int, estado: str, *, progreso: int | None = None, etapa: str | None = None,
                      error: str | None = None) -> None:
    sets = ["estado=?", "actualizado=?"]
    args: list = [estado, ahora()]
    if progreso is not None:
        sets.append("progreso=?")
        args.append(progreso)
    if etapa is not None:
        sets.append("etapa=?")
        args.append(etapa)
    sets.append("error=?")
    args.append(error)
    if estado == "listo":
        sets.append("procesado=?")
        args.append(ahora())
    with conectar(config.ARCHIVOS_DB) as con:
        con.execute(f"UPDATE documentos SET {', '.join(sets)} WHERE id=?", (*args, doc_id))


def actualizar_resultado(doc_id: int, *, meta: dict, ruta_proc: list, resumen: str | None) -> None:
    with conectar(config.ARCHIVOS_DB) as con:
        con.execute("UPDATE documentos SET meta=?, ruta_proc=?, resumen=?, actualizado=? WHERE id=?",
                    (a_json(meta), a_json(ruta_proc), resumen, ahora(), doc_id))


def guardar_fragmentos(doc_id: int, usuario_id: int, fragmentos: list[dict]) -> list[int]:
    """Reemplaza los fragmentos de un documento en una sola transacción. Devuelve los ids nuevos."""
    ids: list[int] = []
    with transaccion(config.ARCHIVOS_DB) as con:
        con.execute("DELETE FROM fragmentos WHERE documento_id=?", (doc_id,))
        for i, f in enumerate(fragmentos):
            cur = con.execute(
                "INSERT INTO fragmentos (documento_id, usuario_id, orden, texto, tipo_origen, pagina, imagen,"
                " inicio_s, fin_s, etiqueta, sospechoso) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (doc_id, usuario_id, i, f["texto"], f["tipo_origen"], f.get("pagina"), f.get("imagen"),
                 f.get("inicio_s"), f.get("fin_s"), f["etiqueta"], int(f.get("sospechoso", False))),
            )
            ids.append(cur.lastrowid)  # type: ignore[arg-type]
    return ids


def fragmentos_de(doc_ids: list[int]) -> list[dict]:
    if not doc_ids:
        return []
    marcas = ",".join("?" * len(doc_ids))
    with conectar(config.ARCHIVOS_DB) as con:
        return filas(con.execute(
            f"SELECT f.*, d.nombre AS documento, d.modalidad, d.formato FROM fragmentos f"
            f" JOIN documentos d ON d.id=f.documento_id WHERE f.documento_id IN ({marcas})"
            f" ORDER BY f.documento_id, f.orden", tuple(doc_ids)))


def fragmentos_por_id(ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    marcas = ",".join("?" * len(ids))
    with conectar(config.ARCHIVOS_DB) as con:
        rs = filas(con.execute(
            f"SELECT f.*, d.nombre AS documento, d.modalidad, d.formato FROM fragmentos f"
            f" JOIN documentos d ON d.id=f.documento_id WHERE f.id IN ({marcas})", tuple(ids)))
    return {r["id"]: r for r in rs}


def fragmentos_de_usuario(usuario_id: int) -> list[dict]:
    """Solo de archivos en estado «Listo» (lo que la consulta puede usar)."""
    with conectar(config.ARCHIVOS_DB) as con:
        return filas(con.execute(
            "SELECT f.id, f.texto, f.documento_id FROM fragmentos f JOIN documentos d ON d.id=f.documento_id"
            " WHERE f.usuario_id=? AND d.estado='listo' ORDER BY f.id", (usuario_id,)))


def version_usuario(usuario_id: int) -> tuple:
    """Huella que cambia cuando cambian los fragmentos del usuario (invalida caché BM25)."""
    with conectar(config.ARCHIVOS_DB) as con:
        r = con.execute(
            "SELECT COUNT(*), COALESCE(MAX(f.id),0), COALESCE(SUM(d.estado='listo'),0) FROM fragmentos f"
            " JOIN documentos d ON d.id=f.documento_id WHERE f.usuario_id=?", (usuario_id,)).fetchone()
        return tuple(r)


def eliminar(doc_id: int) -> None:
    with transaccion(config.ARCHIVOS_DB) as con:
        con.execute("DELETE FROM fragmentos WHERE documento_id=?", (doc_id,))
        con.execute("DELETE FROM documentos WHERE id=?", (doc_id,))


def contar_por_estado() -> dict[str, int]:
    with conectar(config.ARCHIVOS_DB) as con:
        return {r[0]: r[1] for r in con.execute("SELECT estado, COUNT(*) FROM documentos GROUP BY estado")}


def total_fragmentos() -> int:
    with conectar(config.ARCHIVOS_DB) as con:
        return con.execute("SELECT COUNT(*) FROM fragmentos").fetchone()[0]
