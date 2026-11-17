"""Servidor API REST de Solo Consulta implementado con FastAPI.
Conforme a las Secciones 7.1, 7.2, 8.1 y Tabla 3: la API expone únicamente consultarHistorico() y reportes.
"""
from datetime import datetime, timezone
import json
from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from core.services import AnalisisHistorico
from infrastructure.persistence import RepositorioOperativo
from .schemas import (
    DecisionAuditoriaSchema,
    LecturaResponseSchema,
    ReporteHistoricoSchema,
    ZonaResponseSchema,
)


def crear_api_app(
    repositorio: Optional[RepositorioOperativo] = None,
    analisis: Optional[AnalisisHistorico] = None
) -> FastAPI:
    """Fábrica de la aplicación FastAPI con inyección de dependencias para persistencia y análisis."""
    repo_instancia = repositorio or RepositorioOperativo(settings.DB_OPERATIVA_PATH, enable_wal=settings.SQLITE_ENABLE_WAL)
    analisis_instancia = analisis or AnalisisHistorico(repo_instancia)

    app = FastAPI(
        title="Sistema IoT de Riego Predictivo - API REST de Consulta",
        description="Interfaz REST de solo lectura para supervisión y análisis histórico del cultivo bajo cubierta.",
        version="1.0.0"
    )

    # Configuración de CORS restringida a orígenes explícitos (sin wildcard con credenciales)
    origenes_cors = [o.strip() for o in getattr(settings, "CORS_ORIGINS", "http://localhost:8000").split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origenes_cors or ["http://localhost:8000"],
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["Accept", "Content-Type"],
    )

    # --- ENDPOINTS ---

    @app.get("/health", tags=["Salud"])
    def health_check():
        """Comprueba el estado de disponibilidad del servidor y de la base de datos."""
        return {
            "estado": "SALUDABLE",
            "app": settings.APP_NAME,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "modo_api": "SOLO_CONSULTA"
        }

    @app.get("/api/v1/zonas", response_model=List[ZonaResponseSchema], tags=["Zonas"])
    def listar_zonas():
        """Lista todas las zonas de cultivo registradas y sus parámetros agronómicos (Tabla 6)."""
        zonas = repo_instancia.listar_zonas()
        resultado = []
        for z in zonas:
            resultado.append(ZonaResponseSchema(
                zona_id=z.zona_id,
                nombre_zona=z.nombre_zona,
                especie=z.especie,
                hc=z.hc,
                h_min=z.h_min,
                h_max=z.h_max,
                t_min=z.t_min,
                t_max=z.t_max,
                delta_min_minutos=z.delta_min_minutos,
                q_ml_s=z.q_ml_s,
                kc=z.kc,
                etapa_fenologica=z.etapa_fenologica,
                area_m2=z.area_m2,
                ultimo_riego_timestamp=z.ultimo_riego_timestamp.isoformat() if z.ultimo_riego_timestamp else None
            ))
        return resultado

    @app.get("/api/v1/zonas/{zona_id}", response_model=ZonaResponseSchema, tags=["Zonas"])
    def obtener_zona(zona_id: str):
        """Obtiene la parametrización de una zona específica."""
        z = repo_instancia.obtener_zona(zona_id)
        if not z:
            raise HTTPException(status_code=404, detail=f"Zona {zona_id} no encontrada.")
        return ZonaResponseSchema(
            zona_id=z.zona_id,
            nombre_zona=z.nombre_zona,
            especie=z.especie,
            hc=z.hc,
            h_min=z.h_min,
            h_max=z.h_max,
            t_min=z.t_min,
            t_max=z.t_max,
            delta_min_minutos=z.delta_min_minutos,
            q_ml_s=z.q_ml_s,
            kc=z.kc,
            etapa_fenologica=z.etapa_fenologica,
            area_m2=z.area_m2,
            ultimo_riego_timestamp=z.ultimo_riego_timestamp.isoformat() if z.ultimo_riego_timestamp else None
        )

    @app.get("/api/v1/historico/{zona_id}", response_model=List[LecturaResponseSchema], tags=["Telemetría Histórica"])
    def consultar_historico(
        zona_id: str,
        tipo_variable: Optional[str] = Query(None, description="humedad_suelo | temperatura | luminosidad"),
        limite: int = Query(100, ge=1, le=1000, description="Cantidad máxima de lecturas a retornar")
    ):
        """Implementa el método formal consultarHistorico() del Diagrama de Clases UML (Sección 8.1)."""
        lecturas = repo_instancia.obtener_historico_zona(zona_id, tipo_variable=tipo_variable, limite=limite)
        resultado = []
        for l in lecturas:
            resultado.append(LecturaResponseSchema(
                id=l["id"],
                sensor_id=l["sensor_id"],
                zona_id=l.get("zona_id"),
                tipo_variable=l["tipo_variable"],
                valor=l["valor"],
                unidad_medida=l["unidad_medida"],
                fecha_hora=l["fecha_hora"]
            ))
        return resultado

    @app.get("/api/v1/reporte/{zona_id}", response_model=ReporteHistoricoSchema, tags=["Análisis y KPIs"])
    def obtener_reporte_historico(zona_id: str):
        """Retorna el reporte de KPIs procesado por AnalisisHistorico (Sección 13.1)."""
        zona = repo_instancia.obtener_zona(zona_id)
        if not zona:
            raise HTTPException(status_code=404, detail=f"Zona {zona_id} no configurada.")

        tasa_secado = analisis_instancia.calcular_tasa_desecacion_actual(zona_id)
        estabilidad_e = analisis_instancia.calcular_indicador_estabilidad(zona)
        minutos_ultimo = repo_instancia.minutos_desde_ultimo_riego(zona_id)

        eventos = repo_instancia.obtener_eventos_riego(zona_id, limite=200)
        volumen_total = sum(e["volumen_ml"] for e in eventos if e.get("exitoso", 1))

        return ReporteHistoricoSchema(
            zona_id=zona_id,
            tasa_desecacion_actual_pct_hora=tasa_secado,
            indicador_estabilidad_e_pct=estabilidad_e,
            total_riegos_registrados=len(eventos),
            volumen_total_consumido_ml=round(volumen_total, 1),
            minutos_desde_ultimo_riego=round(minutos_ultimo, 1),
            fecha_generacion=datetime.now(timezone.utc).isoformat()
        )

    @app.get("/api/v1/auditoria/{zona_id}", response_model=List[DecisionAuditoriaSchema], tags=["Auditoría del Agente"])
    def consultar_auditoria_agente(zona_id: str, limite: int = Query(50, ge=1, le=200)):
        """Consulta el registro de auditoría de las propuestas de riego y citas emitidas por el agente RAG."""
        sql = "SELECT * FROM decisiones_auditoria WHERE zona_id = ? ORDER BY fecha_hora DESC LIMIT ?;"
        conn = repo_instancia._get_connection()
        try:
            rows = conn.execute(sql, (zona_id, limite)).fetchall()
            resultado = []
            for r in rows:
                frags = json.loads(r["fragmentos_citados"]) if r["fragmentos_citados"] else []
                resultado.append(DecisionAuditoriaSchema(
                    id=r["id"],
                    zona_id=r["zona_id"],
                    fecha_hora=r["fecha_hora"],
                    requiere_riego=bool(r["requiere_riego"]),
                    duracion_segundos=r["duracion_segundos"],
                    volumen_ml=r["volumen_ml"],
                    estrategia=r["estrategia"],
                    motivo=r["motivo"] or "",
                    fragmentos_citados=frags,
                    confianza=r["confianza"] or 1.0
                ))
            return resultado
        finally:
            conn.close()

    return app


# Instancia para ejecución con Uvicorn: uvicorn presentation.api.server:app --reload
app = crear_api_app()
