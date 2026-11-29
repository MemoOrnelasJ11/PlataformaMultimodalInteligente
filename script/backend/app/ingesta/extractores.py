"""Rutas de procesamiento por modalidad (CU-003 pasos 2-3 y alternativa 3a).

Cada extractor convierte un archivo en una lista de «segmentos» de texto con su origen:
    {texto, tipo_origen, pagina, imagen, inicio_s, fin_s, etiqueta}

    texto      -> lectura directa
    PDF        -> texto por página (pypdf); páginas escaneadas -> modelo (OCR visual);
                  imágenes embebidas -> modelo (descripción)
    DOCX       -> párrafos y tablas en orden (python-docx); imágenes embebidas -> modelo
    imagen     -> modelo: descripción + texto visible + datos
    audio      -> segmentos de 28 s -> modelo: transcripción con marcas de tiempo
Requisito: RF003.
"""
from __future__ import annotations

import io
import logging
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..modelo import prompts
from ..modelo.motor import PRIORIDAD_INGESTA, MotorBase
from ..observabilidad.trazas import Traza
from . import audio as audio_util
from .validacion import leer_texto

log = logging.getLogger("pmi.extractores")


class Cancelado(Exception):
    pass


@dataclass
class Resultado:
    segmentos: list[dict] = field(default_factory=list)
    pasos: list[str] = field(default_factory=list)          # ruta de procesamiento legible
    modalidades: list[str] = field(default_factory=list)    # p. ej. ["Documento", "Imagen"]
    meta: dict = field(default_factory=dict)
    resumen: str | None = None


@dataclass
class Contexto:
    nombre: str
    ruta: Path
    motor: MotorBase
    traza: Traza
    progreso: Callable[[int, str], None]
    cancelado: Callable[[], bool]

    def revisar(self) -> None:
        if self.cancelado():
            raise Cancelado()

    def modelo(self, prompt: str, *, imagenes=None, audios=None, tarea: str,
               max_tokens: int = config.MAX_TOKENS_EXTRACCION) -> str:
        self.revisar()
        g = self.motor.generar([{"role": "user", "content": prompt}], imagenes=imagenes, audios=audios,
                               max_tokens=max_tokens, temperatura=0.1, prioridad=PRIORIDAD_INGESTA, tarea=tarea)
        texto = g.texto()
        self.traza.llamada_modelo(g.tokens_entrada, g.tokens_salida)
        return texto


def _tmp(sufijo: str) -> Path:
    return config.TMP_DIR / f"{uuid.uuid4().hex[:12]}{sufijo}"


def _imagen_para_modelo(origen, lado_max: int = config.IMAGEN_LADO_MAX) -> Path:
    """Copia temporal orientada, en RGB y reducida (el original nunca se modifica)."""
    from PIL import Image, ImageOps

    with Image.open(origen) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            fondo = Image.new("RGB", im.size, "white")
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                fondo.paste(im, mask=im.split()[-1])
            else:
                fondo.paste(im.convert("RGB"))
            im = fondo
        im.thumbnail((lado_max, lado_max))
        destino = _tmp(".jpg")
        im.convert("RGB").save(destino, "JPEG", quality=90)
    return destino


def _borrar(*rutas: Path) -> None:
    for r in rutas:
        try:
            r.unlink(missing_ok=True)
        except OSError:
            pass


# ------------------------------------------------------------------------------- texto
def extraer_texto(ctx: Contexto) -> Resultado:
    r = Resultado(modalidades=["Texto"])
    r.pasos.append("Lectura directa del texto")
    contenido = leer_texto(ctx.ruta)
    r.segmentos.append({"texto": contenido, "tipo_origen": "texto", "etiqueta": ctx.nombre})
    return r


# ------------------------------------------------------------------------------- imagen
def extraer_imagen(ctx: Contexto) -> Resultado:
    r = Resultado(modalidades=["Imagen"])
    ctx.progreso(20, "Analizando la imagen con el modelo")
    tmp = _imagen_para_modelo(ctx.ruta)
    try:
        texto = ctx.modelo(prompts.DESCRIBIR_IMAGEN, imagenes=[str(tmp)], tarea="describir_imagen")
    finally:
        _borrar(tmp)
    r.pasos.append("Modelo multimodal (visión): descripción y texto visible")
    r.segmentos.append({"texto": texto, "tipo_origen": "imagen", "etiqueta": f"{ctx.nombre} · imagen"})
    primera = next((ln for ln in texto.splitlines() if ln.strip()), "")
    r.resumen = primera.removeprefix("Descripción:").strip()[:500]
    return r


