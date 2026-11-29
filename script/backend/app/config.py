"""Configuración central de la Plataforma Multimodal Inteligente (PMI).

Todo se puede sobreescribir con variables de entorno o con el archivo `script/.env`
(ver `.env.example`). Requisito relacionado: RNF001 (credenciales fuera del código).
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# script/backend/app/config.py -> parents[2] = script/
SCRIPT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(SCRIPT_DIR / ".env")


def _env(nombre: str, defecto: str) -> str:
    return os.getenv(nombre, defecto).strip()


def _env_int(nombre: str, defecto: int) -> int:
    return int(_env(nombre, str(defecto)))


def _env_float(nombre: str, defecto: float) -> float:
    return float(_env(nombre, str(defecto)))


def _env_bool(nombre: str, defecto: bool) -> bool:
    return _env(nombre, "1" if defecto else "0").lower() in {"1", "true", "si", "sí", "yes"}


# ---------------------------------------------------------------- general
NOMBRE_PLATAFORMA = _env("NOMBRE_PLATAFORMA", "PMI · Plataforma Multimodal Inteligente")
PUERTO = _env_int("PUERTO", 8010)

# ---------------------------------------------------------------- carpetas
FRONTEND_DIR = SCRIPT_DIR / "frontend"
DB_DIR = Path(_env("DB_DIR", str(SCRIPT_DIR / "databases")))

# Cinco bases de datos separadas (una por responsabilidad):
USUARIOS_DB = DB_DIR / "usuarios" / "usuarios.db"            # cuentas y sesiones (RF001, RF008)
CONVERSACIONES_DB = DB_DIR / "conversaciones" / "conversaciones.db"  # historial (RF009)
ARCHIVOS_DB = DB_DIR / "archivos" / "archivos.db"            # metadatos y fragmentos (RF002-RF004)
ALMACEN_DIR = DB_DIR / "archivos" / "almacen"                # archivos originales, por usuario
VECTORES_DIR = DB_DIR / "vectores"                           # base vectorial Qdrant (RF003, RF005)
MONITOREO_DB = DB_DIR / "monitoreo" / "monitoreo.db"         # trazas y métricas (RF007)
LOG_FILE = DB_DIR / "monitoreo" / "pmi.log"
TMP_DIR = DB_DIR / "tmp"

# ---------------------------------------------------------------- modelo único (Hugging Face)
# Un solo modelo multimodal lee texto, imágenes (incluidas páginas escaneadas) y audio.
# Gemma 4 E4B cuantizado a 4 bits corre con MLX en Apple Silicon (~6 GB de RAM).
MODELO_ID = _env("MODELO_ID", "mlx-community/gemma-4-E4B-it-qat-4bit")
# "mlx" = modelo real en la Mac.  "mock" = respuestas simuladas (pruebas sin GPU).
MODELO_BACKEND = _env("MODELO_BACKEND", "mlx")
# Adaptador LoRA opcional producido por finetuning/entrenar.sh (vacío = sin ajuste fino).
ADAPTER_PATH = _env("ADAPTER_PATH", "")
MAX_TOKENS_RESPUESTA = _env_int("MAX_TOKENS_RESPUESTA", 900)
MAX_TOKENS_EXTRACCION = _env_int("MAX_TOKENS_EXTRACCION", 700)
TEMPERATURA = _env_float("TEMPERATURA", 0.3)
TIEMPO_MAX_GENERACION_S = _env_int("TIEMPO_MAX_GENERACION_S", 240)

# ---------------------------------------------------------------- recuperación (RAG)
# Codificador de búsqueda semántica. Vacío = solo búsqueda por palabras (BM25).
EMBED_MODEL = _env("EMBED_MODEL", "intfloat/multilingual-e5-base")
EMBED_DEVICE = _env("EMBED_DEVICE", "cpu")
TOP_K = _env_int("TOP_K", 6)
SIMILITUD_MINIMA = _env_float("SIMILITUD_MINIMA", 0.78)
FRAGMENTO_MAX_CARACTERES = _env_int("FRAGMENTO_MAX_CARACTERES", 1200)
FRAGMENTO_TRASLAPE = _env_int("FRAGMENTO_TRASLAPE", 150)
CONTEXTO_MAX_CARACTERES = _env_int("CONTEXTO_MAX_CARACTERES", 14000)
HISTORIAL_MENSAJES = _env_int("HISTORIAL_MENSAJES", 6)

# ---------------------------------------------------------------- límites de archivos (RF002)
MAX_MB_ARCHIVO = _env_int("MAX_MB_ARCHIVO", 50)
MAX_ARCHIVOS_POR_CARGA = _env_int("MAX_ARCHIVOS_POR_CARGA", 10)
MAX_PAGINAS_PDF = _env_int("MAX_PAGINAS_PDF", 300)
MAX_IMAGENES_EMBEBIDAS = _env_int("MAX_IMAGENES_EMBEBIDAS", 8)
MAX_PAGINAS_ESCANEADAS = _env_int("MAX_PAGINAS_ESCANEADAS", 40)
MAX_MINUTOS_AUDIO = _env_int("MAX_MINUTOS_AUDIO", 15)
SEGUNDOS_POR_SEGMENTO_AUDIO = _env_int("SEGUNDOS_POR_SEGMENTO_AUDIO", 28)  # el modelo admite ~30 s por clip
PDF_DPI = _env_int("PDF_DPI", 150)
IMAGEN_LADO_MAX = _env_int("IMAGEN_LADO_MAX", 1280)

# ---------------------------------------------------------------- seguridad (RF001, RNF001)
SESION_HORAS = _env_int("SESION_HORAS", 12)
MAX_INTENTOS_LOGIN = _env_int("MAX_INTENTOS_LOGIN", 5)
MINUTOS_BLOQUEO = _env_int("MINUTOS_BLOQUEO", 15)
LONGITUD_MIN_PASSWORD = _env_int("LONGITUD_MIN_PASSWORD", 8)
COOKIE_SESION = "pmi_sesion"
# Autorregistro: cualquiera con el link puede crear su cuenta (perfil «usuario de consulta»).
# Ponlo en 0 para que solo el administrador registre cuentas.
REGISTRO_ABIERTO = _env_bool("REGISTRO_ABIERTO", True)
MAX_REGISTROS_POR_HORA = _env_int("MAX_REGISTROS_POR_HORA", 10)  # por dirección IP (evita abuso)

# ---------------------------------------------------------------- monitoreo (RF007)
# Corre en local: costo de API = 0. Puede ponerse un costo de referencia por 1 000 tokens.
COSTO_POR_1K_TOKENS = _env_float("COSTO_POR_1K_TOKENS", 0.0)


def asegurar_carpetas() -> None:
    for p in (USUARIOS_DB, CONVERSACIONES_DB, ARCHIVOS_DB, MONITOREO_DB):
        p.parent.mkdir(parents=True, exist_ok=True)
    for d in (ALMACEN_DIR, VECTORES_DIR, TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)
