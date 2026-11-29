# Matriz de trazabilidad: requisito → código → prueba

Referencia: SRS IEEE 830 v1.4, Equipo 5 (`docs/SRS/SRS_IEEE830_Equipo5.docx`).
Rutas relativas a `script/`. Cada módulo indica en su encabezado los RF/CU que implementa, y los
pasos de los casos de uso están marcados en comentarios (por ejemplo `# CU-004 exc. 7a`).

## Requisitos funcionales

| RF | Caso de uso | Endpoint(s) | Implementación | Interfaz | Prueba |
|---|---|---|---|---|---|
| **RF001** Registro, inicio de sesión y perfiles | CU-001 | `POST/GET/DELETE /api/v1/sesiones`, `POST /api/v1/sesiones/registro`, `GET /api/v1/sesiones/config`, `POST /api/v1/sesiones/password` | `backend/app/api/sesiones.py` → `registrarse()` (alt. 2a autorregistro, límite por IP); `db/usuarios.py` → `autenticar()` (4a credenciales, 4b bloqueo por intentos, 4c cuenta inactiva), `crear_sesion()`; `seguridad/auth.py` → `usuario_actual()`, `usuario_con_password_vigente()` (alt. 5a), `solo_administrador()` | `js/app.js` (login, «Crear cuenta», cambio de contraseña, menú según perfil = alt. 6a) | `test_rf001_*` |
| **RF002** Cargar y validar archivos | CU-002 | `POST /api/v1/documentos`, `GET /api/v1/documentos/formatos` | `ingesta/router.py` → `detectar()` (formato admitido, extensión vs. contenido); `ingesta/validacion.py` → `validar()` (tamaño, integridad, contraseña, duración); `ingesta/pipeline.py` → `Ingestor.registrar()` (estado «En cola») | `js/chat.js` (📎 con selector de tipo), `js/archivos.js` (ventana de carga, motivo de rechazo) | `test_rf002_validacion_de_archivos` |
| **RF003** Procesar por modalidad | CU-003 | (en segundo plano) | `ingesta/pipeline.py` → `Ingestor._procesar()` (reintento 2b, sin contenido 3b, falla vectorial 5a); `ingesta/extractores.py` → `extraer_texto/pdf/docx/imagen/audio()` (alt. 3a: PDF escaneado → modelo); `ingesta/fragmentos.py` → `fragmentar()`; `rag/embeddings.py`; `db/vectores.py` → `insertar()`; `modelo/motor.py` | estado y progreso en chips y tabla | `test_rf003_procesamiento_por_modalidad`, `test_vectorial.py` |
| **RF004** Gestionar archivos | CU-004 | `GET /api/v1/documentos[?todos=true]`, `GET …/{id}`, `GET …/{id}/archivo`, `GET …/{id}/fragmentos`, `DELETE …/{id}` | `api/documentos.py` → `eliminar()` (4c sin permiso); `ingesta/pipeline.py` → `Ingestor.eliminar()` (4b detiene procesamiento, 7a revierte) | `js/archivos.js` (filtros, orden, refresco 3, detalle 3b, confirmación 5-6) | `test_rf004_gestion_y_permisos` |
| **RF005** Consultar (búsqueda semántica) | CU-005 | `POST /api/v1/consultas` (NDJSON) | `api/consultas.py`; `rag/orquestador.py` → `turno()` (2a inyección, 1a adjuntos, 1b idioma, 1c charla, 4a causa específica, 4b seguimiento); `rag/diagnostico.py` (casos de `docs/ERRORES.md`); `rag/recuperador.py` → `buscar()` (embeddings + BM25, RRF, filtro por usuario); `seguridad/guardrails.py` → `detectar_inyeccion()` | `js/chat.js` → `enviar()` (1b botón deshabilitado, 5a reintentar) | `test_rf005_*` |
| **RF006** Respuesta con fuentes | CU-006 | (incluido en `/consultas`) | `rag/orquestador.py` → `_responder()`: paso 1 selección del modo de llamada (imagen directa o texto), 2-3 contexto numerado, 5 `guardrails.validar_citas()` + reintento único (5a), 6 ruta + traza; `modelo/prompts.py` | `js/chat.js` → etiquetas de ruta, chips de fuentes, «Ver detalle» con relevancia y miniatura (alt. 6a) | `test_rf005_rf006_consulta_con_fuentes` |
| **RF007** Monitoreo | CU-007 | `GET /api/v1/monitoreo`, `…/solicitudes/{id}`, `…/eventos`, `GET /api/v1/salud` | `api/monitoreo.py` → `estado_servicios()` (Operativo/Degradado/Sin servicio, exc. 3a-3b), `tablero()`; `observabilidad/trazas.py` → `Traza`; `db/monitoreo.py` → `resumen()` | `js/admin.js` (KPI, servicios, solicitudes con filtro de periodo 4a, traza 4b, bitácora) | `test_rf007_monitoreo` |
| **RF008** Gestionar usuarios | CU-008 | `GET/POST /api/v1/usuarios`, `PATCH …/{id}`, `POST …/{id}/restablecer` | `api/usuarios.py` (5a correo repetido, 5b campos faltantes, 3c no desactivarse a sí mismo, paso 6 contraseña temporal); `db/usuarios.py` → `actualizar()` (3b cierra sesiones) | `js/admin.js` (tabla, nuevo usuario, perfil, desactivar) | `test_rf008_*` |
| **RF009** Gestionar conversaciones | CU-009 | `GET/PATCH/DELETE /api/v1/conversaciones[/{id}]` | `api/conversaciones.py`; `db/conversaciones.py` | `js/chat.js` (barra lateral: abrir, renombrar, eliminar; «Fuente ya no disponible») | `test_rf009_conversaciones` |
| **RF010** Analizar archivo adjunto | CU-010 | (en `/consultas`, modos `analisis` e `instruccion`) | `rag/orquestador.py` → `encabezado_archivo()` (tipo, formato, tamaño, dimensiones/páginas/duración) y `_analisis()` (resumen); modo `instruccion` en `_responder()` | `js/chat.js` (enviar con adjunto y sin texto) | `test_rf010_analisis_sin_instruccion` |

