"""RF002 · RF003 · RF004 — CU-002 Cargar archivos, CU-003 Procesar, CU-004 Gestionar archivos.

POST   /api/v1/documentos                    carga uno o varios archivos (se validan y quedan «En cola»)
GET    /api/v1/documentos                    lista los archivos (los propios; el administrador puede ver todos)
GET    /api/v1/documentos/formatos           formatos admitidos por tipo (para el selector del chat)
GET    /api/v1/documentos/{id}               detalle: estado, error, ruta de procesamiento, metadatos
GET    /api/v1/documentos/{id}/archivo       descarga/vista del archivo original
GET    /api/v1/documentos/{id}/fragmentos    contenido extraído (transparencia)
DELETE /api/v1/documentos/{id}               elimina el archivo, sus fragmentos y sus vectores
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import config, servicios
from ..db import archivos, monitoreo, usuarios
from ..ingesta.pipeline import ruta_absoluta
from ..ingesta.router import GRUPOS, VIDEO, ArchivoRechazado
from ..seguridad.auth import puede_ver, usuario_con_password_vigente

router = APIRouter(prefix="/api/v1/documentos", tags=["RF002-RF004 Documentos"])


def _publico(d: dict, nombres: dict[int, str] | None = None) -> dict:
    d = dict(d)
    d.pop("ruta", None)
    d.pop("sha256", None)
    if nombres is not None:
        d["propietario"] = nombres.get(d["usuario_id"], "—")
    return d


def _propio(doc_id: int, u: dict) -> dict:
    d = archivos.obtener(doc_id)
    if d is None or not puede_ver(u, d["usuario_id"]):
        raise HTTPException(404, "Archivo no encontrado.")
    return d


@router.get("/formatos")
def formatos():
    return {"grupos": GRUPOS, "video_no_admitido": sorted(VIDEO), "max_mb": config.MAX_MB_ARCHIVO,
            "max_archivos": config.MAX_ARCHIVOS_POR_CARGA, "max_minutos_audio": config.MAX_MINUTOS_AUDIO}


@router.post("")
def cargar(archivos_subidos: list[UploadFile] = File(..., alias="archivos"),
           u: dict = Depends(usuario_con_password_vigente)):
    if len(archivos_subidos) > config.MAX_ARCHIVOS_POR_CARGA:
        raise HTTPException(400, f"Máximo {config.MAX_ARCHIVOS_POR_CARGA} archivos por carga.")
    aceptados, rechazados = [], []
    for a in archivos_subidos:  # CU-002 paso 4 y alternativa 4a (se continúa con los válidos)
        try:
            doc = servicios.ingestor.registrar(u["id"], a.filename or "archivo", a.file)
            aceptados.append(_publico(doc))
        except ArchivoRechazado as e:
            rechazados.append({"nombre": a.filename, "motivo": str(e)})
        finally:
            a.file.close()
    if rechazados:
        monitoreo.registrar_evento(u["id"], "archivos_rechazados", {"rechazados": rechazados})
    return {"aceptados": aceptados, "rechazados": rechazados}


@router.get("")
def listar(todos: bool = False, u: dict = Depends(usuario_con_password_vigente)):
    ver_todos = todos and u["perfil"] == "administrador"
    docs = archivos.listar(None if ver_todos else u["id"])
    nombres = usuarios.nombres({d["usuario_id"] for d in docs})
    return {"documentos": [_publico(d, nombres) for d in docs], "todos": ver_todos}


@router.get("/{doc_id}")
def detalle(doc_id: int, u: dict = Depends(usuario_con_password_vigente)):
    d = _propio(doc_id, u)
    return _publico(d, usuarios.nombres({d["usuario_id"]}))


@router.get("/{doc_id}/archivo")
def original(doc_id: int, descargar: bool = False, u: dict = Depends(usuario_con_password_vigente)):
    d = _propio(doc_id, u)
    ruta = ruta_absoluta(d)
    if not ruta.exists():
        raise HTTPException(410, "Fuente ya no disponible.")
    return FileResponse(ruta, media_type=d["mime"], filename=d["nombre"],
                        content_disposition_type="attachment" if descargar else "inline")


@router.get("/{doc_id}/fragmentos")
def fragmentos(doc_id: int, u: dict = Depends(usuario_con_password_vigente)):
    _propio(doc_id, u)
    return {"fragmentos": archivos.fragmentos_de([doc_id])}


@router.delete("/{doc_id}")
def eliminar(doc_id: int, u: dict = Depends(usuario_con_password_vigente)):
    d = archivos.obtener(doc_id)
    if d is None:
        raise HTTPException(404, "Archivo no encontrado.")
    if not puede_ver(u, d["usuario_id"]):  # CU-004 exc. 4c
        raise HTTPException(403, "No tienes permiso para eliminar este archivo.")
    try:
        servicios.ingestor.eliminar(d)
    except Exception as e:  # noqa: BLE001 — CU-004 exc. 7a
        raise HTTPException(500, f"No se pudo eliminar; el archivo se conservó. Detalle: {e}") from e
    monitoreo.registrar_evento(u["id"], "archivo_eliminado",
                               {"documento_id": doc_id, "nombre": d["nombre"], "propietario": d["usuario_id"]})
    return {"ok": True, "mensaje": f"«{d['nombre']}» se eliminó junto con su contenido."}
