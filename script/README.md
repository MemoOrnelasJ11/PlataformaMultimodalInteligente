# PMI · Plataforma Multimodal Inteligente — código (Equipo 5)

Plataforma tipo chat donde cada usuario carga **documentos (PDF, DOCX, TXT), imágenes y audio**, y un
**único modelo de Hugging Face corriendo en la Mac** los lee, los resume y responde preguntas citando
de qué archivo, página, imagen o minuto sale cada dato. Sigue el SRS IEEE 830 v1.4 del equipo
(`docs/SRS/SRS_IEEE830_Equipo5.docx`); la relación requisito → código está en
[`docs/TRAZABILIDAD.md`](docs/TRAZABILIDAD.md).

## Arquitectura

```
Usuario (navegador, local o vía túnel de Cloudflare)
   │
Frontend (HTML + CSS + JS sin compilar)  ──►  API FastAPI (/api/v1)  ── sesión, perfiles, guardarraíles
                                                   │
                                    Enrutador de entradas (firma binaria del archivo)
        ┌──────────────┬──────────────────┬────────┴─────────┬────────────────────┐
      Texto        Documento PDF/DOCX         Imagen                Audio
   lectura directa  pypdf / python-docx   ┌─────────────── MODELO ÚNICO ───────────────┐
                    páginas escaneadas ──►│ Gemma 4 E4B (4 bits, MLX, Hugging Face)     │
                    imágenes embebidas ──►│ visión: describe + lee texto visible        │
                                          │ audio: transcribe segmentos de 28 s         │
                                          └─────────────────────────────────────────────┘
        └──────────────┴──────────────────┬──────────────────┴────────────────────┘
                         Fragmentos con origen (archivo · página · imagen · minuto)
                                          │
                  Embeddings multilingües (E5) + Qdrant local   +   BM25
                                          │
                     RAG multimodal (fusión RRF, filtrado por usuario)
                                          │
                MODELO ÚNICO genera la respuesta ─► validación de citas ─► respuesta + fuentes + ruta
                                          │
                         Monitoreo: trazas, tokens, latencia, calidad (monitoreo.db)
```

**¿Por qué un solo modelo?** Gemma 4 E4B entiende texto, imágenes y audio de forma nativa. Así una
foto, una página escaneada y una nota de voz se procesan con el mismo modelo, sin OCR ni Whisper
aparte, y cabe en 16 GB de RAM (~6 GB en 4 bits). El codificador E5 no "lee" archivos: solo convierte
el texto ya extraído en vectores para buscar por significado (se puede desactivar con `EMBED_MODEL=`
y queda solo BM25).

## Estructura

```
script/
├── backend/app/
│   ├── main.py              arranque de la API y del frontend
│   ├── config.py            configuración (.env)
│   ├── api/                 endpoints REST, uno por requisito (sesiones, documentos, consultas, …)
│   ├── db/                  las 5 bases de datos (ver databases/README.md)
│   ├── ingesta/             enrutador, validación, extractores por modalidad, fragmentación, cola
│   ├── modelo/              motor del modelo único (MLX) y prompts
│   ├── rag/                 embeddings, recuperación híbrida y orquestador de respuestas
│   ├── seguridad/           autenticación, permisos y guardarraíles (inyección de instrucciones)
│   ├── observabilidad/      trazas por solicitud
│   └── cli.py               crear-admin, descargar-modelos, probar-modelo, reindexar
├── backend/tests/           pruebas automáticas de los RF (modelo simulado)
├── frontend/                index.html, css/, js/ (chat, archivos, monitoreo, usuarios)
├── databases/               usuarios/ · conversaciones/ · archivos/ · vectores/ · monitoreo/
├── finetuning/              ajuste fino LoRA (opcional)
├── evaluacion/              muestras, casos y script de evaluación
├── docs/TRAZABILIDAD.md     matriz requisito ↔ código ↔ prueba
├── instalar.sh · iniciar.sh · iniciar_publico.sh · crear_admin.sh · probar.sh
└── requirements.txt · .env.example
```

## Cómo levantarla (un solo comando)

```bash
cd ~/Documents/IA/4_semestre/proyecto_final/PlataformaMultimodalInteligente/script
./iniciar_publico.sh
```
- **La primera vez** instala todo sola: `cloudflared` (con Homebrew), el entorno de Python, las
  dependencias y los modelos (~6.5 GB). También te pide crear **tu cuenta de administrador**.
- Después solo arranca: carga el modelo (~20–60 s), abre el túnel de Cloudflare y muestra el link
  `https://….trycloudflare.com` y un QR.
