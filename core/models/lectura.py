"""Modelo de datos inmutable para las lecturas de los sensores con validación determinista.
Conforme a las especificaciones de las Secciones 1 y 5.4 de 'Variables y fórmulas para riego IOT.md'.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
from typing import Optional, Tuple
from uuid import UUID, uuid4

from .agro_formulas import (
    ADC_MAX_VALIDO,
    ADC_MIN_VALIDO,
    BH1750_MAX_LUX,
    BH1750_SATURACION_DEFECTO_LUX,
    LUX_MAX_VEML7700,
    LUX_SATURACION_VEML7700,
    coherencia_sondas,
    luminosidad_saturada,
)


@dataclass(frozen=True)
class LecturaSensor:
    """Representa una medición puntual capturada por un sensor físico o virtual."""
    sensor_id: str
    valor: float
    unidad_medida: str
    tipo_variable: str = "humedad_suelo"
    id: UUID = field(default_factory=uuid4)
    fecha_hora: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    valor_sonda_2: Optional[float] = None

    @property
    def esta_saturada(self) -> bool:
        """C13 / C22: Indica si una lectura de iluminancia alcanzó el tope de saturación (>= 120 000 lx en VEML7700)."""
        tipo = self.tipo_variable.lower().strip()
        if tipo == "bh1750":
            return self.valor >= BH1750_SATURACION_DEFECTO_LUX
        if any(k in tipo for k in ("luminosidad", "luz", "ev", "veml7700")):
            return luminosidad_saturada(self.valor)
        return False

    def esValida(
        self,
        validar_tiempo_real: bool = False,
        tolerancia_tiempo_segundos: float = 300.0
    ) -> Tuple[bool, str]:
        """Método formal POO de validación determinista de integridad de cada lectura cruda (Tarea 2).

        Rangos físicos aplicados:
        - ADC capacitivo (humedad_suelo_cruda / adc): [800, 3800] cuentas.
        - Divergencia entre sondas: <= 12% válida (advertencia si > 5%, inválida si > 12%).
        - SHT31/41 Temperatura: [-10, 60] °C (y [10, 50] °C plausible en temperatura_aire; [-40, 80] en DHT22).
        - SHT31/41 Humedad Relativa: [5, 100] % (o [0, 100] % general).
        - BH1750 Iluminancia: [0, 65535] lx (marca saturación si >= 54612 lx).
        """
        if self.valor is None or math.isnan(self.valor):
            return False, "Valor nulo o NaN."

        # 1. Validación opcional de marca de tiempo en ingestión en vivo
        if validar_tiempo_real:
            ahora = datetime.now(timezone.utc)
            delta = abs((ahora - self.fecha_hora).total_seconds())
            if delta > tolerancia_tiempo_segundos:
                return False, f"Marca temporal desfasada ({delta:.1f}s de diferencia con el servidor)."

        tipo = self.tipo_variable.lower().strip()

        # 2. ADC capacitivo crudo (M1, M2: 800 a 3800 cuentas)
        if tipo in ("humedad_suelo_cruda", "adc", "adc_sonda", "r1", "r2"):
            if not (ADC_MIN_VALIDO <= self.valor <= ADC_MAX_VALIDO):
                return (
                    False,
                    f"ADC capacitivo ({self.valor} cuentas) fuera de rango válido [{ADC_MIN_VALIDO}, {ADC_MAX_VALIDO}]."
                )
            if self.valor_sonda_2 is not None and not (ADC_MIN_VALIDO <= self.valor_sonda_2 <= ADC_MAX_VALIDO):
                return (
                    False,
                    f"ADC sonda 2 ({self.valor_sonda_2} cuentas) fuera de rango válido [{ADC_MIN_VALIDO}, {ADC_MAX_VALIDO}]."
                )
            return True, ""

        # 3. Humedad volumétrica del sustrato (%) y coherencia entre sondas
        if "humedad_suelo" in tipo:
            if not (0.0 <= self.valor <= 100.0):
                return False, f"Humedad de suelo ({self.valor}%) fuera de rango válido [0, 100]."
            if self.valor_sonda_2 is not None:
                if not (0.0 <= self.valor_sonda_2 <= 100.0):
                    return False, f"Humedad de sonda 2 ({self.valor_sonda_2}%) fuera de rango válido [0, 100]."
                calidad = coherencia_sondas(self.valor, self.valor_sonda_2)
                if calidad == "INVALIDA":
                    dif = abs(self.valor - self.valor_sonda_2)
                    return False, f"Divergencia entre sondas ({dif:.1f}%) supera el máximo permitido (12.0%)."
            return True, ""

        # 4. Temperatura del aire SHT31/SHT41 / bajo cubierta
        if tipo == "temperatura_aire":
            if not (10.0 <= self.valor <= 50.0):
                return False, f"Temperatura de aire bajo cubierta ({self.valor}°C) fuera de rango plausible [10, 50]."
            return True, ""

        if tipo in ("temperatura_sht", "sht31", "sht41"):
            if not (-10.0 <= self.valor <= 60.0):
                return False, f"Temperatura SHT31/41 ({self.valor}°C) fuera de rango [-10, 60]."
            return True, ""

        if "temperatura" in tipo:
            if not (-40.0 <= self.valor <= 80.0):
                return False, f"Temperatura ({self.valor}°C) fuera de rango operativo [-40, 80]."
            return True, ""

        # 5. Humedad relativa del aire SHT31/41 (5 a 100 %)
        if tipo in ("humedad_aire", "hr", "sht_hr"):
            if not (5.0 <= self.valor <= 100.0):
                return False, f"Humedad relativa ({self.valor}%) fuera de rango válido SHT [5, 100]."
            return True, ""

        if "humedad_ambiente" in tipo:
            if not (0.0 <= self.valor <= 100.0):
                return False, f"Humedad relativa del aire ({self.valor}%) fuera de rango válido [0, 100]."
            return True, ""

        # 6. Iluminancia VEML7700 (0 a 120 000 lx; >= 120 000 lx marca saturación) o BH1750 legado
        if tipo == "bh1750":
            if not (0.0 <= self.valor <= BH1750_MAX_LUX):
                return False, f"Iluminancia ({self.valor} lx) fuera de rango válido BH1750 [0, {BH1750_MAX_LUX}]."
            if self.esta_saturada:
                return True, "SATURADA"
            return True, ""

        if any(k in tipo for k in ("luminosidad", "luz", "ev", "veml7700")):
            if not (0.0 <= self.valor <= LUX_MAX_VEML7700):
                return False, f"Iluminancia ({self.valor} lx) fuera de rango válido VEML7700 [0, {LUX_MAX_VEML7700}]."
            if self.esta_saturada:
                return True, "SATURADA"
            return True, ""

        # 7. Variables pasivas de calidad de aire ENS160 (C26: eCO2, TVOC, AQI solo registro)
        if tipo == "eco2":
            if not (400.0 <= self.valor <= 65000.0):
                return False, f"eCO2 ENS160 ({self.valor} ppm) fuera de rango [400, 65000]."
            return True, ""
        if tipo == "tvoc":
            if not (0.0 <= self.valor <= 65000.0):
                return False, f"TVOC ENS160 ({self.valor} ppb) fuera de rango [0, 65000]."
            return True, ""
        if tipo == "aqi":
            if not (1.0 <= self.valor <= 5.0):
                return False, f"AQI ENS160 ({self.valor}) fuera de rango [1, 5]."
            return True, ""

        return True, ""

    def es_valida(
        self,
        validar_tiempo_real: bool = False,
        tolerancia_tiempo_segundos: float = 300.0
    ) -> Tuple[bool, str]:
        """Alias en snake_case de esValida() para compatibilidad con toda la base de código."""
        return self.esValida(
            validar_tiempo_real=validar_tiempo_real,
            tolerancia_tiempo_segundos=tolerancia_tiempo_segundos
        )

    @staticmethod
    def evaluar_coherencia_sondas(theta1_pct: float, theta2_pct: float) -> Tuple[bool, str, float]:
        """Evalúa la tolerancia entre sondas gemelas (Sección 5.4).

        Retorna (es_valida_bool, estado_calidad_str, delta_theta_pct).
        """
        dif = abs(float(theta1_pct) - float(theta2_pct))
        calidad = coherencia_sondas(theta1_pct, theta2_pct)
        return calidad != "INVALIDA", calidad, round(dif, 2)

    def to_dict(self) -> dict:
        """Serializa la lectura a formato diccionario."""
        return {
            "id": str(self.id),
            "sensor_id": self.sensor_id,
            "tipo_variable": self.tipo_variable,
            "valor": self.valor,
            "unidad_medida": self.unidad_medida,
            "fecha_hora": self.fecha_hora.isoformat(),
            "esta_saturada": self.esta_saturada
        }
