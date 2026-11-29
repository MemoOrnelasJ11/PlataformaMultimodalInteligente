"""Registro de los servicios compartidos (se crean una vez al arrancar, en main.py)."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .db.vectores import BaseVectorial
    from .ingesta.pipeline import Ingestor
    from .modelo.motor import MotorBase
    from .rag.embeddings import Codificador
    from .rag.orquestador import Orquestador
    from .rag.recuperador import Recuperador

motor: "MotorBase"
codificador: "Codificador"
vectores: "BaseVectorial"
ingestor: "Ingestor"
recuperador: "Recuperador"
orquestador: "Orquestador"
