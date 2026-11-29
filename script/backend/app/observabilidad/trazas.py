"""Trazas de cada solicitud (observabilidad).

Cada consulta o ingesta crea una `Traza`; cada etapa se mide con `with traza.paso("..."):`
y cada llamada al modelo suma sus tokens. Al cerrar, todo se guarda en monitoreo.db.
Requisitos: RF007, CU-003 paso 6, CU-006 paso 6 (registrar la traza de la solicitud).
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import contextmanager

from .. import config
from ..db import monitoreo
from ..db.base import ahora

log = logging.getLogger("pmi.trazas")


class Traza:
    def __init__(self, tipo: str, usuario_id: int | None, resumen: str = "") -> None:
        self.id = uuid.uuid4().hex[:16]
        self.t0 = time.perf_counter()
        self.datos: dict = {
            "id": self.id, "tipo": tipo, "usuario_id": usuario_id, "inicio": ahora(), "estado": "ok",
            "ruta": [], "modelo": config.MODELO_ID, "llamadas_modelo": 0, "tokens_entrada": 0,
            "tokens_salida": 0, "costo": 0.0, "fragmentos": 0, "relevancia": None, "apego": None,
            "error": None, "resumen": resumen,
        }
        self.pasos: list[dict] = []
        self._cerrada = False

    def _ms(self) -> int:
        return int((time.perf_counter() - self.t0) * 1000)

    @contextmanager
    def paso(self, nombre: str, **detalle):
        inicio = self._ms()
        registro = {"nombre": nombre, "desfase_ms": inicio, "duracion_ms": 0, "detalle": dict(detalle)}
        self.pasos.append(registro)
        try:
            yield registro["detalle"]
        except Exception as e:
            registro["detalle"]["error"] = str(e)[:300]
            raise
        finally:
            registro["duracion_ms"] = self._ms() - inicio

    def llamada_modelo(self, tokens_entrada: int, tokens_salida: int) -> None:
        self.datos["llamadas_modelo"] += 1
        self.datos["tokens_entrada"] += int(tokens_entrada or 0)
        self.datos["tokens_salida"] += int(tokens_salida or 0)
        total = self.datos["tokens_entrada"] + self.datos["tokens_salida"]
        self.datos["costo"] = round(total / 1000 * config.COSTO_POR_1K_TOKENS, 6)

    def set(self, **campos) -> None:
        self.datos.update(campos)

    def error(self, mensaje: str, estado: str = "error") -> None:
        self.datos["estado"] = estado
        self.datos["error"] = mensaje[:500]

    def cerrar(self) -> None:
        if self._cerrada:
            return
        self._cerrada = True
        self.datos["latencia_ms"] = self._ms()
        try:
            monitoreo.guardar_solicitud(self.datos, self.pasos)
        except Exception:  # noqa: BLE001 — el monitoreo nunca debe tumbar la plataforma (CU-007 3a)
            log.exception("No se pudo guardar la traza %s", self.id)
