"""Modelos de Sensores siguiendo el Diagrama de Clases UML y la Ecuación (1) de calibración."""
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
            tipo_variable=self.tipo,
            valor=round(valor_calibrado, 2),
            unidad_medida=self.unidad_medida
        )
        self.ultima_lectura = lectura
        return lectura

    def obtener_ultima_lectura(self) -> Optional[float]:
        """Retorna el valor de la última lectura o None si no hay registros."""
        return self.ultima_lectura.valor if self.ultima_lectura else None

    def leer_valor(self, valor_crudo: Optional[float] = None) -> float:
        """Lee y procesa un valor crudo (o retorna la última lectura calibrada si no se provee)."""
        if valor_crudo is not None:
            return self.registrar_lectura(valor_crudo).valor
        if self.ultima_lectura is not None:
            return self.ultima_lectura.valor
        return 0.0

    def leerValor(self, valor_crudo: Optional[float] = None) -> float:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.leer_valor(valor_crudo=valor_crudo)

    def calibrar(self, nuevo_offset: float) -> None:
        """Actualiza el offset de calibración del sensor."""
        self.calibracion_offset = float(nuevo_offset)

    @abstractmethod
    def procesar_valor(self, valor_crudo: float) -> float:
        """Aplica lógica o curvas de calibración específicas del tipo de sensor."""
        pass


class SensorHumedadSuelo(Sensor):
    """Sensor capacitivo analógico de humedad del suelo con calibración por Ecuación (1)."""

    def __init__(
        self,
        r_seco_rs: float = 3200.0,
        r_saturacion_rh: float = 1350.0,
        calibracion_offset: float = 0.0,
        sensor_id: Optional[str] = None
    ):
        super().__init__(tipo="humedad_suelo", unidad_medida="%", calibracion_offset=calibracion_offset, sensor_id=sensor_id)
        self.r_seco = r_seco_rs
        self.r_saturacion = r_saturacion_rh

    def calibrar_referencias(self, r_seco: float, r_saturacion: float):
        """Permite actualizar en caliente los dos puntos de referencia físicos (Rs, Rh)."""
        if r_seco <= r_saturacion:
            raise ValueError("La lectura en seco (Rs) debe ser mayor que la de saturación (Rh).")
        self.r_seco = r_seco
        self.r_saturacion = r_saturacion

    def procesar_valor(self, valor_crudo: float) -> float:
        """Aplica la Ecuación (1): H = min(100, max(0, 100 * (Rs - R) / (Rs - Rh)))."""
        # Si el valor ya viene en porcentaje (0-100), solo aplicar offset
        if 0.0 <= valor_crudo <= 100.0 and self.r_seco == 100.0:
            val = valor_crudo + self.calibracion_offset
            return min(100.0, max(0.0, val))

        denominador = self.r_seco - self.r_saturacion
        if denominador == 0:
            return 0.0

        h_calc = 100.0 * (self.r_seco - valor_crudo) / denominador
        h_calibrado = h_calc + self.calibracion_offset
        return min(100.0, max(0.0, h_calibrado))


class SensorTemperatura(Sensor):
    """Sensor DHT22 de temperatura ambiental (°C)."""

    def __init__(self, calibracion_offset: float = 0.0, sensor_id: Optional[str] = None):
        super().__init__(tipo="temperatura", unidad_medida="°C", calibracion_offset=calibracion_offset, sensor_id=sensor_id)

    def procesar_valor(self, valor_crudo: float) -> float:
        """Aplica la corrección por offset térmico."""
        return valor_crudo + self.calibracion_offset


class SensorLuz(Sensor):
    """Sensor LDR con divisor resistivo (Tabla 5: relativa normalizada [0, 1] o Lux)."""

    def __init__(self, normalizado_0_1: bool = True, calibracion_offset: float = 0.0, sensor_id: Optional[str] = None):
        unidad = "relativa" if normalizado_0_1 else "lux"
        super().__init__(tipo="luminosidad", unidad_medida=unidad, calibracion_offset=calibracion_offset, sensor_id=sensor_id)
        self.normalizado_0_1 = normalizado_0_1

    def procesar_valor(self, valor_crudo: float) -> float:
        """Normaliza entre [0, 1] si proviene del ADC de 12 bits [0, 4095]."""
        if self.normalizado_0_1:
            if valor_crudo > 1.0:
                val = valor_crudo / 4095.0
            else:
                val = valor_crudo
            return min(1.0, max(0.0, val + self.calibracion_offset))
        return max(0.0, valor_crudo + self.calibracion_offset)
