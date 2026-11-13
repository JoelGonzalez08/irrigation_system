"""Componentes visuales y diálogos reutilizables de la HMI SCADA."""

from .login import (
    AuthService,
    DEMO_PASS,
    DEMO_USER,
    LoginDialog,
    sanitizar_usuario,
    validar_credenciales,
)
from .panels import BitacoraPanelWidget, ControlPanelWidget
from .widgets import Banner, KpiTile, MetricCard, StatusBadge, Toast

__all__ = [
    "AuthService",
    "Banner",
    "BitacoraPanelWidget",
    "ControlPanelWidget",
    "DEMO_PASS",
    "DEMO_USER",
    "KpiTile",
    "LoginDialog",
    "MetricCard",
    "StatusBadge",
    "Toast",
    "sanitizar_usuario",
    "validar_credenciales",
]