## Componentes del SRS (Tabla 2.1) → código

| Componente | Código |
|---|---|
| Interfaz web | `frontend/` (HTML/CSS/JS, sin compilación) |
| Servicio backend (API) | `backend/app/main.py`, `backend/app/api/` |
| Enrutador de entradas | `backend/app/ingesta/router.py` |
| Procesamiento de texto, imágenes y audio (modelo único) | `backend/app/modelo/motor.py`, `backend/app/ingesta/extractores.py` |
| Análisis de documentos | `backend/app/ingesta/extractores.py` (`extraer_pdf`, `extraer_docx`) |
| Generación de embeddings | `backend/app/rag/embeddings.py` |
| Base de conocimiento vectorial | `backend/app/db/vectores.py` (Qdrant local) |
| Motor de recuperación (RAG) | `backend/app/rag/recuperador.py` |
| Orquestador y selección de modo | `backend/app/rag/orquestador.py` |
| Respuestas estructuradas | eventos NDJSON + `fuentes`/`ruta` en `conversaciones.db` |
| Monitoreo y evaluación | `backend/app/observabilidad/`, `backend/app/db/monitoreo.py`, `evaluacion/` |
| Ajuste fino | `finetuning/` |

## Requisitos no funcionales

| RNF | Cómo se cumple |
|---|---|
| RNF001 Seguridad y privacidad | Contraseñas PBKDF2-SHA256; cookie HttpOnly/SameSite (Secure con HTTPS); cabecera anti-CSRF `X-PMI`; bloqueo tras 5 intentos; permisos por perfil y por propietario; cada usuario consulta solo sus archivos; guardarraíles de entrada/salida e inyección indirecta (`seguridad/guardrails.py`); originales nunca se modifican; `.env` fuera del repositorio; modelo local: ningún archivo sale de la Mac; HTTPS vía Cloudflare Tunnel. |
| RNF002 Desempeño, confiabilidad y operación | Streaming de la respuesta; progreso por archivo; cola con prioridad; límites configurables; reanudación de la cola al reiniciar; registro de cada solicitud; navegador sin instalar nada; `instalar.sh`/`iniciar.sh`; componentes sustituibles por configuración (`MODELO_ID`, `EMBED_MODEL`). |

## Casos de error

Cada situación que no termina en una respuesta normal tiene su código, mensaje y prueba: ver [`ERRORES.md`](ERRORES.md).
