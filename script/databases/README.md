# Bases de datos (separadas por responsabilidad)

Se crean solas al arrancar. No se suben al repositorio (ver `.gitignore`).

| Carpeta | Archivo | Motor | Qué guarda | Requisitos | Código |
|---|---|---|---|---|---|
| `usuarios/` | `usuarios.db` | SQLite | cuentas, perfil, contraseña (PBKDF2), bloqueo, sesiones | RF001, RF008 | `backend/app/db/usuarios.py` |
| `conversaciones/` | `conversaciones.db` | SQLite | conversaciones y mensajes por usuario, fuentes citadas, ruta, calificación 👍/👎, prompt usado | RF006, RF009 | `backend/app/db/conversaciones.py` |
| `archivos/` | `archivos.db` + `almacen/<usuario>/` | SQLite + disco | metadatos, estado y fragmentos de cada archivo; originales intactos | RF002, RF003, RF004 | `backend/app/db/archivos.py` |
| `vectores/` | colección `fragmentos` | Qdrant (modo local) | un vector por fragmento con usuario y documento | RF003, RF005 | `backend/app/db/vectores.py` |
| `monitoreo/` | `monitoreo.db` + `pmi.log` | SQLite | solicitudes, trazas paso a paso, tokens, latencia, calidad, bitácora | RF007 | `backend/app/db/monitoreo.py` |

Los identificadores de usuario y documento enlazan las bases entre sí. `tmp/` guarda archivos
temporales (segmentos de audio, páginas renderizadas) que se borran al terminar.

Respaldo: detén el servidor y copia la carpeta `databases/` completa.
Para empezar de cero: detén el servidor y borra la carpeta (se perderán cuentas y archivos).
