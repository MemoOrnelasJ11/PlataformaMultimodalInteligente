#!/bin/bash
# Pruebas automáticas de los requisitos funcionales con el modelo simulado (no usa la GPU).
# Uso:  ./probar.sh           -> pruebas de la API (RF001-RF010)
#       ./probar.sh modelo    -> prueba el modelo real con texto, una imagen y un audio de ejemplo
set -e
cd "$(dirname "$0")/backend"
if [ "$1" = "modelo" ]; then
  IMG="../evaluacion/muestras/grafica_ventas.png"; AUD="../evaluacion/muestras/nota_voz.wav"
  [ -f "$IMG" ] || (cd .. && .venv/bin/python evaluacion/generar_muestras.py)
  exec ../.venv/bin/python -m app.cli probar-modelo --imagen "$IMG" --audio "$AUD"
fi
MODELO_BACKEND=mock ../.venv/bin/python -m pytest -q tests/test_plataforma.py
MODELO_BACKEND=mock ../.venv/bin/python -m pytest -q tests/test_vectorial.py
