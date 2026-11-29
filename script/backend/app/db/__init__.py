"""Las cinco bases de datos de la plataforma, separadas por responsabilidad.

    usuarios.db        -> cuentas, perfiles y sesiones           (db/usuarios.py)
    conversaciones.db  -> historial de chats                      (db/conversaciones.py)
    archivos.db        -> metadatos y fragmentos de los archivos  (db/archivos.py)
    vectores/          -> base vectorial Qdrant                   (db/vectores.py)
    monitoreo.db       -> trazas, métricas y auditoría            (db/monitoreo.py)
"""
from .. import config
from . import archivos, conversaciones, monitoreo, usuarios


def inicializar_todo() -> None:
    config.asegurar_carpetas()
    usuarios.inicializar()
    conversaciones.inicializar()
    archivos.inicializar()
    monitoreo.inicializar()