- **Cualquiera con el link** entra, pulsa **«Crear cuenta»** y la usa. Cada persona ve solo sus
  conversaciones y archivos. Para que solo el administrador cree cuentas, pon `REGISTRO_ABIERTO=0` en `.env`.
- `Ctrl + C` lo detiene todo. Para usarla solo en tu Mac: `./iniciar.sh` → http://localhost:8010.
- Opcional, para audios M4A: `brew install ffmpeg`.

En la plataforma:
1. Pulsa 📎, elige **Documento / Imagen / Audio** y selecciona el archivo.
2. Envía **sin escribir nada** → te dice qué tipo de archivo es y te da un resumen
   (*"Cargaste una imagen JPG «parque.jpg» (1.2 MB · 1920 × 1080 px). En la imagen se puede ver…"*).
3. O escribe una instrucción (*"tradúcelo"*, *"¿qué dice la tabla?"*) → la hace sobre ese archivo.
4. Más adelante pregunta sin adjuntar nada → busca en **todos tus archivos** y cita las fuentes.

El administrador además tiene **Monitoreo** (métricas, trazas, estado de servicios, bitácora) y
**Usuarios** (altas, perfiles, desactivar, restablecer contraseña).

## Pruebas y evaluación

```bash
./probar.sh             # pruebas de la API (RF001–RF010 y casos de error) con modelo simulado, ~10 s
./probar.sh modelo      # prueba el modelo real con texto, una imagen y un audio
.venv/bin/python evaluacion/generar_muestras.py          # crea muestras (el audio usa `say` de macOS)
.venv/bin/python evaluacion/evaluar.py --correo TU_CORREO  # con el servidor corriendo
```
La evaluación reporta ruta correcta, recuperación (hit), cobertura, tarea cumplida, respuestas con
citas, casos de seguridad, latencia y errores en `evaluacion/resultados/`.

## Ajuste fino (opcional)

Ver [`finetuning/README.md`](finetuning/README.md): marcas con 👍 las respuestas buenas, generas el
dataset y entrenas un adaptador LoRA (~15–60 min en el M4). Se activa con `ADAPTER_PATH` en `.env`.

## Configuración útil (`.env`)

| Variable | Para qué |
|---|---|
| `MODELO_ID` | Cambiar de modelo (p. ej. `mlx-community/gemma-4-E2B-it-qat-4bit`, más rápido) |
| `MODELO_BACKEND=mock` | Probar la interfaz sin descargar el modelo |
| `EMBED_MODEL=` | Vacío = búsqueda solo por palabras (literalmente un solo modelo de IA) |
| `MAX_MB_ARCHIVO`, `MAX_MINUTOS_AUDIO`, `MAX_PAGINAS_ESCANEADAS` | Límites de carga |
| `REGISTRO_ABIERTO` | `1` = cualquiera con el link crea su cuenta · `0` = solo el administrador |
| `PUERTO` | 8010 por defecto (el bot del sindicato usa 8000; pueden correr a la vez, pero la RAM no alcanza para ambos modelos) |

## Límites conocidos

- **Video no se procesa** (fuera de alcance por hardware); se rechaza con su motivo.
- El audio se transcribe en segmentos de ~28 s; el modelo está entrenado para **voz**: con música
  solo describe el sonido, no identifica canciones.
- Una generación a la vez (cola con prioridad: las preguntas pasan antes que el procesamiento de archivos).
- Los tiempos dependen de la Mac. En un M4 se espera: imagen ~10–20 s, página escaneada ~20–40 s,
  1 min de audio ~30–60 s, respuesta ~5–20 s. Son estimaciones: mídelas con `evaluar.py`.
- El link de `trycloudflare.com` cambia cada vez que se reinicia el túnel.

## Problemas comunes

Catálogo completo de mensajes de error y su causa: [`docs/ERRORES.md`](docs/ERRORES.md).

| Síntoma | Solución |
|---|---|
| «Cargando modelo…» no termina | Revisa `databases/monitoreo/pmi.log`. Primera vez: la descarga es de ~6 GB. |
| El audio se procesa pero sale vacío o raro | Prueba `MODELO_ID=mlx-community/gemma-3n-E4B-it-4bit` y `./probar.sh modelo`. |
| M4A rechazado | `brew install ffmpeg` |
| Poca memoria | Usa `gemma-4-E2B`, cierra otras apps o pon `EMBED_MODEL=` |
| Cambiaste `EMBED_MODEL` | `cd backend && ../.venv/bin/python -m app.cli reindexar` |
