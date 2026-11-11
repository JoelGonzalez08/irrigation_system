"""sustrato.py
Perfil del sustrato medido y bandas de humedad relativas que se adaptan a él.
Depende de core.models.zona_cultivo.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from core.models.zona_cultivo import AJI, ALBAHACA, ZonaCultivo


@dataclass(frozen=True)
class PerfilSustrato:
    """Representa las propiedades físicas medidas del sustrato en contenedor."""
    nombre: str
    mezcla: str  # p. ej. "turba:cascarilla 70:30 v/v"
    altura_m: float  # altura efectiva del sustrato en la maceta (define Zr)
    theta_fc_pct: float  # capacidad de contenedor medida a esa altura (%)
    theta_wp_pct: float  # límite inferior, agua no disponible (%)
    porosidad_total_pct: float  # porosidad total medida (%)
    theta_estres_pct: Optional[float] = None  # humedad de inicio de estrés medida (%)
    capacidad_aire_min_pct: float = 10.0  # aire mínimo para evitar hipoxia (diseño, %)
    t_equilibrio_min: float = 10.0  # minutos tras un pulso para estabilizar las sondas
    coef_cal: Tuple[float, ...] = ()  # (a, b) de la calibración gravimétrica F01
    densidad_aparente_rb: float = 1.45  # densidad aparente seca en suelo franco-arenoso (g/cm³)
    velocidad_infiltracion_ib_mm_h: float = 25.0  # velocidad de infiltración básica Ib (20-30 mm/h en Sandy Loam)

    @property
    def p_efectivo(self) -> Optional[float]:
        """Fracción de agotamiento p derivada del sustrato cuando se midió theta_estres:
        p = (theta_FC - theta_estres) / (theta_FC - theta_WP).
        """
        if self.theta_estres_pct is None:
            return None
        denom = self.theta_fc_pct - self.theta_wp_pct
        if denom <= 0.0:
            return None
        return (self.theta_fc_pct - self.theta_estres_pct) / denom

    @property
    def theta_asfixia_pct(self) -> float:
        """Humedad volumétrica a partir de la cual el aire libre cae bajo el mínimo admisible."""
        return self.porosidad_total_pct - self.capacidad_aire_min_pct


# Instancia certificada por Saxton & Rawls (USDA, 2006) y FAO-56 para Suelo Franco-Arenoso (Sandy Loam)
SUELO_FRANCO_ARENOSO = PerfilSustrato(
    nombre="Suelo Franco-Arenoso (Sandy Loam)",
    mezcla="Franco-Arenoso natural (Saxton & Rawls, USDA 2006 / FAO-56)",
    altura_m=0.20,
    theta_fc_pct=18.0,        # Capacidad de Campo a -33 kPa (0.18 m³/m³)
    theta_wp_pct=8.0,         # Punto de Marchitamiento Permanente a -1500 kPa (0.08 m³/m³)
    porosidad_total_pct=45.0,
    theta_estres_pct=15.0,    # Umbral F05 para p = 0.30 -> 15.0%
    capacidad_aire_min_pct=5.0,
    t_equilibrio_min=20.0,    # Pausas más largas dictadas por Ib = 20-30 mm/h
    densidad_aparente_rb=1.45,
    velocidad_infiltracion_ib_mm_h=25.0,
)


def zona_desde_sustrato(base: ZonaCultivo, s: PerfilSustrato) -> ZonaCultivo:
    """Reemplaza en la ZonaCultivo los parámetros físicos que dependen del sustrato medido."""
    p_nuevo = s.p_efectivo if s.p_efectivo is not None else base.p
    theta_umbral_nuevo = 100.0 * (
        (s.theta_fc_pct / 100.0) - p_nuevo * ((s.theta_fc_pct - s.theta_wp_pct) / 100.0)
    )
    return base.clonar(
        theta_fc=s.theta_fc_pct / 100.0,
        theta_wp=s.theta_wp_pct / 100.0,
        zr_m=s.altura_m,
        p=p_nuevo,
        theta_sat_pct=s.theta_asfixia_pct,
        humedad_critica_hc=theta_umbral_nuevo,
        banda_optima_hmin=theta_umbral_nuevo,
        banda_optima_hmax=s.theta_asfixia_pct,
        velocidad_infiltracion_ib_mm_h=s.velocidad_infiltracion_ib_mm_h,
    )


def estado_suelo_relativo(zona: ZonaCultivo, theta_pct: float) -> str:
    """Bandas expresadas en agotamiento relativo (Dr vs RAW y TAW), válidas para cualquier sustrato.

    - MUY_MALO_SATURACION : theta > theta_sat_pct
    - MUY_BUENO           : Dr <= 0.70 * RAW
    - BUENO               : Dr < RAW
    - ESTANDAR_UMBRAL     : RAW <= Dr <= 1.20 * RAW
    - MALO                : Dr < 0.75 * TAW
    - MUY_MALO_SEQUIA     : Dr >= 0.75 * TAW
    """
    dr = round(zona.dr_mm(theta_pct), 6)
    raw = round(zona.raw_mm, 6)
    taw = round(zona.taw_mm, 6)
    if float(theta_pct) > zona.theta_sat_pct:
        return "MUY_MALO_SATURACION"
    if dr <= 0.70 * raw:
        return "MUY_BUENO"
    if dr < raw:
        return "BUENO"
    if dr <= 1.20 * raw:
        return "ESTANDAR_UMBRAL"
    if dr < 0.75 * taw:
        return "MALO"
    return "MUY_MALO_SEQUIA"

