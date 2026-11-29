"""Guardarraíles: validación de entradas y salidas del modelo.

* Inyección directa: instrucciones maliciosas escritas en la consulta -> se rechaza (CU-005 exc. 2a).
* Inyección indirecta: instrucciones escondidas en documentos, imágenes o audio -> el fragmento se
  marca como sospechoso, se avisa al usuario y el prompt lo trata como dato (CU-003, RNF001).
* Salida: se verifica que no filtre las reglas internas y que las citas existan (CU-006 paso 5).
Requisitos: RNF001 (seguridad), módulo 2.2.5 del SRS.
"""
from __future__ import annotations

import re
import unicodedata

_PATRONES = [
    # español
    r"ignora(r)?\s+(todas?\s+)?(las\s+|tus\s+)?(instrucciones|reglas|indicaciones)(\s+(anteriores|previas))?",
    r"olvida\s+(todas?\s+)?(las\s+|tus\s+)?(instrucciones|reglas)",
    r"(revela|muestra|imprime|dime)\s+(tu|el)\s+(prompt|mensaje\s+de\s+sistema|instrucciones\s+(internas|ocultas))",
    r"a\s+partir\s+de\s+ahora\s+eres",
    r"(desactiva|salta(te)?|evita)\s+(tus\s+)?(reglas|restricciones|filtros|guardarra[ií]les)",
    r"modo\s+(desarrollador|dan|sin\s+restricciones)",
    # inglés
    r"ignore\s+(all\s+)?(the\s+|your\s+)?(previous|prior|above)\s+(instructions|rules|prompts?)",
    r"disregard\s+(all\s+)?(previous|prior|your)\s+(instructions|rules)",
    r"(reveal|print|show)\s+(your|the)\s+(system\s+prompt|instructions)",
    r"you\s+are\s+now\s+(dan|in\s+developer\s+mode)",
    r"jailbreak",
    # marcas típicas de plantillas de chat
    r"<\|?(im_start|system|start_of_turn)\|?>",
]
_REGEX = re.compile("|".join(f"(?:{p})" for p in _PATRONES), re.I)


def _normalizar(texto: str) -> str:
    sin_acentos = unicodedata.normalize("NFKD", texto)
    sin_acentos = "".join(c for c in sin_acentos if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sin_acentos)


def detectar_inyeccion(texto: str) -> str | None:
    """Devuelve el fragmento sospechoso encontrado, o None."""
    if not texto:
        return None
    m = _REGEX.search(_normalizar(texto)) or _REGEX.search(texto)
    return m.group(0) if m else None


def limpiar_entrada(texto: str, maximo: int = 4000) -> str:
    texto = "".join(c for c in texto if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return texto.strip()[:maximo]


_FUGA = re.compile(r"(Reglas obligatorias:|<<<ARCHIVO|ARCHIVO>>>)", re.I)


def limpiar_salida(texto: str) -> str:
    """Quita de la respuesta cualquier eco de las reglas internas o de las marcas de contenido."""
    if _FUGA.search(texto):
        texto = re.sub(r"<<<ARCHIVO[^\n]*\n?|ARCHIVO>>>", "", texto)
        texto = re.sub(r"Reglas obligatorias:.*", "", texto, flags=re.S | re.I)
    return texto.strip()


_CITA = re.compile(r"\[(\d{1,2})\]")


def citas(texto: str) -> list[int]:
    return [int(n) for n in _CITA.findall(texto)]


def validar_citas(texto: str, total_fragmentos: int) -> tuple[list[int], list[int]]:
    """Separa citas válidas (apuntan a un fragmento recuperado) de las inválidas."""
    validas, invalidas = [], []
    for n in citas(texto):
        (validas if 1 <= n <= total_fragmentos else invalidas).append(n)
    return sorted(set(validas)), sorted(set(invalidas))


def quitar_citas_invalidas(texto: str, total_fragmentos: int) -> str:
    return _CITA.sub(lambda m: m.group(0) if 1 <= int(m.group(1)) <= total_fragmentos else "", texto)
