"""Diagnóstico de cada consulta: idioma, charla y causa exacta cuando no hay respuesta.

En vez de un único «La información cargada no es suficiente», el sistema explica POR QUÉ no
puede responder y qué hacer. Catálogo completo de casos en docs/ERRORES.md.
Requisitos: RF006 (avisar cuando la información no es suficiente), CU-005 exc. 4a.
"""
from __future__ import annotations

import re
import unicodedata

from ..db import archivos

# --------------------------------------------------------------------------- idioma
_ES = set("el la los las de del que y en un una es por para con no se su al lo como más pero sus le ya o este "
          "esta qué cuál cuánto cuántos dónde cómo quién hola gracias dime muestra resume archivo documento".split())
_EN = set("the a an of to and in is it you that for on with as are this be at or from what which how who "
          "where when why does do can could please tell me show summarize file document hello hi thanks".split())


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def detectar_idioma(texto: str) -> str:
    """'es' o 'en' (suficiente para elegir el idioma de la respuesta)."""
    palabras = re.findall(r"[a-záéíóúñü]+", texto.lower())
    es = sum(w in _ES or _norm(w) in _ES for w in palabras) + 2 * bool(re.search(r"[¿¡ñáéíóú]", texto))
    en = sum(w in _EN for w in palabras)
    return "en" if en > es else "es"


# --------------------------------------------------------------------------- charla
_CHARLA = [
    ("saludo", r"^(hola|holi|buen[oa]s( dias| tardes| noches)?|que tal|hey|hi|hello|good (morning|afternoon|evening))\b"),
    ("gracias", r"^(muchas )?(gracias|thanks|thank you|te lo agradezco)\b"),
    ("identidad", r"(quien eres|que eres|como te llamas|who are you|what are you)"),
    ("ayuda", r"(que puedes hacer|en que me (puedes )?ayudar|como (te )?uso|como funciona(s)?|ayuda$|^ayuda|"
              r"what can you do|how (do i use|does this work)|^help\b)"),
]


def tipo_charla(texto: str) -> str | None:
    t = _norm(texto).strip(" ¿?¡!.,")
    if len(t) > 80:  # una pregunta larga no es charla aunque empiece con «hola»
        return None
    for tipo, patron in _CHARLA:
        if re.search(patron, t):
            # «hola, ¿cuánto vendimos?» sí es una pregunta: solo es charla si casi no hay más texto
            resto = re.sub(patron, "", t).strip(" ,.;:¿?¡!")
            if tipo in ("saludo", "gracias") and len(resto.split()) > 2:
                return None
            return tipo
    return None


def respuesta_charla(tipo: str, idioma: str, nombre: str, usuario_id: int) -> str:
    docs = archivos.listar(usuario_id)
    listos = [d for d in docs if d["estado"] == "listo"]
    nombre = nombre.split()[0] if nombre else ""
    if idioma == "en":
        estado = (f"You have {len(listos)} processed file(s); ask me anything about them."
                  if listos else "You don't have any files yet: attach one with the 📎 clip to get started.")
        textos = {
            "saludo": f"Hi{', ' + nombre if nombre else ''}! I'm the Multimodal Intelligent Platform. {estado}",
            "gracias": "You're welcome! Let me know if you need anything else about your files.",
            "identidad": ("I'm the Multimodal Intelligent Platform (PMI): a local AI model that reads documents, "
                          f"images and audio, summarizes them and answers questions citing the sources. {estado}"),
            "ayuda": ("This is what I can do:\n- **Attach a file without writing anything** → I tell you what type it "
                      "is and summarize it.\n- **Attach a file with an instruction** (\"translate it\", \"what does the "
                      "table say?\") → I do it on that file.\n- **Ask without attaching** → I search all your files and "
                      "cite where each fact comes from.\n\nSupported: PDF, DOCX, TXT, MD, CSV, JPG, PNG, WEBP, MP3, WAV, "
                      f"M4A, OGG and FLAC. {estado}"),
        }
    else:
        estado = (f"Tienes {len(listos)} archivo(s) procesado(s): pregúntame lo que quieras sobre ellos."
                  if listos else "Todavía no tienes archivos: adjunta uno con el clip 📎 para empezar.")
        textos = {
            "saludo": f"¡Hola{', ' + nombre if nombre else ''}! Soy la Plataforma Multimodal Inteligente. {estado}",
            "gracias": "¡Con gusto! Si necesitas algo más sobre tus archivos, aquí estoy.",
            "identidad": ("Soy la Plataforma Multimodal Inteligente (PMI): un modelo de IA que corre en local, lee "
                          "documentos, imágenes y audio, los resume y responde preguntas citando de dónde sale cada "
                          f"dato. {estado}"),
            "ayuda": ("Esto es lo que puedo hacer:\n- **Adjunta un archivo sin escribir nada** → te digo qué tipo de "
                      "archivo es y te doy un resumen.\n- **Adjunta un archivo con una instrucción** («tradúcelo», «¿qué "
                      "dice la tabla?») → la hago sobre ese archivo.\n- **Pregunta sin adjuntar** → busco en todos tus "
                      "archivos y cito de dónde sale cada dato.\n\nFormatos: PDF, DOCX, TXT, MD, CSV, JPG, PNG, WEBP, "
                      f"MP3, WAV, M4A, OGG y FLAC. {estado}"),
        }
    return textos[tipo]


