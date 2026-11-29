"""Motor del modelo ÚNICO multimodal (Hugging Face, corre local con MLX).

Un solo modelo (por defecto Gemma 4 E4B, 4 bits) recibe texto, imágenes y audio:
  * texto            -> responde / resume
  * imagen           -> describe y transcribe el texto visible (también páginas escaneadas)
  * audio (<=30 s)   -> transcribe; los audios largos se parten en segmentos
Requisitos: RF003 (procesar cada modalidad), RF006 (generar respuestas), CU-006 paso 1
(selección del modo de llamada según la modalidad del contexto).

MLX trabaja con streams por hilo, así que el modelo vive en UN hilo dedicado y las
peticiones llegan por una cola con prioridad: las consultas del usuario (prioridad 0)
pasan antes que el procesamiento de archivos en segundo plano (prioridad 1).
Es la misma idea del bot del sindicato, extendida a imágenes y audio.
"""
from __future__ import annotations

import itertools
import logging
import queue
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from .. import config

log = logging.getLogger("pmi.modelo")

PRIORIDAD_CONSULTA = 0
PRIORIDAD_INGESTA = 1
_FIN = object()


class ErrorModelo(RuntimeError):
    """`codigo` identifica la causa (ver docs/ERRORES.md): MODELO_CARGANDO, MODELO_NO_DISPONIBLE,
    TIEMPO_EXCEDIDO o FALLA_GENERACION."""

    def __init__(self, mensaje: str, codigo: str = "FALLA_GENERACION") -> None:
        super().__init__(mensaje)
        self.codigo = codigo


@dataclass
class Generacion:
    """Resultado en curso: se itera para recibir el texto y al final trae los tokens."""
    _salida: queue.Queue = field(default_factory=queue.Queue)
    tokens_entrada: int = 0
    tokens_salida: int = 0
    cancelar: threading.Event = field(default_factory=threading.Event)

    def __iter__(self) -> Iterator[str]:
        while (item := self._salida.get()) is not _FIN:
            if isinstance(item, Exception):
                raise item
            yield item

    def texto(self) -> str:
        return limpiar_salida("".join(self))


_PENSAMIENTO = re.compile(r"<think>.*?</think>|<\|channel\>thought.*?<channel\|>", re.S)


def limpiar_salida(texto: str) -> str:
    texto = _PENSAMIENTO.sub("", texto)
    for marca in ("<end_of_turn>", "<eos>", "<turn|>", "<|im_end|>"):
        texto = texto.replace(marca, "")
    return texto.strip()


def _normalizar_mensajes(mensajes: list[dict]) -> list[dict]:
    """Une el mensaje de sistema con el primer turno del usuario.

    Así funciona igual con cualquier plantilla de chat (algunas no aceptan rol «system»).
    """
    sistema = "\n\n".join(m["content"] for m in mensajes if m["role"] == "system")
    resto = [dict(m) for m in mensajes if m["role"] != "system"]
    if sistema:
        if resto and resto[0]["role"] == "user":
            resto[0]["content"] = f"{sistema}\n\n{resto[0]['content']}"
        else:
            resto.insert(0, {"role": "user", "content": sistema})
    return resto


class MotorBase:
    nombre = "base"

    def __init__(self) -> None:
        self.listo = threading.Event()
        self.error: str | None = None
        self.modelo_id = config.MODELO_ID
        self._cola: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = itertools.count()
        self.en_cola = 0
        threading.Thread(target=self._trabajador, daemon=True, name=f"modelo-{self.nombre}").start()

    # --- API pública -------------------------------------------------------------------------
    def generar(self, mensajes: list[dict], *, imagenes: list[str] | None = None, audios: list[str] | None = None,
                max_tokens: int = config.MAX_TOKENS_RESPUESTA, temperatura: float = config.TEMPERATURA,
                prioridad: int = PRIORIDAD_CONSULTA, tarea: str = "responder") -> Generacion:
        """Encola la petición y devuelve un objeto iterable con el texto que se va generando."""
        g = Generacion()
        if not self.listo.wait(timeout=180):
            raise ErrorModelo("El modelo todavía se está cargando. Intenta de nuevo en unos segundos.",
                              "MODELO_CARGANDO")
        if self.error:
            raise ErrorModelo(f"El modelo no está disponible porque falló al cargar ({self.error[:160]}). "
                              "Avísale al administrador.", "MODELO_NO_DISPONIBLE")
        trabajo = (_normalizar_mensajes(mensajes), imagenes or [], audios or [], max_tokens, temperatura, tarea, g)
        self.en_cola += 1
        self._cola.put((prioridad, next(self._seq), trabajo))
        return g

    def estado(self) -> dict:
        return {"motor": self.nombre, "modelo": self.modelo_id, "listo": self.listo.is_set() and not self.error,
                "error": self.error, "en_cola": self.en_cola, "adaptador": config.ADAPTER_PATH or None}

    # --- hilo dedicado -----------------------------------------------------------------------
    def _cargar(self) -> None:
        raise NotImplementedError

    def _ejecutar(self, mensajes, imagenes, audios, max_tokens, temperatura, tarea, g: Generacion) -> None:
        raise NotImplementedError

    def _trabajador(self) -> None:
        try:
            self._cargar()
        except Exception as e:  # noqa: BLE001
            log.exception("Fallo al cargar el modelo")
            self.error = str(e)
        finally:
            self.listo.set()
        while True:
            _, _, trabajo = self._cola.get()
            g: Generacion = trabajo[-1]
            try:
                if not g.cancelar.is_set():
                    self._ejecutar(*trabajo)
            except Exception as e:  # noqa: BLE001
                log.exception("Fallo en la generación")
                g._salida.put(ErrorModelo(f"El modelo falló al generar la respuesta ({str(e)[:160]}).",
                                          "FALLA_GENERACION"))
            finally:
                self.en_cola -= 1
                g._salida.put(_FIN)


