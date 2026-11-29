"""ENRUTADOR DE ENTRADAS (Input Router).

Identifica la modalidad real de cada archivo por su contenido (firma binaria) y no solo
por la extensión, y decide la ruta de procesamiento:

    texto      -> lectura directa                          (TXT, MD, CSV)
    documento  -> analizador de documentos (+ modelo para   (PDF digital/escaneado, DOCX)
                  páginas escaneadas e imágenes embebidas)
    imagen     -> modelo multimodal (visión)               (JPG, PNG, WEBP)
    audio      -> modelo multimodal (audio, por segmentos) (MP3, WAV, M4A, OGG, FLAC)
    video      -> NO admitido (fuera de alcance por hardware)

Requisitos: RF002 (formato admitido y coincidencia extensión/contenido), RF003 y CU-003 paso 2.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

# extensión -> (modalidad, formato visible, mime)
FORMATOS: dict[str, tuple[str, str, str]] = {
    "txt": ("texto", "TXT", "text/plain"),
    "md": ("texto", "MD", "text/markdown"),
    "csv": ("texto", "CSV", "text/csv"),
    "pdf": ("documento", "PDF", "application/pdf"),
    "docx": ("documento", "DOCX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "jpg": ("imagen", "JPG", "image/jpeg"),
    "jpeg": ("imagen", "JPG", "image/jpeg"),
    "png": ("imagen", "PNG", "image/png"),
    "webp": ("imagen", "WEBP", "image/webp"),
    "mp3": ("audio", "MP3", "audio/mpeg"),
    "wav": ("audio", "WAV", "audio/wav"),
    "m4a": ("audio", "M4A", "audio/mp4"),
    "ogg": ("audio", "OGG", "audio/ogg"),
    "flac": ("audio", "FLAC", "audio/flac"),
}
VIDEO = {"mp4", "mov", "avi", "mkv", "webm", "m4v", "wmv", "flv", "3gp"}

# Lo que ve el usuario en el selector de tipo del chat (frontend).
GRUPOS = {
    "documento": ["pdf", "docx", "txt", "md", "csv"],
    "imagen": ["jpg", "jpeg", "png", "webp"],
    "audio": ["mp3", "wav", "m4a", "ogg", "flac"],
}

NOMBRE_MODALIDAD = {"texto": "Texto", "documento": "Documento", "imagen": "Imagen", "audio": "Audio"}


@dataclass
class Deteccion:
    extension: str
    modalidad: str
    formato: str
    mime: str


class ArchivoRechazado(Exception):
    """El motivo se muestra al usuario tal cual (CU-002 excepciones 4b y 4c)."""


def firma(cabecera: bytes) -> str | None:
    """Tipo según los primeros bytes del archivo."""
    if cabecera.startswith(b"%PDF"):
        return "pdf"
    if cabecera.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if cabecera.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WEBP":
        return "webp"
    if cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WAVE":
        return "wav"
    if cabecera[:4] == b"RIFF" and cabecera[8:12] == b"AVI ":
        return "video"
    if cabecera.startswith(b"PK\x03\x04"):
        return "zip"
    if cabecera.startswith(b"\xd0\xcf\x11\xe0"):
        return "ole"  # .doc antiguo o Office cifrado con contraseña
    if cabecera.startswith(b"ID3") or (len(cabecera) > 1 and cabecera[0] == 0xFF and (cabecera[1] & 0xE0) == 0xE0):
        return "mp3"
    if cabecera.startswith(b"OggS"):
        return "ogg"
    if cabecera.startswith(b"fLaC"):
        return "flac"
    if cabecera[4:8] == b"ftyp":
        return "m4a" if cabecera[8:12] in (b"M4A ", b"M4B ") else "mp4"
    if cabecera.startswith(b"\x1a\x45\xdf\xa3"):
        return "video"  # mkv / webm
    return None


def _es_texto(cabecera: bytes) -> bool:
    if b"\x00" in cabecera:
        return False
    for cod in ("utf-8", "utf-16", "cp1252"):
        try:
            cabecera.decode(cod)
            return True
        except UnicodeDecodeError:
            continue
    return False


def detectar(nombre: str, ruta: Path) -> Deteccion:
    """Valida extensión y contenido. Lanza ArchivoRechazado con el motivo."""
    ext = Path(nombre).suffix.lower().lstrip(".")
    if ext in VIDEO:
        raise ArchivoRechazado("Formato no admitido: la plataforma no procesa video.")
    if ext == "doc":
        raise ArchivoRechazado("Formato no admitido: guarda el documento como .docx.")
    if ext not in FORMATOS:
        admitidos = ", ".join(sorted({f[1] for f in FORMATOS.values()}))
        raise ArchivoRechazado(f"Formato no admitido. Formatos válidos: {admitidos}.")
    with open(ruta, "rb") as f:
        cabecera = f.read(64)
    if not cabecera:
        raise ArchivoRechazado("El archivo está vacío.")
    real = firma(cabecera)
    modalidad, formato, mime = FORMATOS[ext]

    coincide = {
        "pdf": real == "pdf",
        "png": real == "png",
        "jpg": real == "jpg",
        "jpeg": real == "jpg",
        "webp": real == "webp",
        "wav": real == "wav",
        "mp3": real == "mp3",
        "ogg": real == "ogg",
        "flac": real == "flac",
        "m4a": real in ("m4a", "mp4"),
        "docx": real == "zip",
        "txt": real is None and _es_texto(cabecera),
        "md": real is None and _es_texto(cabecera),
        "csv": real is None and _es_texto(cabecera),
    }[ext]
    if ext == "docx" and real == "ole":
        raise ArchivoRechazado("El documento está protegido con contraseña o es un .doc antiguo.")
    if not coincide:
        raise ArchivoRechazado(f"La extensión .{ext} no coincide con el contenido real del archivo.")
    if ext == "docx":
        try:
            with zipfile.ZipFile(ruta) as z:
                if "word/document.xml" not in z.namelist():
                    raise ArchivoRechazado("El archivo .docx no contiene un documento de Word válido.")
        except zipfile.BadZipFile as e:
            raise ArchivoRechazado("El archivo .docx está dañado.") from e
    return Deteccion(ext, modalidad, formato, mime)
