"""Codificador para la búsqueda semántica (embeddings de texto multilingüe).

Todo el contenido (texto, transcripciones de audio, descripciones de imágenes y páginas
escaneadas) llega aquí ya convertido en texto por el modelo multimodal, por lo que un
único espacio vectorial sirve para buscar entre todas las modalidades (RAG multimodal).

Corre con MLX en la GPU del M4 (mismo motor que el modelo principal). No usa PyTorch: en la
instalación de la Mac, tenerlo junto a `transformers` 5.x impedía importar `AutoProcessor`
y el modelo multimodal no cargaba.
Igual que el motor principal, vive en un hilo dedicado porque MLX trabaja con streams por hilo.
Si EMBED_MODEL está vacío o el codificador falla, la plataforma usa solo BM25.
Requisitos: RF003 (generar embeddings), RF005 (búsqueda por significado).
"""
from __future__ import annotations

import logging
import queue
import threading
from pathlib import Path

import numpy as np

from .. import config

log = logging.getLogger("pmi.embeddings")

# Solo lo necesario del repositorio (evita bajar las variantes ONNX/OpenVINO y el .bin de PyTorch)
ARCHIVOS_EMBEDDINGS = ["*.json", "*.safetensors", "sentencepiece*", "tokenizer*", "1_Pooling/*"]


def descargar(modelo_id: str) -> Path:
    from huggingface_hub import snapshot_download

    return Path(snapshot_download(modelo_id, allow_patterns=ARCHIVOS_EMBEDDINGS))


class Codificador:
    def __init__(self) -> None:
        self.modelo_id = config.EMBED_MODEL
        self.error: str | None = None
        self.dimension: int | None = None
        self._listo = threading.Event()
        self._cola: queue.Queue = queue.Queue()
        if not self.modelo_id:
            return
        threading.Thread(target=self._trabajador, daemon=True, name="embeddings").start()
        self._listo.wait(timeout=600)
        if self.error:
            log.error("Embeddings no disponibles (%s); se usará solo BM25", self.error)

    @property
    def activo(self) -> bool:
        return self._listo.is_set() and self.error is None and self.dimension is not None

    # ---- hilo dedicado -------------------------------------------------------------------
    def _cargar(self):
        import mlx.core as mx
        from mlx_vlm.embedding_loader import load_embedding_model
        from mlx_vlm.models.pooling import read_pooling_config
        from transformers import AutoTokenizer

        ruta = descargar(self.modelo_id)
        modelo = load_embedding_model(ruta)
        modelo.pooling_config = read_pooling_config(ruta)
        tok = AutoTokenizer.from_pretrained(str(ruta))
        maximo = min(int(getattr(tok, "model_max_length", 512) or 512), 512)

        def codificar(textos: list[str]) -> np.ndarray:
            enc = tok(textos, padding=True, truncation=True, max_length=maximo, return_tensors="np")
            out = modelo(mx.array(enc["input_ids"]), attention_mask=mx.array(enc["attention_mask"]))
            mx.eval(out.text_embeds)
            return np.array(out.text_embeds.astype(mx.float32), dtype=np.float32)

        self.dimension = int(codificar(["prueba"]).shape[1])
        return codificar

    def _trabajador(self) -> None:
        try:
            codificar = self._cargar()
            log.info("Embeddings %s listos con MLX (dim=%s)", self.modelo_id, self.dimension)
        except Exception as e:  # noqa: BLE001
            log.exception("No se pudo cargar el modelo de embeddings")
            self.error = str(e)
            return
        finally:
            self._listo.set()
        while True:
            textos, salida = self._cola.get()
            try:
                partes = [codificar(textos[i:i + 16]) for i in range(0, len(textos), 16)]
                salida.put(np.vstack(partes))
            except Exception as e:  # noqa: BLE001
                salida.put(e)

    # ---- API pública ---------------------------------------------------------------------
    def _encode(self, textos: list[str]) -> np.ndarray:
        if not self.activo:
            raise RuntimeError(f"Embeddings no disponibles: {self.error}")
        salida: queue.Queue = queue.Queue()
        self._cola.put((textos, salida))
        r = salida.get()
        if isinstance(r, Exception):
            raise r
        return r

    def _prefijo(self, tipo: str) -> str:
        # Los modelos E5 esperan estos prefijos; para otros modelos no estorban.
        return f"{tipo}: " if "e5" in self.modelo_id.lower() else ""

    def pasajes(self, textos: list[str]) -> np.ndarray:
        return self._encode([self._prefijo("passage") + t for t in textos])

    def consulta(self, texto: str) -> np.ndarray:
        return self._encode([self._prefijo("query") + texto])[0]
