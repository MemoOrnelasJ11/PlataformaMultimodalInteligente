"""Orquestación de la ingesta: carga, validación, cola y procesamiento en segundo plano.

    CU-002 Cargar archivos            -> Ingestor.registrar()
    CU-003 Procesar archivo           -> Ingestor._procesar()   (corre en un hilo aparte)
    CU-004 Eliminar archivo           -> Ingestor.eliminar()
Requisitos: RF002, RF003, RF004.
"""
from __future__ import annotations

import hashlib
import logging
import queue
import re
import shutil
import threading
import time
import unicodedata
import uuid
from pathlib import Path

from .. import config
from ..db import archivos, monitoreo
from ..db.vectores import BaseVectorial
from ..modelo.motor import ErrorModelo, MotorBase
from ..observabilidad.trazas import Traza
from ..rag.embeddings import Codificador
from .extractores import Cancelado, Contexto, extraer
from .fragmentos import fragmentar
from .router import ArchivoRechazado, NOMBRE_MODALIDAD
from .validacion import validar

log = logging.getLogger("pmi.ingesta")


def nombre_seguro(nombre: str) -> str:
    nombre = unicodedata.normalize("NFKC", Path(nombre).name).strip() or "archivo"
    nombre = re.sub(r"[^\w.\- ()áéíóúÁÉÍÓÚñÑüÜ]", "_", nombre)
    return nombre[:150]


def ruta_absoluta(doc: dict) -> Path:
    return config.ALMACEN_DIR / doc["ruta"]


