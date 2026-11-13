"""Módulos de pestañas centrales de la HMI SCADA."""

from .cognitive_tab import CognitiveAuditTabWidget
from .strategies_tab import StrategiesTabWidget
from .telemetry_tab import GAP_GRAFICA_S, MAX_PUNTOS_GRAFICA, SERIES, TelemetryTabWidget

__all__ = [
    "CognitiveAuditTabWidget",
    "GAP_GRAFICA_S",
    "MAX_PUNTOS_GRAFICA",
    "SERIES",
    "StrategiesTabWidget",
    "TelemetryTabWidget",
]
