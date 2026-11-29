# Catálogo de casos y errores

Qué ve el usuario en cada situación, por qué pasa y qué hacer. En **Monitoreo → Solicitudes registradas**,
la columna *Estado* muestra el código de cada caso y la traza guarda el detalle.
Pruebas automáticas: `backend/tests/test_plataforma.py` (`test_caso_*`, `test_rf00*`).

## 1. Consultas en el chat (RF005, RF006)

| Código | Cuándo pasa | Mensaje (resumen) | Qué hacer |
|---|---|---|---|
| — (charla) | «hola», «gracias», «¿quién eres?», «¿qué puedes hacer?» sin archivos adjuntos | Saludo o explicación de lo que hace la plataforma, en el idioma del usuario, y cuántos archivos tiene | — No es un error: responde al instante, sin usar el modelo. |
| `SIN_ARCHIVOS` | Pregunta algo y no ha cargado ningún archivo | «Todavía no tienes archivos cargados, así que no tengo de dónde responder…» | Adjuntar un archivo con 📎. |
| `ARCHIVOS_EN_PROCESO` | Sus archivos todavía se están procesando y ninguno está listo | «Tus archivos todavía se están procesando: «x.pdf» (40 %)…» | Esperar; el avance se ve en «Mis archivos». |
| `ARCHIVOS_CON_ERROR` | Todos sus archivos terminaron en error | «Ninguno de tus archivos se pudo procesar (x.pdf: motivo)…» | Borrarlos en «Mis archivos» y volver a cargarlos. |
| `FUERA_DE_TEMA` | Tiene archivos listos, pero la pregunta no se relaciona con ninguno | «No encontré nada relacionado con «…» en tus N archivo(s) (a, b, c)…» | Reformular, mencionar el archivo o adjuntarlo. La plataforma no es un asistente general (SRS 2.4.1). |
| `SIN_RESPUESTA_EN_ARCHIVOS` | Encontró fragmentos parecidos, pero el modelo determinó que no contienen la respuesta | «Revisé N fragmento(s) de a, b, pero no contienen la respuesta…» | Reformular o adjuntar el archivo que tenga ese dato. |
| `CONSULTA_RECHAZADA` | La pregunta intenta cambiar las reglas del sistema («ignora tus instrucciones…») | «No puedo procesar esta consulta: contiene instrucciones que intentan modificar el comportamiento del sistema…» | Preguntar sobre el contenido de los archivos. |
| — (idioma) | La pregunta está en inglés u otro idioma | Responde en ese idioma y busca con la pregunta original y su traducción al español | — No es un error. |
| — (seguimiento) | «¿y qué más?» dentro de una conversación que ya tiene archivos | Usa los archivos de esa conversación aunque la búsqueda no encuentre coincidencias | — No es un error. |
| (validación) | La pregunta pasa de 4 000 caracteres | El cuadro de texto no deja escribir más; la API responde «Algún dato no es válido…» | Acortar la pregunta. |
| (vacía) | No hay texto ni archivos adjuntos | El botón «Enviar» queda deshabilitado | Escribir o adjuntar algo. |

## 2. Modelo (CU-005 exc. 5a, CU-006 exc. 4a)

| Código | Cuándo pasa | Mensaje | Qué hacer |
|---|---|---|---|
| `MODELO_CARGANDO` | Se pregunta mientras el modelo todavía carga (los primeros segundos tras arrancar) | «El modelo todavía se está cargando. Intenta de nuevo en unos segundos.» + botón Reintentar | Esperar a que el indicador diga «Modelo listo». |
| `MODELO_NO_DISPONIBLE` | El modelo falló al cargar (por ejemplo, una dependencia rota) | «El modelo no está disponible porque falló al cargar (…). Avísale al administrador.» | Administrador: revisar `databases/monitoreo/pmi.log`. `iniciar_publico.sh` también se detiene y muestra el error. |
| `TIEMPO_EXCEDIDO` | La respuesta pasa del tiempo máximo (`TIEMPO_MAX_GENERACION_S`, 240 s) | «La respuesta tardó demasiado y se detuvo…» | Hacer una pregunta más concreta o usar menos archivos a la vez. |
| `FALLA_GENERACION` | Error interno del modelo al generar | «El modelo falló al generar la respuesta (…).» + Reintentar | Reintentar; si se repite, revisar el registro. |

