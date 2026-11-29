"""Herramientas de línea de comandos (se ejecutan desde script/backend/).

    python -m app.cli crear-admin          crea la primera cuenta de administrador (instalación)
    python -m app.cli descargar-modelos    descarga de Hugging Face el modelo y los embeddings
    python -m app.cli probar-modelo        prueba el modelo con texto, imagen y audio
    python -m app.cli reindexar            regenera los vectores (tras cambiar EMBED_MODEL)
    python -m app.cli estado               resumen de las bases de datos
"""
from __future__ import annotations

import argparse
import getpass
import sys
import time

from . import config
from .db import archivos, inicializar_todo, usuarios


def crear_admin() -> None:
    inicializar_todo()
    print("== Crear cuenta de administrador ==")
    nombre = input("Nombre: ").strip() or "Administrador"
    correo = input("Correo (con él inicias sesión): ").strip().lower()
    if not correo or "@" not in correo:
        sys.exit("Correo no válido.")
    if usuarios.obtener_por_correo(correo):
        sys.exit("Ese correo ya existe.")
    while True:
        p1 = getpass.getpass(f"Contraseña (mín. {config.LONGITUD_MIN_PASSWORD} caracteres): ")
        p2 = getpass.getpass("Repite la contraseña: ")
        if p1 != p2:
            print("No coinciden, intenta de nuevo.")
        elif len(p1) < config.LONGITUD_MIN_PASSWORD:
            print("Muy corta.")
        else:
            break
    u = usuarios.crear(nombre, correo, "administrador", p1, debe_cambiar=False)
    print(f"Listo: {u['nombre']} <{u['correo']}> es administrador.")


def descargar_modelos() -> None:
    from huggingface_hub import snapshot_download

    print(f"Descargando modelo multimodal {config.MODELO_ID} (≈6 GB la primera vez)…")
    snapshot_download(config.MODELO_ID)
    if config.EMBED_MODEL:
        from .rag.embeddings import descargar

        print(f"Descargando embeddings {config.EMBED_MODEL}…")
        descargar(config.EMBED_MODEL)
    print("Modelos listos en la caché de Hugging Face (~/.cache/huggingface).")


def probar_modelo(imagen: str | None, audio: str | None) -> None:
    from .modelo.motor import crear_motor

    m = crear_motor()
    print("Cargando modelo…")
    t = time.time()
    m.listo.wait()
    if m.error:
        sys.exit(f"ERROR al cargar: {m.error}")
    print(f"Cargado en {time.time() - t:.1f} s")
    pruebas = [("texto", {"tarea": "responder"}, "Resume en una oración qué es la fotosíntesis.")]
    if imagen:
        pruebas.append(("imagen", {"imagenes": [imagen], "tarea": "describir_imagen"}, "Describe esta imagen."))
    if audio:
        pruebas.append(("audio", {"audios": [audio], "tarea": "transcribir_audio"}, "Transcribe este audio."))
    for nombre, extra, prompt in pruebas:
        t = time.time()
        g = m.generar([{"role": "user", "content": prompt}], max_tokens=200, **extra)
        texto = g.texto()
        print(f"\n[{nombre}] {time.time() - t:.1f} s · {g.tokens_entrada}→{g.tokens_salida} tokens\n{texto}")


def reindexar() -> None:
    from .db.vectores import BaseVectorial
    from .ingesta.pipeline import Ingestor
    from .modelo.motor import MotorSimulado
    from .rag.embeddings import Codificador

    inicializar_todo()
    cod = Codificador()
    if not cod.activo:
        sys.exit("EMBED_MODEL está vacío o no cargó; no hay nada que reindexar.")
    ing = Ingestor(MotorSimulado(), cod, BaseVectorial(cod.dimension))
    print(f"Vectores regenerados: {ing.reindexar_todo()}")


def estado() -> None:
    inicializar_todo()
    print(f"Usuarios: {usuarios.total()}")
    print(f"Archivos por estado: {archivos.contar_por_estado()}")
    print(f"Fragmentos: {archivos.total_fragmentos()}")
    print(f"Bases en: {config.DB_DIR}")


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("crear-admin")
    sub.add_parser("descargar-modelos")
    pm = sub.add_parser("probar-modelo")
    pm.add_argument("--imagen")
    pm.add_argument("--audio")
    sub.add_parser("reindexar")
    sub.add_parser("estado")
    a = p.parse_args()
    if a.cmd == "crear-admin":
        crear_admin()
    elif a.cmd == "descargar-modelos":
        descargar_modelos()
    elif a.cmd == "probar-modelo":
        probar_modelo(a.imagen, a.audio)
    elif a.cmd == "reindexar":
        reindexar()
    else:
        estado()


if __name__ == "__main__":
    main()
