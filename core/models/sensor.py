"""Modelos de Sensores siguiendo el Diagrama de Clases UML del proyecto."""
from abc import ABC, abstractmethod
from typing import Optional
from uuid import UUID, uuid4
from .lectura import LecturaSensor


class Sensor(ABC):
    """Clase base abstracta que modela cualquier sensor del sistema."""

    def __init__(self, tipo: str, unidad_medida: str, calibracion_offset: float = 0.0, sensor_id: Optional[str] = None):
        self.id: UUID = uuid4()
        self.sensor_id: str = sensor_id or f"{tipo}-{str(self.id)[:8]}"
        self.tipo: str = tipo
        self.unidad_medida: str = unidad_medida
        self.calibracion_offset: float = calibracion_offset
        self.ultima_lectura: Optional[LecturaSensor] = None

    def registrar_lectura(self, valor_crudo: float) -> LecturaSensor:
        """Aplica la calibración y almacena la última lectura registrada."""
        valor_calibrado = self.procesar_valor(valor_crudo)
        lectura = LecturaSensor(
            sensor_id=self.sensor_id,
            valor=round(valor_calibrado, 2),
            unidad_medida=self.unidad_medida
        )
        self.ultima_lectura = lectura
        return lectura

    def obtener_ultima_lectura(self) -> Optional[float]:
        """Retorna el valor de la última lectura o None si no hay registros."""
        return self.ultima_lectura.valor if self.ultima_lectura else None

    @abstractmethod
    def procesar_valor(self, valor_crudo: float) -> float:
        """Aplica lógica o curvas de calibración específicas del tipo de sensor."""
        pass


class SensorHumedadSuelo(Sensor):
    """Sensor de humedad volumétrica del sustrato (%)."""

    def __init__(self, calibracion_offset: float = 0.0, sensor_id: Optional[str] = None):
        super().__init__(tipo="HumedadSuelo", unidad_medida="%", calibracion_offset=calibracion_offset, sensor_id=sensor_id)

    def procesar_valor(self, valor_crudo: float) -> float:
        """Aplica el offset y asegura que el porcentaje se mantenga entre 0% y 100%."""
        val = valor_crudo + self.calibracion_offset
        return max(0.0, min(100.0, val))


class SensorTemperatura(Sensor):
    """Sensor de temperatura ambiental (°C)."""

    def __init__(self, calibracion_offset: float = 0.0, sensor_id: Optional[str] = None):
        super().__init__(tipo="Temperatura", unidad_medida="°C", calibracion_offset=calibracion_offset, sensor_id=sensor_id)

    def procesar_valor(self, valor_crudo: float) -> float:
        """Aplica la corrección por offset térmico."""
        return valor_crudo + self.calibracion_offset


class SensorLuz(Sensor):
    """Sensor de radiación lumínica / LDR (Lux)."""

    def __init__(self, calibracion_offset: float = 0.0, sensor_id: Optional[str] = None):
        super().__init__(tipo="Luz", unidad_medida="lux", calibracion_offset=calibracion_offset, sensor_id=sensor_id)

    def procesar_valor(self, valor_crudo: float) -> float:
        """Asegura valores positivos de lux."""
        val = valor_crudo + self.calibracion_offset
        return max(0.0, val)
