"""Componentes visuales y diálogos reutilizables de la HMI SCADA."""

from .login import (
    AuthService,
    DEMO_PASS,
    DEMO_USER,
    LoginDialog,
    sanitizar_usuario,
    validar_credenciales,
)
from .panels import NOMBRES_ESTRATEGIA, BitacoraPanelWidget, ControlPanelWidget, nombre_estrategia
from .widgets import Banner, BarraHumedad, KpiTile, MetricCard, PanelAccion, StatusBadge, Toast

__all__ = [
    "AuthService",
    "Banner",
    "BarraHumedad",
    "BitacoraPanelWidget",
    "ControlPanelWidget",
    "DEMO_PASS",
    "DEMO_USER",
    "KpiTile",
    "LoginDialog",
    "MetricCard",
    "PanelAccion",
    "StatusBadge",
    "Toast",
    "sanitizar_usuario",
    "validar_credenciales",
    "NOMBRES_ESTRATEGIA",
    "nombre_estrategia",
]
