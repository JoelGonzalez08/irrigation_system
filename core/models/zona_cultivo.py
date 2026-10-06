"""Modelo de Dominio para la Zona de Cultivo bajo cubierta."""
from typing import Dict, List, Optional
from uuid import UUID, uuid4
from .sensor import Sensor
from .actuador import Actuador


class ZonaCultivo:
    """Modela una parcela o sector bajo cubierta (invernadero/huerta)."""

    def __init__(
        self,
        nombre_zona: str,
        especie: str,
        humedad_optima: float = 65.0,
        umbral_critico_minimo: float = 40.0,
        etapa_fenologica: str = "Vegetativa",
        area_m2: float = 1.0,
        zona_id: Optional[str] = None
    ):
        self.id: UUID = uuid4()
        self.zona_id: str = zona_id or f"ZONA-{str(self.id)[:8]}"
        self.nombre_zona: str = nombre_zona
        self.especie: str = especie
        self.humedad_optima: float = humedad_optima
        self.umbral_critico_minimo: float = umbral_critico_minimo
        self.etapa_fenologica: str = etapa_fenologica
        self.area_m2: float = area_m2

        self.sensores: Dict[str, Sensor] = {}
        self.actuadores: Dict[str, Actuador] = {}

    def agregar_sensor(self, sensor: Sensor):
        """Asocia un sensor a esta zona de cultivo."""
        self.sensores[sensor.sensor_id] = sensor

    def agregar_actuador(self, actuador: Actuador):
        """Asocia un actuador de riego a esta zona de cultivo."""
        self.actuadores[actuador.actuador_id] = actuador

    def esta_en_estres_hidrico(self, humedad_actual: float) -> bool:
        """Determina si la humedad del suelo descendió a niveles críticos."""
        return humedad_actual < self.umbral_critico_minimo

    def calcular_deficit_humedad(self, humedad_actual: float) -> float:
        """Calcula el déficit de humedad respecto al nivel óptimo deseado."""
        return max(0.0, self.humedad_optima - humedad_actual)