# ------------------------------------------------------------------------------- PDF
def extraer_pdf(ctx: Contexto) -> Resultado:
    from pypdf import PdfReader

    r = Resultado(modalidades=["Documento"])
    lector = PdfReader(str(ctx.ruta))
    if lector.is_encrypted:
        lector.decrypt("")
    total = len(lector.pages)
    escaneadas: list[int] = []
    imagenes: list[tuple[int, bytes]] = []
    for i, pagina in enumerate(lector.pages):
        ctx.revisar()
        try:
            texto = pagina.extract_text() or ""
        except Exception:  # noqa: BLE001
            texto = ""
        if len(texto.strip()) >= 40:
            r.segmentos.append({"texto": texto, "tipo_origen": "texto", "pagina": i + 1,
                                "etiqueta": f"{ctx.nombre} · p. {i + 1}"})
            if len(imagenes) < config.MAX_IMAGENES_EMBEBIDAS:
                try:
                    for img in pagina.images:
                        if len(imagenes) >= config.MAX_IMAGENES_EMBEBIDAS:
                            break
                        w, h = img.image.size if img.image else (0, 0)
                        if w >= 160 and h >= 160:
                            imagenes.append((i + 1, img.data))
                except Exception:  # noqa: BLE001 — algunos PDF tienen imágenes ilegibles; se omiten
                    pass
        else:
            escaneadas.append(i)
        ctx.progreso(5 + int(25 * (i + 1) / total), f"Leyendo página {i + 1} de {total}")
    r.pasos.append(f"Analizador de documentos (pypdf): {total - len(escaneadas)} páginas con texto digital")
    r.meta["paginas_escaneadas"] = len(escaneadas)
    r.meta["escaneado"] = len(escaneadas) == total

    # Páginas escaneadas -> el mismo modelo las «lee» como imagen (CU-003 alternativa 3a)
    if escaneadas:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(ctx.ruta))
        a_procesar = escaneadas[: config.MAX_PAGINAS_ESCANEADAS]
        for k, i in enumerate(a_procesar):
            ctx.progreso(30 + int(45 * k / len(a_procesar)), f"Leyendo página escaneada {i + 1} con el modelo")
            tmp = _tmp(".png")
            try:
                pdf[i].render(scale=config.PDF_DPI / 72).to_pil().save(tmp)
                texto = ctx.modelo(prompts.OCR_PAGINA, imagenes=[str(tmp)], tarea="ocr_pagina",
                                   max_tokens=config.MAX_TOKENS_EXTRACCION + 500)
            finally:
                _borrar(tmp)
            if texto.strip():
                r.segmentos.append({"texto": texto, "tipo_origen": "ocr", "pagina": i + 1,
                                    "etiqueta": f"{ctx.nombre} · p. {i + 1} (escaneada)"})
        pdf.close()
        r.pasos.append(f"Modelo multimodal (visión): {len(a_procesar)} páginas escaneadas leídas como imagen")
        if len(escaneadas) > len(a_procesar):
            r.meta["paginas_omitidas"] = len(escaneadas) - len(a_procesar)
        r.modalidades.append("Imagen")

    _describir_embebidas(ctx, r, imagenes, base=75)
    r.segmentos.sort(key=lambda s: (s.get("pagina") or 0, s.get("imagen") or 0))
    return r


def _describir_embebidas(ctx: Contexto, r: Resultado, imagenes: list[tuple[int | None, bytes]], base: int) -> None:
    if not imagenes:
        return
    for k, (pagina, datos) in enumerate(imagenes, start=1):
        ctx.progreso(base + int(20 * k / len(imagenes)), f"Describiendo imagen {k} de {len(imagenes)}")
        try:
            tmp = _imagen_para_modelo(io.BytesIO(datos), lado_max=1024)
        except Exception:  # noqa: BLE001 — formatos raros (EMF, JBIG2...) se omiten
            continue
        try:
            texto = ctx.modelo(prompts.DESCRIBIR_IMAGEN_EMBEBIDA, imagenes=[str(tmp)], tarea="describir_imagen",
                               max_tokens=300)
        finally:
            _borrar(tmp)
        donde = f" · p. {pagina}" if pagina else ""
        r.segmentos.append({"texto": f"[Imagen {k}] {texto}", "tipo_origen": "imagen", "pagina": pagina,
                            "imagen": k, "etiqueta": f"{ctx.nombre}{donde} · imagen {k}"})
    r.pasos.append(f"Modelo multimodal (visión): {len(imagenes)} imágenes embebidas descritas")
    r.meta["imagenes_embebidas"] = len(imagenes)
    if "Imagen" not in r.modalidades:
        r.modalidades.append("Imagen")


