# Ajuste fino (LoRA) del modelo único

**Qué se ajusta:** el estilo de respuesta del modelo de Hugging Face (resúmenes claros en español,
encabezados como «En la imagen se puede ver…», citas `[n]`). No se entrena desde cero ni se cambian
sus conocimientos: se entrena un **adaptador LoRA** de pocos MB encima del modelo base.

**De dónde salen los datos (humano en el ciclo):**
1. Usa la plataforma y marca con 👍 las respuestas que estén bien (y con 👎 las que no).
2. Opcional: escribe ejemplos ideales en `data/manual.jsonl` (formato en `data/manual.ejemplo.jsonl`).
3. Genera el dataset:
   ```bash
   cd script
   .venv/bin/python finetuning/preparar_dataset.py
   ```
   Toma cada respuesta con 👍 **junto con el prompt exacto que la produjo** (se guarda en
   `conversaciones.db`) y escribe `data/train.jsonl` y `data/valid.jsonl`.

**Entrenar (en la Mac, con la plataforma detenida para liberar memoria):**
```bash
./finetuning/entrenar.sh 150     # iteraciones; ~15-60 min en el M4
```
Usa `mlx_vlm.train` con LoRA rango 8, batch 1, acumulación 4, checkpoint de gradientes y tope de
12 GB de memoria / 60 minutos. El adaptador queda en `finetuning/adapters/`.

**Activar:** en `script/.env` pon `ADAPTER_PATH=/ruta/completa/a/finetuning/adapters` y reinicia.
El panel de Monitoreo muestra el adaptador activo. Para comparar, corre `evaluacion/evaluar.py`
antes y después.

**Recomendaciones:** junta 30 ejemplos o más; si el modelo empeora, quita `ADAPTER_PATH` y vuelve al
base. Las respuestas que incluían imágenes directas no se exportan (el dataset es solo de texto).

> Nota: este módulo se escribió contra la API de `mlx-vlm` 0.8.1 pero no se pudo ejecutar fuera de
> una Mac. Si alguna opción de `entrenar.sh` cambia de nombre en otra versión, consulta
> `.venv/bin/python -m mlx_vlm.train --describe`.
