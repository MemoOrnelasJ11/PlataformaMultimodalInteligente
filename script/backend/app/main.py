"""API de la Plataforma Multimodal Inteligente (PMI).

Arranque (desde script/backend/):
    uvicorn app.main:app --port 8010
El backend también sirve el frontend (script/frontend/) en la misma dirección.
"""
from __future__ import annotations

import asyncio
import logging
import logging.handlers
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, servicios
from .api import consultas, conversaciones, documentos, monitoreo, sesiones, usuarios
from .db import inicializar_todo
from .db import usuarios as db_usuarios
from .db.vectores import BaseVectorial
from .ingesta.pipeline import Ingestor
from .modelo.motor import crear_motor
from .rag.embeddings import Codificador
from .rag.orquestador import Orquestador
from .rag.recuperador import Recuperador


def _configurar_logs() -> None:
    config.asegurar_carpetas()
    formato = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    archivo = logging.handlers.RotatingFileHandler(config.LOG_FILE, maxBytes=5_000_000, backupCount=3,
                                                   encoding="utf-8")
    archivo.setFormatter(formato)
    consola = logging.StreamHandler()
    consola.setFormatter(formato)
    raiz = logging.getLogger("pmi")
    raiz.setLevel(logging.INFO)
    if not raiz.handlers:
        raiz.addHandler(archivo)
        raiz.addHandler(consola)


log = logging.getLogger("pmi.main")


def iniciar_servicios() -> None:
    inicializar_todo()
    servicios.motor = crear_motor()  # el modelo carga en segundo plano; /api/v1/salud avisa cuando está listo
    servicios.codificador = Codificador()
    servicios.vectores = BaseVectorial(servicios.codificador.dimension)
    servicios.recuperador = Recuperador(servicios.codificador, servicios.vectores)
    servicios.ingestor = Ingestor(servicios.motor, servicios.codificador, servicios.vectores)
    servicios.orquestador = Orquestador(servicios.motor, servicios.recuperador)
    if db_usuarios.total() == 0:
        log.warning("No hay cuentas. Crea el administrador con:  ./crear_admin.sh")


@asynccontextmanager
async def lifespan(_: FastAPI):
    _configurar_logs()
    await asyncio.to_thread(iniciar_servicios)
    log.info("PMI lista en http://localhost:%s", config.PUERTO)
    yield


app = FastAPI(title="Plataforma Multimodal Inteligente", version="1.4", lifespan=lifespan,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")


@app.middleware("http")
async def seguridad_http(request: Request, call_next):
    # Defensa CSRF: toda petición que modifica datos debe venir del propio frontend.
    if request.method in {"POST", "PATCH", "PUT", "DELETE"} and request.url.path.startswith("/api/"):
        if request.headers.get("x-pmi") != "1":
            return JSONResponse({"detail": "Solicitud no permitida."}, status_code=403)
    respuesta = await call_next(request)
    respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
    respuesta.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    respuesta.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        respuesta.headers.setdefault("Cache-Control", "no-store")
    return respuesta


for r in (sesiones.router, documentos.router, consultas.router, conversaciones.router, monitoreo.router,
          usuarios.router):
    app.include_router(r)


@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(config.FRONTEND_DIR / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=config.FRONTEND_DIR), name="frontend")