class Ingestor:
    def __init__(self, motor: MotorBase, codificador: Codificador, vectores: BaseVectorial) -> None:
        self.motor = motor
        self.codificador = codificador
        self.vectores = vectores
        self._cola: queue.Queue[int] = queue.Queue()
        self._cancelar: set[int] = set()
        self._actual: int | None = None
        threading.Thread(target=self._trabajador, daemon=True, name="ingesta").start()
        for doc_id in archivos.pendientes():  # reanuda lo que quedó en cola
            self._cola.put(doc_id)

    # ------------------------------------------------------------------ CU-002
    def registrar(self, usuario_id: int, nombre_original: str, origen) -> dict:
        """Guarda un archivo subido, lo valida y lo deja «En cola». Lanza ArchivoRechazado."""
        nombre = nombre_seguro(nombre_original)
        tmp = config.TMP_DIR / f"subida_{uuid.uuid4().hex}"
        h = hashlib.sha256()
        tamano = 0
        limite = config.MAX_MB_ARCHIVO * 1024 * 1024
        try:
            with open(tmp, "wb") as out:
                while bloque := origen.read(1024 * 1024):
                    tamano += len(bloque)
                    if tamano > limite:
                        raise ArchivoRechazado(f"El archivo excede el tamaño permitido ({config.MAX_MB_ARCHIVO} MB).")
                    h.update(bloque)
                    out.write(bloque)
            det, meta = validar(nombre, tmp, tamano)
            carpeta = config.ALMACEN_DIR / str(usuario_id)
            carpeta.mkdir(parents=True, exist_ok=True)
            relativo = f"{usuario_id}/{uuid.uuid4().hex[:10]}_{nombre}"
            shutil.move(str(tmp), config.ALMACEN_DIR / relativo)
        finally:
            tmp.unlink(missing_ok=True)
        doc = archivos.crear(usuario_id, nombre, relativo, det.modalidad, det.formato, det.mime, tamano,
                             h.hexdigest(), meta)
        monitoreo.registrar_evento(usuario_id, "archivo_cargado",
                                   {"documento_id": doc["id"], "nombre": nombre, "formato": det.formato})
        self._cola.put(doc["id"])
        return doc

    # ------------------------------------------------------------------ CU-003
    def _trabajador(self) -> None:
        while True:
            doc_id = self._cola.get()
            if doc_id in self._cancelar:
                self._cancelar.discard(doc_id)
                continue
            self._actual = doc_id
            try:
                self._procesar(doc_id)
            except Exception:  # noqa: BLE001
                log.exception("Error inesperado procesando %s", doc_id)
            finally:
                self._actual = None
                self._cancelar.discard(doc_id)

    def _procesar(self, doc_id: int) -> None:
        doc = archivos.obtener(doc_id)
        if doc is None or doc["estado"] not in ("en_cola",):
            return
        traza = Traza("ingesta", doc["usuario_id"], resumen=doc["nombre"])
        ultimo = [0.0]

        def progreso(pct: int, etapa: str) -> None:
            if time.time() - ultimo[0] > 0.4 or pct >= 99:
                ultimo[0] = time.time()
                archivos.actualizar_estado(doc_id, "procesando", progreso=max(1, min(99, pct)), etapa=etapa)

        archivos.actualizar_estado(doc_id, "procesando", progreso=1, etapa="Enrutando por modalidad")
        ext = Path(doc["nombre"]).suffix.lower().lstrip(".")
        ctx = Contexto(doc["nombre"], ruta_absoluta(doc), self.motor, traza, progreso,
                       lambda: doc_id in self._cancelar)
        try:
            with traza.paso("enrutador", modalidad=doc["modalidad"], formato=doc["formato"]):
                pass
            res = None
            for intento in (1, 2):  # CU-003 exc. 2b: un reintento si el modelo falla
                try:
                    with traza.paso("extraccion", intento=intento) as det:
                        res = extraer(doc["modalidad"], ext, ctx)
                        det["segmentos"] = len(res.segmentos)
                    break
                except ErrorModelo:
                    if intento == 2:
                        raise
                    time.sleep(2)
            assert res is not None
            if not any(s["texto"].strip() for s in res.segmentos):
                raise _SinContenido()

            progreso(92, "Fragmentando y generando embeddings")
            with traza.paso("fragmentacion") as det:
                frags = fragmentar(res.segmentos)
                det["fragmentos"] = len(frags)
                det["sospechosos"] = sum(f["sospechoso"] for f in frags)
            ids = archivos.guardar_fragmentos(doc_id, doc["usuario_id"], frags)
            try:
                if self.codificador.activo and self.vectores.activa:
                    with traza.paso("embeddings", modelo=self.codificador.modelo_id):
                        vecs = self.codificador.pasajes([f["texto"] for f in frags])
                    with traza.paso("base_vectorial"):
                        self.vectores.eliminar_documento(doc_id)
                        self.vectores.insertar(ids, vecs, doc["usuario_id"], doc_id)
            except Exception as e:  # CU-003 exc. 5a: se descarta lo almacenado parcialmente
                archivos.guardar_fragmentos(doc_id, doc["usuario_id"], [])
                try:
                    self.vectores.eliminar_documento(doc_id)
                except Exception:  # noqa: BLE001
                    pass
                raise RuntimeError(f"Falla en la base vectorial: {e}") from e

            meta = {**doc["meta"], **res.meta, "modalidades": res.modalidades,
                    "fragmentos_sospechosos": sum(f["sospechoso"] for f in frags)}
            pasos = [f"Enrutador de entradas: {NOMBRE_MODALIDAD[doc['modalidad']]} {doc['formato']}", *res.pasos,
                     f"Fragmentación: {len(frags)} fragmentos"]
            if self.codificador.activo:
                pasos.append(f"Embeddings ({self.codificador.modelo_id}) y base vectorial Qdrant")
            else:
                pasos.append("Índice por palabras (BM25)")
            archivos.actualizar_resultado(doc_id, meta=meta, ruta_proc=pasos, resumen=res.resumen)
            archivos.actualizar_estado(doc_id, "listo", progreso=100, etapa="Listo")
            traza.set(ruta=res.modalidades, fragmentos=len(frags))
        except Cancelado:
            archivos.actualizar_estado(doc_id, "cancelado", etapa="Procesamiento detenido")
            traza.error("Procesamiento cancelado por el usuario", estado="rechazada")
        except _SinContenido:
            archivos.actualizar_estado(doc_id, "error", etapa="Error", error="Error: sin contenido extraíble.")
            traza.error("Sin contenido extraíble")
        except ErrorModelo as e:
            archivos.actualizar_estado(doc_id, "error", etapa="Error",
                                       error=f"Error: servicio no disponible ({e}).")
            traza.error(str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("Fallo al procesar %s", doc["nombre"])
            archivos.actualizar_estado(doc_id, "error", etapa="Error", error=f"Error al procesar: {e}"[:400])
            traza.error(str(e))
        finally:
            traza.cerrar()

    # ------------------------------------------------------------------ CU-004
    def eliminar(self, doc: dict) -> None:
        """Borra vectores, fragmentos, metadatos y el archivo. Si algo falla, revierte."""
        doc_id = doc["id"]
        if doc["estado"] in ("en_cola", "procesando"):  # CU-004 alt. 4b: primero se detiene
            self._cancelar.add(doc_id)
            limite = time.time() + 60
            while self._actual == doc_id and time.time() < limite:
                time.sleep(0.2)
        self.vectores.eliminar_documento(doc_id)  # si falla, no se borró nada todavía
        try:
            archivos.eliminar(doc_id)
        except Exception:  # CU-004 exc. 7a: revertir -> volver a indexar los vectores
            frags = archivos.fragmentos_de([doc_id])
            if frags and self.codificador.activo:
                vecs = self.codificador.pasajes([f["texto"] for f in frags])
                self.vectores.insertar([f["id"] for f in frags], vecs, doc["usuario_id"], doc_id)
            raise
        try:
            ruta_absoluta(doc).unlink(missing_ok=True)
        except OSError:
            log.warning("No se pudo borrar el archivo físico de %s", doc_id)

    def reindexar_todo(self) -> int:
        """Vuelve a generar los vectores de todos los fragmentos (tras cambiar EMBED_MODEL)."""
        n = 0
        for doc in archivos.listar(None):
            frags = archivos.fragmentos_de([doc["id"]])
            if not frags or not self.codificador.activo:
                continue
            self.vectores.eliminar_documento(doc["id"])
            vecs = self.codificador.pasajes([f["texto"] for f in frags])
            self.vectores.insertar([f["id"] for f in frags], vecs, doc["usuario_id"], doc["id"])
            n += len(frags)
        return n

    def estado(self) -> dict:
        return {"en_cola": self._cola.qsize(), "procesando": self._actual}


class _SinContenido(Exception):
    pass