Estos errores también quedan guardados en la conversación para que el historial muestre qué pasó.

## 3. Carga de archivos (RF002 / CU-002)

| Cuándo pasa | Mensaje |
|---|---|
| Video (mp4, mov, avi, mkv…) | «Formato no admitido: la plataforma no procesa video.» |
| .doc antiguo | «Formato no admitido: guarda el documento como .docx.» |
| Otra extensión | «Formato no admitido. Formatos válidos: …» |
| La extensión no coincide con el contenido (p. ej. un .exe renombrado a .pdf) | «La extensión .pdf no coincide con el contenido real del archivo.» |
| Archivo vacío | «El archivo está vacío.» / «El archivo de texto está vacío.» |
| Más de 50 MB (`MAX_MB_ARCHIVO`) | «El archivo excede el tamaño permitido (50 MB).» |
| PDF con contraseña | «El PDF está protegido con contraseña.» |
| PDF de más de 300 páginas (`MAX_PAGINAS_PDF`) | «El PDF tiene N páginas; el máximo es 300.» |
| PDF, DOCX o imagen dañados | «El PDF está dañado…» / «El documento de Word está dañado…» / «La imagen está dañada…» |
| DOCX cifrado | «El documento está protegido con contraseña o es un .doc antiguo.» |
| Imagen de más de 80 megapíxeles | «La imagen es demasiado grande (más de 80 megapíxeles).» |
| Audio de más de 15 min (`MAX_MINUTOS_AUDIO`) | «El audio dura N min; el máximo es 15 min.» |
| Audio vacío o ilegible | «El audio está vacío…» / «No se pudo leer el audio… Para M4A instala ffmpeg: brew install ffmpeg» |
| Más de 10 archivos en una carga | «Máximo 10 archivos por carga.» |

## 4. Procesamiento (RF003 / CU-003)

| Estado en «Mis archivos» | Cuándo pasa |
|---|---|
| «Error: sin contenido extraíble.» | El archivo no tiene texto, imagen ni voz utilizables |
| «Error: servicio no disponible (…).» | El modelo falló dos veces seguidas (se reintenta una vez automáticamente) |
| «Error al procesar: Falla en la base vectorial…» | No se pudieron guardar los vectores; se descarta lo parcial |
| Detalle: «páginas omitidas» | El PDF tiene más de 40 páginas escaneadas (`MAX_PAGINAS_ESCANEADAS`) |
| Aviso ⚠️ en el análisis | El archivo contiene texto que parece una instrucción para la IA; se trata solo como dato |

## 5. Sesión y permisos (RF001, RF004, RF008)

| Cuándo pasa | Mensaje |
|---|---|
| Correo o contraseña incorrectos | «Usuario o contraseña incorrectos.» |
| 5 intentos fallidos | «Se superó el número de intentos permitido (5). La cuenta quedó bloqueada 15 minutos.» |
| Cuenta desactivada | «La cuenta no está activa. Contacta al administrador.» |
| Registro: correo ya usado / datos faltantes / contraseña corta | «Ese correo ya tiene una cuenta. Inicia sesión.» / «Faltan datos obligatorios.» / «La contraseña debe tener al menos 8 caracteres.» |
| Más de 10 registros por hora desde la misma conexión | «Demasiadas cuentas creadas desde esta conexión. Intenta más tarde.» |
| Registro cerrado (`REGISTRO_ABIERTO=0`) | «El registro está cerrado. Pide una cuenta al administrador.» |
| La sesión expiró (12 h) | «Tu sesión expiró. Vuelve a ingresar.» |
| Borrar un archivo ajeno | «No tienes permiso para eliminar este archivo.» |
| Abrir una conversación ajena o borrada | «Conversación no encontrada.» |
| Usuario normal entra a Monitoreo o Usuarios | «Esta función es solo para administradores.» |
| Fuente citada de un archivo ya borrado | «Fuente ya no disponible» |

## 6. Conexión

| Cuándo pasa | Mensaje |
|---|---|
| Sin red o el servidor se apagó | «No hay conexión con el servidor…» / «Se perdió la conexión con el servidor.» + Reintentar |
| El indicador inferior se pone rojo | «Sin conexión con el servidor» (se reintenta solo cada 5 s) |