# --------------------------------------------------------------------------- sin resultados
def _lista(nombres: list[str], n: int = 3) -> str:
    vistos = list(dict.fromkeys(nombres))
    texto = ", ".join(f"«{x}»" for x in vistos[:n])
    return texto + (f" y {len(vistos) - n} más" if len(vistos) > n else "")


def _corta(pregunta: str) -> str:
    return pregunta if len(pregunta) <= 60 else pregunta[:57].rstrip() + "…"


def explicar_sin_resultados(usuario_id: int, pregunta: str, idioma: str) -> tuple[str, str]:
    """Devuelve (código, mensaje) con la causa por la que no hubo fragmentos relevantes."""
    docs = archivos.listar(usuario_id)
    listos = [d for d in docs if d["estado"] == "listo"]
    proceso = [d for d in docs if d["estado"] in ("en_cola", "procesando")]
    con_error = [d for d in docs if d["estado"] == "error"]
    en = idioma == "en"
    if not docs:
        return "SIN_ARCHIVOS", (
            "You don't have any files yet, so there is nothing to answer from. Attach a document, image or audio "
            "with the 📎 clip and ask me about it." if en else
            "Todavía no tienes archivos cargados, así que no tengo de dónde responder. Adjunta un documento, una "
            "imagen o un audio con el clip 📎 y pregúntame sobre él.")
    if not listos and proceso:
        avance = ", ".join(f"«{d['nombre']}» ({d['progreso']} %)" for d in proceso[:3])
        return "ARCHIVOS_EN_PROCESO", (
            f"Your files are still being processed: {avance}. I'll be able to answer as soon as they finish; "
            "you can follow the progress in «Mis archivos»." if en else
            f"Tus archivos todavía se están procesando: {avance}. En cuanto terminen podré responder; puedes ver "
            "el avance en «Mis archivos».")
    if not listos and con_error:
        detalle = "; ".join(f"«{d['nombre']}»: {(d.get('error') or 'error').removeprefix('Error: ')}" for d in con_error[:3])
        return "ARCHIVOS_CON_ERROR", (
            f"None of your files could be processed ({detalle}). Check «Mis archivos», delete them and upload them "
            "again." if en else
            f"Ninguno de tus archivos se pudo procesar ({detalle}). Revisa «Mis archivos», bórralos y vuelve a "
            "cargarlos.")
    nombres = _lista([d["nombre"] for d in listos])
    extra = ""
    if proceso:
        extra = (f" Note: {_lista([d['nombre'] for d in proceso])} is still processing." if en else
                 f" Ojo: {_lista([d['nombre'] for d in proceso])} todavía se está procesando.")
    return "FUERA_DE_TEMA", (
        f"I couldn't find anything related to «{_corta(pregunta)}» in your {len(listos)} file(s) ({nombres}). "
        "I only answer based on the content you upload. Try other words, mention the file, or attach it with 📎."
        + extra if en else
        f"No encontré nada relacionado con «{_corta(pregunta)}» en tus {len(listos)} archivo(s) ({nombres}). "
        "Solo respondo con base en el contenido que cargas. Prueba con otras palabras, menciona el archivo o "
        "adjúntalo con 📎." + extra)


def sin_respuesta_en_fragmentos(fragmentos: list[dict], idioma: str) -> str:
    nombres = _lista([f["documento"] for f in fragmentos])
    if idioma == "en":
        return (f"I reviewed {len(fragmentos)} fragment(s) from {nombres}, but they don't contain the answer to your "
                "question. Try rephrasing it or attach a file that has that information.")
    return (f"Revisé {len(fragmentos)} fragmento(s) de {nombres}, pero no contienen la respuesta a tu pregunta. "
            "Prueba a reformularla o adjunta un archivo que tenga esa información.")
