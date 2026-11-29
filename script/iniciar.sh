#!/bin/bash
# Arranca la plataforma en esta Mac: API + interfaz en http://localhost:PUERTO (8010 por defecto).
set -e
cd "$(dirname "$0")"
# Primera vez (o si cambiaron las dependencias): instala todo automáticamente.
if [ ! -x .venv/bin/python ] || [ ! -f .venv/.instalado ] || [ requirements.txt -nt .venv/.instalado ]; then
  echo "Primera ejecución: instalando la plataforma…"
  ./instalar.sh || exit 1
fi
PUERTO=$(grep -E '^PUERTO=' .env 2>/dev/null | cut -d= -f2)
PUERTO=${PUERTO:-8010}
echo "Abre http://localhost:$PUERTO  (Ctrl+C para detener). El modelo tarda ~20-60 s en cargar."
cd backend && exec ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PUERTO"
