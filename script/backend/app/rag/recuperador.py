"""Recuperación híbrida de fragmentos (RF005 / CU-005 paso 4).

Combina dos buscadores con fusión por rangos recíprocos (RRF):
  * semántico: embeddings + Qdrant (busca por significado);
  * léxico: BM25 (no se le escapan nombres propios, cifras ni siglas).
Siempre filtra por usuario: cada persona solo consulta SUS archivos.
"""
from __future__ import annotations

import re
import threading
import unicodedata

from rank_bm25 import BM25Okapi

from .. import config
from ..db import archivos
from ..db.vectores import BaseVectorial
from .embeddings import Codificador

_VACIAS = set(
    "a al algo algun alguna algunas alguno algunos ante antes como con contra cual cuales cuando de del desde "
    "donde dos e el ella ellas ellos en entre era eran es esa esas ese eso esos esta estaba estan estas este esto "
    "estos fue fueron ha hay la las le les lo los mas me mi mis mucho muy nada ni no nos o otra otro para pero "
    "poco por porque que quien se sea segun ser si sin sobre su sus tambien te tiene tienen todo tu un una uno "
    "unos y ya yo the of and to in is it que dice dime cual cuanto cuanta cuantos cuantas".split()
)


def tokenizar(texto: str) -> list[str]:
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-z0-9ñ]+", t) if len(w) > 1 and w not in _VACIAS]


class Recuperador:
    def __init__(self, codificador: Codificador, vectores: BaseVectorial) -> None:
        self.codificador = codificador
        self.vectores = vectores
        self._cache: dict[int, tuple] = {}
        self._lock = threading.Lock()

    def _bm25(self, usuario_id: int):
        version = archivos.version_usuario(usuario_id)
        with self._lock:
            c = self._cache.get(usuario_id)
            if c and c[0] == version:
                return c[1], c[2], c[3]
        frags = archivos.fragmentos_de_usuario(usuario_id)
        ids = [f["id"] for f in frags]
        docs = [f["documento_id"] for f in frags]
        tokens = [tokenizar(f["texto"]) or ["_"] for f in frags]
        modelo = BM25Okapi(tokens) if tokens else None
        with self._lock:
            self._cache[usuario_id] = (version, modelo, ids, docs)
        return modelo, ids, docs

    def buscar(self, usuario_id: int, consulta: str, k: int | None = None,
               documento_ids: list[int] | None = None) -> list[dict]:
        k = k or config.TOP_K
        candidatos: dict[int, dict] = {}

        # 1) búsqueda semántica
        if self.codificador.activo and self.vectores.activa:
            vec = self.codificador.consulta(consulta)
            for rango, (fid, sim) in enumerate(self.vectores.buscar(vec, usuario_id, 24, documento_ids)):
                c = candidatos.setdefault(fid, {"rrf": 0.0, "similitud": None, "bm25": 0.0})
                c["rrf"] += 1 / (60 + rango)
                c["similitud"] = sim

        # 2) búsqueda léxica
        modelo, ids, docs = self._bm25(usuario_id)
        if modelo is not None:
            puntajes = modelo.get_scores(tokenizar(consulta))
            orden = sorted(range(len(ids)), key=lambda i: puntajes[i], reverse=True)
            rango = 0
            for i in orden:
                if puntajes[i] <= 0 or rango >= 24:
                    break
                if documento_ids and docs[i] not in documento_ids:
                    continue
                c = candidatos.setdefault(ids[i], {"rrf": 0.0, "similitud": None, "bm25": 0.0})
                c["rrf"] += 1 / (60 + rango)
                c["bm25"] = float(puntajes[i])
                rango += 1

        # 3) suficiencia: semántica por encima del umbral o coincidencia de palabras
        validos = {fid: c for fid, c in candidatos.items()
                   if c["bm25"] > 0 or (c["similitud"] is not None and c["similitud"] >= config.SIMILITUD_MINIMA)}
        mejores = sorted(validos.items(), key=lambda x: x[1]["rrf"], reverse=True)[:k]
        detalle = archivos.fragmentos_por_id([fid for fid, _ in mejores])
        max_bm25 = max((c["bm25"] for _, c in mejores), default=0) or 1.0
        salida = []
        for fid, c in mejores:
            if fid not in detalle:
                continue
            relevancia = c["similitud"] if c["similitud"] is not None else min(1.0, c["bm25"] / max_bm25)
            salida.append({**detalle[fid], "similitud": c["similitud"], "bm25": round(c["bm25"], 3),
                           "relevancia": round(float(relevancia), 3)})
        return salida
