"""Esquemas de validación de mensajes M2M con Pydantic.
Soporta el formato compacto oficial (Código 1, Sección 10.1) y el formato agrupado multivariable.
"""
from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field


class TelemetriaCompactaSchema(BaseModel):
    """Formato oficial de mensaje publicado por el ESP32 (Código 1, Sección 10.1).
    
    Ejemplo: {"zona_id": "1", "sensor": "humedad_suelo", "valor": 41.8, "unidad": "%"}
    """
    zona_id: Union[str, int] = "ZONA-01"
    sensor: str = Field(description="Tipo de sensor o ID, ej: humedad_suelo, temperatura, luminosidad")
    valor: float
    unidad: str = "%"
    adc: Optional[float] = None
    ts_dispositivo: Optional[Union[int, float, str]] = None


class TelemetriaAgrupadaSchema(BaseModel):
    """Formato agrupado multivariable emitido por nodos ESP32 concentradores o el simulador."""
    nodo_id: str = "ESP32-DEV"
    zona_id: Union[str, int] = "ZONA-01"
    temperatura: Optional[float] = None
    humedad_ambiente: Optional[float] = None
    humedad_suelo: Optional[float] = None
    luminosidad: Optional[float] = None
    bomba_activa: Optional[bool] = None
    rssi_dbm: Optional[int] = None
    adc: Optional[float] = None
    eco2: Optional[float] = None
    tvoc: Optional[float] = None
    aqi: Optional[int] = None
    pwm_pct: Optional[int] = None
    rpm_estimadas: Optional[float] = None
    revoluciones_estimadas: Optional[float] = None
    ts_dispositivo: Optional[Union[int, float, str]] = None


class ComandoM2MSchema(BaseModel):
    """Formato de comando despachado desde el servidor hacia el actuador del ESP32."""
    accion: str = Field(description="ACTIVAR_RIEGO | REGAR | DETENER_RIEGO | CALIBRAR | REINICIAR")
    duracion_segundos: int = Field(default=10, ge=1, le=120)
    potencia_pct: Optional[int] = Field(default=None, ge=0, le=100, description="PWM del L298N (0-100 %)")
    rpm_objetivo: Optional[float] = Field(default=None, ge=0, description="RPM estimadas deseadas del JGA25-370 (lazo abierto)")
    origen: str = "SERVIDOR_CENTRAL"