class MotorMLX(MotorBase):
    """Modelo real: mlx-vlm sobre Apple Silicon (GPU del M4)."""
    nombre = "mlx"

    def _cargar(self) -> None:
        from mlx_vlm import load
        from mlx_vlm.prompt_utils import apply_chat_template

        t = time.time()
        adaptador = config.ADAPTER_PATH or None
        self.model, self.processor = load(config.MODELO_ID, adapter_path=adaptador)
        self.cfg = self.model.config
        self._plantilla = apply_chat_template
        self._precalentar()
        log.info("Modelo %s listo en %.1f s (adaptador: %s)", config.MODELO_ID, time.time() - t, adaptador)

    def _precalentar(self) -> None:
        from mlx_vlm import stream_generate

        prompt = self._plantilla(self.processor, self.cfg, [{"role": "user", "content": "Hola"}])
        for _ in stream_generate(self.model, self.processor, prompt, max_tokens=1):
            pass

    def _ejecutar(self, mensajes, imagenes, audios, max_tokens, temperatura, tarea, g: Generacion) -> None:
        from mlx_vlm import stream_generate

        prompt = self._plantilla(self.processor, self.cfg, mensajes, num_images=len(imagenes),
                                 num_audios=len(audios), enable_thinking=False)
        inicio = time.time()
        ultimo = None
        for r in stream_generate(self.model, self.processor, prompt, image=imagenes or None, audio=audios or None,
                                 max_tokens=max_tokens, temperature=temperatura, skip_special_tokens=True):
            ultimo = r
            if r.text:
                g._salida.put(r.text)
            if g.cancelar.is_set():
                break
            if time.time() - inicio > config.TIEMPO_MAX_GENERACION_S:
                g._salida.put(ErrorModelo("La respuesta tardó demasiado y se detuvo. Intenta con una pregunta más "
                                          "concreta o con menos archivos a la vez.", "TIEMPO_EXCEDIDO"))
                break
        if ultimo is not None:
            g.tokens_entrada = int(ultimo.prompt_tokens or 0)
            g.tokens_salida = int(ultimo.generation_tokens or 0)


class MotorSimulado(MotorBase):
    """Respuestas deterministas para probar la plataforma sin GPU (MODELO_BACKEND=mock)."""
    nombre = "mock"

    def _cargar(self) -> None:
        self.modelo_id = "simulado"

    def _ejecutar(self, mensajes, imagenes, audios, max_tokens, temperatura, tarea, g: Generacion) -> None:
        ultimo = mensajes[-1]["content"]
        if tarea == "describir_imagen":
            texto = ("Descripción: la imagen muestra un objeto de prueba sobre fondo claro.\n"
                     "Texto visible: PRUEBA PMI 2026")
        elif tarea == "ocr_pagina":
            texto = "Texto de la página escaneada (simulado): Informe trimestral, total 1.2 M."
        elif tarea == "traducir_consulta":
            texto = "ventas totales del trimestre"
        elif tarea == "transcribir_audio":
            texto = "Hola, esta es una transcripción simulada del audio de prueba."
        else:
            if "NO_ENCONTRADO" in ultimo and "zzz" in ultimo.lower():
                texto = "NO_ENCONTRADO"
                g._salida.put(texto)
                return
            cita = " [1]" if "[1]" in ultimo else ""
            texto = f"Respuesta simulada basada en el contenido proporcionado{cita}. Todo funciona de punta a punta."
        palabras = texto.split(" ")
        for i, p in enumerate(palabras):
            if g.cancelar.is_set():
                break
            g._salida.put(p + (" " if i < len(palabras) - 1 else ""))
            time.sleep(0.005)
        g.tokens_entrada = sum(len(m["content"]) for m in mensajes) // 4 + 256 * (len(imagenes) + len(audios))
        g.tokens_salida = len(palabras)


def crear_motor() -> MotorBase:
    if config.MODELO_BACKEND == "mock":
        return MotorSimulado()
    return MotorMLX()
