"""Utilidades de audio: decodificar, medir duración y partir en segmentos.

El modelo escucha clips de hasta ~30 s, así que un MP3 largo se divide en segmentos
(por defecto de 28 s), se transcribe cada uno y luego se integran las transcripciones.
Requisitos: RF002 (validar duración / integridad del audio) y RF003 (ruta de audio).
"""
from __future__ import annotations

import logging
import uuid
import wave
from pathlib import Path

import numpy as np

from .. import config

log = logging.getLogger("pmi.audio")
SR = 16_000


class AudioIlegible(Exception):
    pass


def decodificar(ruta: Path, sr: int = SR) -> np.ndarray:
    """Devuelve el audio mono en float32 a `sr` Hz. Prueba varios decodificadores."""
    errores = []
    try:  # 1) el mismo lector que usa mlx-vlm (miniaudio o ffmpeg para M4A)
        from mlx_audio.audio_io import read

        datos, _ = read(str(ruta), dtype="float32", sample_rate=sr, nchannels=1)
        datos = np.asarray(datos, dtype=np.float32)
        return datos.mean(axis=1) if datos.ndim > 1 else datos
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        errores.append(f"mlx_audio: {e}")
    try:  # 2) miniaudio directo (WAV, MP3, FLAC, OGG)
        import miniaudio

        d = miniaudio.decode_file(str(ruta), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1,
                                  sample_rate=sr)
        return np.frombuffer(d.samples, dtype=np.float32).copy()
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        errores.append(f"miniaudio: {e}")
    try:  # 3) WAV PCM con la librería estándar
        with wave.open(str(ruta), "rb") as w:
            n, canales, ancho, tasa = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
            crudo = w.readframes(n)
        if ancho != 2:
            raise AudioIlegible("WAV con profundidad no soportada")
        x = np.frombuffer(crudo, dtype=np.int16).astype(np.float32) / 32768.0
        if canales > 1:
            x = x.reshape(-1, canales).mean(axis=1)
        if tasa != sr:
            pos = np.linspace(0, len(x) - 1, int(len(x) * sr / tasa))
            x = np.interp(pos, np.arange(len(x)), x).astype(np.float32)
        return x
    except Exception as e:  # noqa: BLE001
        errores.append(f"wave: {e}")
    sufijo = ""
    if ruta.suffix.lower() == ".m4a":
        sufijo = " Para M4A instala ffmpeg en la Mac: brew install ffmpeg"
    log.warning("No se pudo decodificar %s: %s", ruta.name, errores)
    raise AudioIlegible("No se pudo leer el audio (archivo dañado o códec no soportado)." + sufijo)


def escribir_wav(audio: np.ndarray, ruta: Path, sr: int = SR) -> None:
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def segmentar(audio: np.ndarray, sr: int = SR, segundos: int | None = None) -> list[tuple[float, float, Path]]:
    """Corta el audio en segmentos WAV temporales. Omite segmentos en silencio."""
    segundos = segundos or config.SEGUNDOS_POR_SEGMENTO_AUDIO
    paso = segundos * sr
    salida = []
    lote = uuid.uuid4().hex[:8]
    for i, ini in enumerate(range(0, len(audio), paso)):
        trozo = audio[ini:ini + paso]
        if len(trozo) < sr // 2:  # menos de medio segundo
            continue
        if float(np.sqrt(np.mean(trozo ** 2))) < 0.003:  # silencio
            continue
        ruta = config.TMP_DIR / f"audio_{lote}_{i:03d}.wav"
        escribir_wav(trozo, ruta, sr)
        salida.append((ini / sr, min(len(audio), ini + paso) / sr, ruta))
    return salida


def mmss(segundos: float) -> str:
    s = int(round(segundos))
    return f"{s // 60:02d}:{s % 60:02d}"
