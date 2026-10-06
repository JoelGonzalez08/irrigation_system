"""Definición base del Patrón GoF Strategy para algoritmos de decisión de riego."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4


@dataclass(frozen=True)
class DecisionRiego:
    """Resultado formal emitido por cualquier estrategia de riego."""
    requiere_riego: bool
    duracion_segundos: int = 0
    volumen_ml: float = 0.0
    motivo: str = ""
    estrategia: str = "NINGUNA"


@dataclass
class ContextoEvaluacion:
    """Información ambiental y de cultivo provista a la estrategia para su evaluación."""
    humedad_suelo: float
    temperatura: float = 25.0
    luminosidad: float = 500.0
    humedad_ambiente: float = 60.0
    hora_actual: Optional[datetime] = None
    tasa_desecacion_estimada: Optional[float] = None  # %/hora obtenido de Pandas


class EstrategiaRiego(ABC):
    """Clase base abstracta (Strategy) para algoritmos de decisión de riego."""

    def __init__(self, tipo: str):
        self.id: UUID = uuid4()
        self.tipo: str = tipo

    @abstractmethod
    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Evalúa las condiciones y decide si debe accionarse el riego."""
        pass
