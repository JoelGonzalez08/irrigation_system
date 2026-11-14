"""Definición base del Patrón GoF Strategy para algoritmos de decisión de riego."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional, Tuple
from uuid import UUID, uuid4


@dataclass(frozen=True)
class DecisionRiego:
    """Resultado formal emitido por cualquier estrategia de riego."""
    requiere_riego: bool
    duracion_segundos: int = 0
    volumen_ml: float = 0.0
    motivo: str = ""
    estrategia: str = "NINGUNA"
    codigo_decision: str = "NO_REGAR"  # 'REGAR', 'NO_REGAR', 'ESPERAR_INFILTRACION', 'BLOQUEO_SATURACION', 'SIN_DATO_VALIDO'
    pulsos_fraccionados_s: Tuple[float, ...] = field(default_factory=tuple)
    volumen_total_reposicion_ml: float = 0.0
    modo_ejecucion: str = "AUTONOMO"  # 'AUTONOMO' | 'REQUIERE_APROBACION_HUMANA'
    ticket_hitl_id: Optional[str] = None
    fragmentos_citados: Tuple[str, ...] = field(default_factory=tuple)


@dataclass
class ContextoEvaluacion:
    """Información ambiental, edáfica y de cultivo provista a la estrategia para su evaluación."""
    humedad_suelo: float
    temperatura: float = 25.0
    luminosidad: float = 500.0
    humedad_ambiente: float = 60.0
    hora_actual: Optional[datetime] = None
    tasa_desecacion_estimada: Optional[float] = None  # %/hora
    min_desde_riego: Optional[float] = None
    calidad_lectura: str = "OK"
    diagnostico: Optional[Dict[str, Any]] = None


class EstrategiaRiego(ABC):
    """Clase base abstracta (Strategy) para algoritmos de decisión de riego."""

    def __init__(self, tipo: str):
        self.id: UUID = uuid4()
        self.tipo: str = tipo

    @abstractmethod
    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Evalúa las condiciones y decide si debe accionarse el riego."""
        pass
