#!/bin/bash
# Ajuste fino LoRA del modelo único sobre la GPU del M4 (mlx-vlm).
# Requiere haber corrido antes:  .venv/bin/python finetuning/preparar_dataset.py
# Uso:  ./finetuning/entrenar.sh [iteraciones]      (por defecto 150)
#
# Consejos para 16 GB de RAM: detén la plataforma mientras entrenas (el modelo ocupa ~6 GB),
# deja batch 1 y el checkpoint de gradientes activado. Se detiene solo si pasa de 12 GB o 60 min.
set -e
cd "$(dirname "$0")"
PY=../.venv/bin/python
[ -f data/train.jsonl ] || { echo "Falta data/train.jsonl: ejecuta primero finetuning/preparar_dataset.py"; exit 1; }
MODELO=$(grep -E '^MODELO_ID=' ../.env 2>/dev/null | cut -d= -f2)
MODELO=${MODELO:-mlx-community/gemma-4-E4B-it-qat-4bit}
ITERS=${1:-150}

if ! $PY -c "import mlx_vlm.trainer" 2>/dev/null || ! $PY -c "import datasets" 2>/dev/null; then
  echo "Instalando dependencias de entrenamiento…"
  $PY -m pip install -r requirements-finetuning.txt
fi

if curl -s localhost:8010/api/v1/salud >/dev/null 2>&1; then
  echo "Aviso: la plataforma está corriendo. Para tener memoria suficiente, detenla (Ctrl+C) antes de entrenar."
fi

echo "Entrenando LoRA sobre $MODELO ($ITERS iteraciones)…"
$PY -m mlx_vlm.train \
  --model "$MODELO" \
  --data data \
  --train-on-completions \
  --batch-size 1 \
  --gradient-accumulation-steps 4 \
  --iters "$ITERS" \
  --learning-rate 1e-5 \
  --lora-rank 8 \
  --lora-alpha 16 \
  --max-seq-length 2048 \
  --grad-checkpoint \
  --output-path adapters \
  --max-memory-gb 12 \
  --max-minutes 60

echo
echo "Adaptador listo en finetuning/adapters/. Para usarlo, pon en script/.env:"
echo "  ADAPTER_PATH=$(cd adapters && pwd)"
echo "y reinicia la plataforma. Compara antes/después con evaluacion/evaluar.py."
