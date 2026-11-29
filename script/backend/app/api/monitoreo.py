"""RF007 · CU-007 Monitorear la plataforma (solo administrador) + estado de salud.

GET /api/v1/salud                          estado de la plataforma y de sus servicios dependientes
GET /api/v1/monitoreo                      métricas, indicadores de calidad, solicitudes y servicios
GET /api/v1/monitoreo/solicitudes/{id}     traza de una solicitud (pasos, llamadas al modelo, tiempos)
GET /api/v1/monitoreo/eventos              bitácora de auditoría (accesos, cargas, eliminaciones, cuentas)
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from .. import config, servicios
from ..db import archivos, conversaciones, monitoreo, usuarios
from ..db.base import ahora
from ..seguridad.auth import solo_administrador

router = APIRouter(tags=["RF007 Monitoreo"])

OPERATIVO, DEGRADADO, SIN_SERVICIO = "Operativo", "Degradado", "Sin servicio"


def _probar(nombre: str, funcion) -> dict:
    try:
        detalle = funcion()
        if isinstance(detalle, tuple):
            estado, texto = detalle
        else:
            estado, texto = OPERATIVO, detalle
    except Exception as e:  # noqa: BLE001
        estado, texto = SIN_SERVICIO, str(e)[:200]
    return {"servicio": nombre, "estado": estado, "detalle": texto}


def estado_servicios() -> dict:
    """CU-007 paso 3: verifica backend, bases de datos, base vectorial, modelo y monitoreo."""
    motor = servicios.motor.estado()

    def modelo():
        if motor["error"]:
            return SIN_SERVICIO, motor["error"]
        if not motor["listo"]:
            return DEGRADADO, "Cargando el modelo…"
        extra = f" · adaptador LoRA: {motor['adaptador']}" if motor["adaptador"] else ""
        return OPERATIVO, f"{motor['modelo']} ({motor['motor']}) · en cola: {motor['en_cola']}{extra}"

    def vectorial():
        cod, vec = servicios.codificador, servicios.vectores
        if not config.EMBED_MODEL:
            return OPERATIVO, "Desactivada por configuración: búsqueda solo por palabras (BM25)"
        if cod.error or vec.error:
            return DEGRADADO, f"Solo BM25. {cod.error or vec.error}"
        return OPERATIVO, f"Qdrant local · {vec.contar()} vectores · {cod.modelo_id}"

    def sqlite():
        usuarios.total()
        archivos.total_fragmentos()
        conversaciones.listar(-1)
        return OPERATIVO, "usuarios.db, archivos.db y conversaciones.db accesibles"

    def ingesta():
        e = servicios.ingestor.estado()
        return OPERATIVO, f"En cola: {e['en_cola']} · procesando: {e['procesando'] or 'ninguno'}"

    lista = [
        {"servicio": "Backend (API)", "estado": OPERATIVO, "detalle": "FastAPI respondiendo"},
        _probar("Modelo multimodal", modelo),
        _probar("Base de conocimiento vectorial", vectorial),
        _probar("Bases de datos", sqlite),
        _probar("Cola de procesamiento", ingesta),
        _probar("Monitoreo", lambda: (OPERATIVO, "monitoreo.db accesible") if monitoreo.ping() else None),
    ]
    estados = {s["estado"] for s in lista}
    general = OPERATIVO if estados == {OPERATIVO} else DEGRADADO  # CU-007 exc. 3a / 3b
    afectados = [s["servicio"] for s in lista if s["estado"] != OPERATIVO]
    return {"estado": general, "afectados": afectados, "servicios": lista, "verificado": ahora(),
            "modelo_listo": motor["listo"], "modelo_error": motor["error"]}


@router.get("/api/v1/salud")
def salud():
    return estado_servicios()


def _iso(fecha: str | None, fin: bool = False) -> str | None:
    if not fecha:
        return None
    if len(fecha) == 10:  # AAAA-MM-DD
        return f"{fecha}T23:59:59+00:00" if fin else f"{fecha}T00:00:00+00:00"
    return datetime.fromisoformat(fecha).astimezone(timezone.utc).isoformat(timespec="seconds")


@router.get("/api/v1/monitoreo")
def tablero(desde: str | None = None, hasta: str | None = None, tipo: str | None = None,
            _: dict = Depends(solo_administrador)):
    d, h = _iso(desde), _iso(hasta, fin=True)
    r = monitoreo.resumen(d, h)
    solicitudes = monitoreo.listar_solicitudes(d, h, tipo, limite=300)
    nombres = usuarios.nombres({s["usuario_id"] for s in solicitudes if s["usuario_id"]})
    for s in solicitudes:  # nombre de quien hizo la solicitud
        s["usuario"] = nombres.get(s["usuario_id"], "—")
    cal = conversaciones.estadisticas_calificacion(d)
    total_cal = cal["utiles"] + cal["no_utiles"]
    return {
        "periodo": {"desde": d, "hasta": h},
        "resumen": r,
        "calidad": {
            "relevancia_media": r["relevancia"] or None,
            "apego_fuentes": r["apego"] or None,
            "tasa_errores": r["tasa_errores"],
            "satisfaccion": (cal["utiles"] / total_cal) if total_cal else None,
            "calificaciones": cal,
        },
        "archivos": archivos.contar_por_estado(),
        "solicitudes": solicitudes,
        "salud": estado_servicios(),
        "costo_nota": "El modelo corre localmente: no hay costo por API. "
                      "COSTO_POR_1K_TOKENS permite asignar un costo de referencia.",
    }


@router.get("/api/v1/monitoreo/solicitudes/{solicitud_id}")
def traza(solicitud_id: str, _: dict = Depends(solo_administrador)):
    t = monitoreo.traza(solicitud_id)
    if t is None:
        raise HTTPException(404, "Solicitud no encontrada.")
    t["usuario"] = usuarios.nombres({t["usuario_id"]}).get(t["usuario_id"], "—") if t["usuario_id"] else "—"
    return t


@router.get("/api/v1/monitoreo/eventos")
def eventos(_: dict = Depends(solo_administrador)):
    ev = monitoreo.listar_eventos(200)
    nombres = usuarios.nombres({e["usuario_id"] for e in ev if e["usuario_id"]})
    for e in ev:
        e["usuario"] = nombres.get(e["usuario_id"], "—")
    return {"eventos": ev}
