"""Prueba la ruta semántica (embeddings + Qdrant) con un codificador de juguete.

Se ejecuta en un proceso aparte del resto:  python -m pytest -q tests/test_vectorial.py
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="pmi_vec_"))
os.environ.update({"MODELO_BACKEND": "mock", "DB_DIR": str(TMP / "databases"), "EMBED_MODEL": "juguete-e5",
                   "SIMILITUD_MINIMA": "0.05"})


def _cargar_juguete(self):
    """Sustituye la carga MLX por bolsas de palabras hasheadas (no requiere GPU ni descargas)."""
    def codificar(textos):
        salida = []
        for t in textos:
            v = np.zeros(64)
            for w in t.lower().split():
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
            salida.append(v / (np.linalg.norm(v) or 1))
        return np.array(salida, dtype=np.float32)
    self.dimension = 64
    return codificar


from app.rag import embeddings  # noqa: E402

embeddings.Codificador._cargar = _cargar_juguete

from fastapi.testclient import TestClient  # noqa: E402

from app import main, servicios  # noqa: E402
from app.db import usuarios  # noqa: E402

H = {"X-PMI": "1"}


def _pdf_digital() -> bytes | None:
    """Crea un PDF con texto real usando LibreOffice si está disponible."""
    import docx

    d = docx.Document()
    d.add_paragraph("Reporte anual. La cosecha de café de la finca Esperanza fue de 820 toneladas.")
    src = TMP / "reporte.docx"
    d.save(src)
    try:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(TMP), str(src)],
                       check=True, capture_output=True, timeout=120)
        return (TMP / "reporte.pdf").read_bytes()
    except Exception:  # noqa: BLE001
        return None


def test_busqueda_semantica_y_borrado():
    with TestClient(main.app) as c:
        assert servicios.vectores.activa
        usuarios.crear("Eva", "eva@pmi.local", "usuario", "eva123456", debe_cambiar=False)
        c.post("/api/v1/sesiones", json={"correo": "eva@pmi.local", "password": "eva123456"}, headers=H)
        archivos = [("archivos", ("cafe.txt", b"La finca produce cafe de altura en Veracruz.", "text/plain"))]
        pdf = _pdf_digital()
        if pdf:
            archivos.append(("archivos", ("reporte.pdf", pdf, "application/pdf")))
        r = c.post("/api/v1/documentos", files=archivos, headers=H).json()
        assert not r["rechazados"], r
        ids = [d["id"] for d in r["aceptados"]]
        for _ in range(100):
            docs = c.get("/api/v1/documentos").json()["documentos"]
            if all(d["estado"] == "listo" for d in docs):
                break
            time.sleep(0.2)
        assert servicios.vectores.contar() >= len(ids)
        if pdf:
            pdfdoc = next(d for d in docs if d["nombre"] == "reporte.pdf")
            assert pdfdoc["meta"]["escaneado"] is False and pdfdoc["meta"]["paginas"] == 1
        res = servicios.recuperador.buscar(docs[0]["usuario_id"], "cafe finca")
        assert res and res[0]["similitud"] is not None
        r = c.post("/api/v1/consultas", json={"pregunta": "¿Dónde está la finca de café?"}, headers=H)
        eventos = [json.loads(x) for x in r.text.splitlines()]
        assert eventos[-1]["tipo"] == "fin"
        antes = servicios.vectores.contar()
        c.delete(f"/api/v1/documentos/{ids[0]}", headers=H)
        assert servicios.vectores.contar() < antes
