"""Base de datos VECTORIAL (Qdrant en modo local, sin servidor aparte).

Carpeta: script/databases/vectores/
Guarda un vector por fragmento con su origen (usuario, documento, fragmento) y permite
la búsqueda por significado filtrada por usuario.
Requisitos: RF003 (almacenar vectores con metadatos), RF004 (borrarlos al eliminar),
            RF005 (búsqueda semántica).
"""
from __future__ import annotations

import logging
import threading

from .. import config

log = logging.getLogger("pmi.vectores")
COLECCION = "fragmentos"


class BaseVectorial:
    """Envoltura mínima sobre qdrant-client. Si no hay codificador semántico, queda inactiva."""

    def __init__(self, dimension: int | None) -> None:
        self.dimension = dimension
        self.cliente = None
        self.error: str | None = None
        self._lock = threading.Lock()  # el modo local de Qdrant no es seguro entre hilos
        if dimension is None:
            return
        try:
            from qdrant_client import QdrantClient, models

            self._m = models
            self.cliente = QdrantClient(path=str(config.VECTORES_DIR))
            if self.cliente.collection_exists(COLECCION):
                actual = self.cliente.get_collection(COLECCION).config.params.vectors.size  # type: ignore[union-attr]
                if actual != dimension:
                    log.warning("Cambió el modelo de embeddings (%s -> %s): se recrea la colección.", actual, dimension)
                    self.cliente.delete_collection(COLECCION)
            if not self.cliente.collection_exists(COLECCION):
                self.cliente.create_collection(
                    COLECCION,
                    vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
                )
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.cliente = None
            log.exception("No se pudo abrir Qdrant")

    @property
    def activa(self) -> bool:
        return self.cliente is not None

    def insertar(self, fragmento_ids: list[int], vectores, usuario_id: int, documento_id: int) -> None:
        if not self.activa:
            return
        m = self._m
        puntos = [
            m.PointStruct(id=fid, vector=[float(x) for x in vec],
                          payload={"usuario_id": usuario_id, "documento_id": documento_id})
            for fid, vec in zip(fragmento_ids, vectores)
        ]
        with self._lock:
            for i in range(0, len(puntos), 256):
                self.cliente.upsert(COLECCION, points=puntos[i:i + 256])  # type: ignore[union-attr]

    def buscar(self, vector, usuario_id: int, limite: int, documento_ids: list[int] | None = None) -> list[tuple[int, float]]:
        if not self.activa:
            return []
        m = self._m
        condiciones = [m.FieldCondition(key="usuario_id", match=m.MatchValue(value=usuario_id))]
        if documento_ids:
            condiciones.append(m.FieldCondition(key="documento_id", match=m.MatchAny(any=documento_ids)))
        with self._lock:
            r = self.cliente.query_points(  # type: ignore[union-attr]
                COLECCION, query=[float(x) for x in vector], query_filter=m.Filter(must=condiciones), limit=limite)
        return [(int(p.id), float(p.score)) for p in r.points]

    def eliminar_documento(self, documento_id: int) -> None:
        if not self.activa:
            return
        m = self._m
        with self._lock:
            self.cliente.delete(  # type: ignore[union-attr]
                COLECCION,
                points_selector=m.FilterSelector(filter=m.Filter(must=[
                    m.FieldCondition(key="documento_id", match=m.MatchValue(value=documento_id))])),
            )

    def contar(self) -> int:
        if not self.activa:
            return 0
        with self._lock:
            return self.cliente.count(COLECCION).count  # type: ignore[union-attr]
