#!/bin/bash
# Instala la plataforma: entorno virtual, dependencias, configuración y cuenta de administrador.
# Uso:  ./instalar.sh
set -e
cd "$(dirname "$0")"

if [ "$(uname -s)" != "Darwin" ] || [ "$(uname -m)" != "arm64" ]; then
  echo "Aviso: el modelo corre con MLX y requiere una Mac con Apple Silicon (M1/M2/M3/M4)."
  echo "En otra máquina solo funciona el modo de prueba (MODELO_BACKEND=mock)."
fi

# 1) Python >= 3.10 (prefiere el de Anaconda si existe, como en el bot del sindicato)
PY="${PYTHON:-}"
for c in /opt/anaconda3/bin/python3 python3.13 python3.12 python3.11 python3; do
  [ -n "$PY" ] && break
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then PY="$c"; fi
done
[ -z "$PY" ] && { echo "Necesitas Python 3.10 o superior."; exit 1; }
echo "Usando $("$PY" --version) ($PY)"

# 2) Entorno virtual y dependencias
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
echo "Instalando dependencias (puede tardar unos minutos)…"
.venv/bin/python -m pip install -r requirements.txt
# PyTorch no se usa y su presencia rompe la carga del modelo (transformers -> AutoProcessor).
.venv/bin/python -m pip uninstall -y torch torchvision torchaudio sentence-transformers >/dev/null 2>&1 || true

# 3) Configuración
[ -f .env ] || { cp .env.example .env; echo "Se creó .env a partir de .env.example"; }

# 4) Herramientas opcionales del sistema
command -v cloudflared >/dev/null || echo "Para publicar con Cloudflare instala:  brew install cloudflared"
command -v ffmpeg >/dev/null || echo "Para audios M4A/AAC instala (opcional):  brew install ffmpeg"

# 5) Cuenta de administrador (la primera se crea durante la instalación, CU-001)
N=$(cd backend && ../.venv/bin/python -c "from app.db import inicializar_todo, usuarios; inicializar_todo(); print(usuarios.total())")
if [ "$N" = "0" ]; then
  echo "Crea la cuenta de ADMINISTRADOR (la tuya: ve el monitoreo y gestiona usuarios)."
  echo "Los demás crearán su propia cuenta desde el link con «Crear cuenta»."
  ./crear_admin.sh
fi

# 6) Descarga de modelos de Hugging Face (≈6.5 GB la primera vez; luego quedan en caché)
(cd backend && ../.venv/bin/python -m app.cli descargar-modelos)
touch .venv/.instalado
echo
echo "Instalación lista."
