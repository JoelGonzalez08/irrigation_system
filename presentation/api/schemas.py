"""Modelos de respuesta Pydantic para la API REST de solo consulta.
Conforme a las Secciones 7.2, 8.1 y Tabla 3.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ZonaResponseSchema(BaseModel):
    """Información y parámetros agronómicos de una zona de cultivo."""
    zona_id: str
    nombre_zona: str
    especie: str
    hc: float = Field(description="Humedad crítica que dispara el riego (%)")
    h_min: float = Field(description="Límite inferior banda óptima (%)")
    h_max: float = Field(description="Límite superior banda óptima (%)")
    t_min: int = Field(description="Duración mínima de riego (s)")
    t_max: int = Field(description="Duración máxima de riego (s)")
    delta_min_minutos: float = Field(description="Intervalo mínimo entre riegos (min)")
    q_ml_s: float = Field(description="Caudal de bomba (ml/s)")
    kc: float
    etapa_fenologica: str
    area_m2: float
    ultimo_riego_timestamp: Optional[str] = None


class LecturaResponseSchema(BaseModel):
    """Punto de medición en la serie temporal de un sensor."""
    id: str
    sensor_id: str
    zona_id: Optional[str] = None
    tipo_variable: str
    valor: float
    unidad_medida: str
    fecha_hora: str


class ReporteHistoricoSchema(BaseModel):
    """Reporte analítico generado por AnalisisHistorico y Pandas."""
    zona_id: str
    tasa_desecacion_actual_pct_hora: Optional[float]
    indicador_estabilidad_e_pct: float = Field(description="Ecuación (5): % tiempo en banda óptima")
    total_riegos_registrados: int
    volumen_total_consumido_ml: float
    minutos_desde_ultimo_riego: float
    fecha_generacion: str


class DecisionAuditoriaSchema(BaseModel):
    """Registro de trazabilidad y citas agronómicas de una propuesta del agente."""
    id: str
    zona_id: str
    fecha_hora: str
    requiere_riego: bool
    duracion_segundos: int
    volumen_ml: float
    estrategia: str
    motivo: str
    fragmentos_citados: List[str]
    confianza: float
