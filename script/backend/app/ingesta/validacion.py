"""Validación de archivos ANTES de procesarlos (RF002 / CU-002 paso 4).

Comprueba: formato admitido, coincidencia extensión-contenido, tamaño dentro del límite,
que el archivo se pueda abrir (no dañado) y que no esté protegido con contraseña.
También obtiene metadatos básicos (páginas, dimensiones, duración, palabras) que luego se
usan para describir el archivo al usuario (RF010).
"""
from __future__ import annotations

from pathlib import Path

from .. import config
from . import audio as audio_util
from .router import ArchivoRechazado, Deteccion, detectar


def leer_texto(ruta: Path) -> str:
    datos = ruta.read_bytes()
    if datos.startswith(b"\xef\xbb\xbf"):
        datos = datos[3:]
    for cod in ("utf-8", "utf-16", "cp1252", "latin-1"):
        try:
            return datos.decode(cod)
        except UnicodeDecodeError:
            continue
    return datos.decode("utf-8", errors="replace")


def validar(nombre: str, ruta: Path, tamano: int) -> tuple[Deteccion, dict]:
    if tamano > config.MAX_MB_ARCHIVO * 1024 * 1024:
        raise ArchivoRechazado(f"El archivo excede el tamaño permitido ({config.MAX_MB_ARCHIVO} MB).")
    det = detectar(nombre, ruta)
    meta: dict = {}
    try:
        if det.modalidad == "texto":
            texto = leer_texto(ruta)
            if not texto.strip():
                raise ArchivoRechazado("El archivo de texto está vacío.")
            meta.update(caracteres=len(texto), palabras=len(texto.split()), lineas=texto.count("\n") + 1)

        elif det.extension == "pdf":
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError

            try:
                lector = PdfReader(str(ruta))
                if lector.is_encrypted and not lector.decrypt(""):
                    raise ArchivoRechazado("El PDF está protegido con contraseña.")
                paginas = len(lector.pages)
            except PdfReadError as e:
                raise ArchivoRechazado("El PDF está dañado y no se puede abrir.") from e
            if paginas == 0:
                raise ArchivoRechazado("El PDF no tiene páginas.")
            if paginas > config.MAX_PAGINAS_PDF:
                raise ArchivoRechazado(f"El PDF tiene {paginas} páginas; el máximo es {config.MAX_PAGINAS_PDF}.")
            meta["paginas"] = paginas
            info = lector.metadata or {}
            if info.get("/Title"):
                meta["titulo"] = str(info.get("/Title"))[:200]

        elif det.extension == "docx":
            import docx

            try:
                d = docx.Document(str(ruta))
            except Exception as e:  # noqa: BLE001
                raise ArchivoRechazado("El documento de Word está dañado y no se puede abrir.") from e
            texto = "\n".join(p.text for p in d.paragraphs)
            meta.update(palabras=len(texto.split()), parrafos=len(d.paragraphs), tablas=len(d.tables))
            titulo = d.core_properties.title
            if titulo:
                meta["titulo"] = titulo[:200]

        elif det.modalidad == "imagen":
            from PIL import Image, UnidentifiedImageError

            try:
                with Image.open(ruta) as im:
                    im.verify()
                with Image.open(ruta) as im:
                    meta.update(ancho=im.width, alto=im.height, modo_color=im.mode)
            except (UnidentifiedImageError, OSError) as e:
                raise ArchivoRechazado("La imagen está dañada y no se puede abrir.") from e
            if meta["ancho"] * meta["alto"] > 80_000_000:
                raise ArchivoRechazado("La imagen es demasiado grande (más de 80 megapíxeles).")

        elif det.modalidad == "audio":
            try:
                datos = audio_util.decodificar(ruta)
            except audio_util.AudioIlegible as e:
                raise ArchivoRechazado(str(e)) from e
            duracion = len(datos) / audio_util.SR
            if duracion < 0.5:
                raise ArchivoRechazado("El audio está vacío o dura menos de medio segundo.")
            if duracion > config.MAX_MINUTOS_AUDIO * 60:
                raise ArchivoRechazado(
                    f"El audio dura {duracion / 60:.1f} min; el máximo es {config.MAX_MINUTOS_AUDIO} min.")
            meta["duracion_s"] = round(duracion, 1)
    except ArchivoRechazado:
        raise
    except Exception as e:  # noqa: BLE001
        raise ArchivoRechazado(f"No se pudo abrir el archivo: {e}") from e
    return det, meta
