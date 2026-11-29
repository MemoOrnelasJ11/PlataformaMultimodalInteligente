#!/bin/bash
# Crea una cuenta de administrador (la primera se crea al instalar; CU-001 precondición).
set -e
cd "$(dirname "$0")/backend"
exec ../.venv/bin/python -m app.cli crear-admin