# ------------------------------------------------------------------------------- DOCX
def extraer_docx(ctx: Contexto) -> Resultado:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    r = Resultado(modalidades=["Documento"])
    d = docx.Document(str(ctx.ruta))
    partes: list[str] = []
    tablas = 0
    for el in d.element.body.iterchildren():
        etiqueta = el.tag.rsplit("}", 1)[-1]
        if etiqueta == "p":
            p = Paragraph(el, d)
            t = p.text.strip()
            if not t:
                continue
            estilo = (p.style.name or "").lower() if p.style is not None else ""
            partes.append(f"## {t}" if estilo.startswith(("heading", "título", "titulo", "title")) else t)
        elif etiqueta == "tbl":
            tablas += 1
            filas = []
            for fila in Table(el, d).rows:
                vistos, celdas = set(), []
                for c in fila.cells:
                    if id(c._tc) in vistos:
                        continue
                    vistos.add(id(c._tc))
                    celdas.append(c.text.strip().replace("\n", " "))
                filas.append(" | ".join(celdas))
            partes.append(f"[Tabla {tablas}]\n" + "\n".join(filas))
    ctx.progreso(30, "Texto y tablas extraídos")
    if partes:
        r.segmentos.append({"texto": "\n\n".join(partes), "tipo_origen": "texto", "etiqueta": ctx.nombre})
    r.pasos.append(f"Analizador de documentos (python-docx): párrafos y {tablas} tablas")

    imagenes: list[tuple[int | None, bytes]] = []
    with zipfile.ZipFile(ctx.ruta) as z:
        for n in sorted(z.namelist()):
            if n.startswith("word/media/") and n.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")):
                datos = z.read(n)
                try:
                    from PIL import Image

                    with Image.open(io.BytesIO(datos)) as im:
                        if im.width < 120 or im.height < 120:
                            continue
                except Exception:  # noqa: BLE001
                    continue
                imagenes.append((None, datos))
                if len(imagenes) >= config.MAX_IMAGENES_EMBEBIDAS:
                    break
    _describir_embebidas(ctx, r, imagenes, base=40)
    return r


# ------------------------------------------------------------------------------- audio
def extraer_audio(ctx: Contexto) -> Resultado:
    r = Resultado(modalidades=["Audio"])
    ctx.progreso(5, "Decodificando audio")
    datos = audio_util.decodificar(ctx.ruta)
    segmentos = audio_util.segmentar(datos)
    r.meta["segmentos_audio"] = len(segmentos)
    try:
        for k, (ini, fin, wav) in enumerate(segmentos, start=1):
            ctx.progreso(10 + int(85 * (k - 1) / max(1, len(segmentos))),
                         f"Transcribiendo {audio_util.mmss(ini)}–{audio_util.mmss(fin)}")
            texto = ctx.modelo(prompts.TRANSCRIBIR_AUDIO, audios=[str(wav)], tarea="transcribir_audio",
                               max_tokens=400)
            if texto.strip():
                r.segmentos.append({
                    "texto": texto, "tipo_origen": "audio", "inicio_s": ini, "fin_s": fin,
                    "etiqueta": f"{ctx.nombre} · {audio_util.mmss(ini)}–{audio_util.mmss(fin)}"})
    finally:
        _borrar(*(w for _, _, w in segmentos))
    r.pasos.append(f"Modelo multimodal (audio): {len(segmentos)} segmentos de "
                   f"{config.SEGUNDOS_POR_SEGMENTO_AUDIO} s transcritos")
    if not segmentos:
        r.meta["silencio"] = True
    return r


def extraer(modalidad: str, extension: str, ctx: Contexto) -> Resultado:
    if modalidad == "texto":
        return extraer_texto(ctx)
    if modalidad == "imagen":
        return extraer_imagen(ctx)
    if modalidad == "audio":
        return extraer_audio(ctx)
    if extension == "pdf":
        return extraer_pdf(ctx)
    if extension == "docx":
        return extraer_docx(ctx)
    raise ValueError(f"Sin ruta para {modalidad}/{extension}")
