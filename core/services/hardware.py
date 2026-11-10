"""hardware.py
Capa de abstracción física y mitigaciones de hardware real:
1. Autocalentamiento del AHT21 junto al ENS160 (C03, C11).
2. Nuevo rango de iluminancia y separación día/noche con VEML7700 (C12, C13).
3. Bandas térmicas diurnas/nocturnas del Pimentón - Capsicum annuum (C18).
4. Retardo de cebado (t0), caída de tensión (Bomba R385 + L298N) y guarda de ruido ADC (C07, C09, C10, C15).
5. Validación de plausibilidad física para sonda de suelo única (C02, C16, C21).
"""
from __future__ import annotations

import math
from typing import Sequence
import numpy as np

try:
    from agro_formulas import ZonaCultivo, es_kpa
except ImportError:
    from core.services.agro_formulas import ZonaCultivo, es_kpa


# --- AHT21 junto al ENS160 (C03, C11) ---
def estimar_offset_t(t_aht: list[float], t_ref: list[float]) -> float:
    """C11: Estima el sesgo térmico por autocalentamiento mediante la mediana frente a termómetro patrón."""
    return float(np.median(np.asarray(t_aht, float) - np.asarray(t_ref, float)))


def corregir_aht21(t_leida: float, hr_leida: float, offset_t: float) -> tuple[float, float, float]:
    """C03: Corrige temperatura y recalcula HR y VPD conservando la presión real de vapor (ea)."""
    ea = es_kpa(t_leida) * hr_leida / 100
    t_real = t_leida - offset_t
    hr_real = min(100.0, 100 * ea / es_kpa(t_real))
    return t_real, hr_real, es_kpa(t_real) - ea


# --- VEML7700 (C12, C13) ---
LUX_MAX_VEML = 120000.0


def luz_valida(lux: float) -> bool:
    """C12: Valida que la lectura del VEML7700 esté en [0, 120 000] lx."""
    return 0.0 <= lux <= LUX_MAX_VEML


def es_dia(lux: float, umbral_lx: float = 100.0) -> bool:
    """C18: Separa lógicamente el régimen diurno del nocturno según iluminancia incidente."""
    return lux >= umbral_lx


# --- Pimentón (Capsicum annuum) (C18) ---
TEMP_PIMENTON = {
    "DIA": (18.0, 27.0, 32.0, 35.0),
    "NOCHE": (15.0, 18.0, 24.0, 27.0),
}


def estado_temp_pimenton(t_c: float, lux: float) -> str:
    """C18: Clasifica el estado térmico del Pimentón diferenciando banda diurna y nocturna."""
    lo, hi, alerta, critica = TEMP_PIMENTON["DIA" if es_dia(lux) else "NOCHE"]
    if t_c > critica:
        return "CRITICA"
    if t_c > alerta:
        return "ALERTA"
    if t_c > hi:
        return "CALIDA"
    return "OPTIMA" if t_c >= lo else "FRESCA"


# --- Bomba R385 + L298N (C07, C09, C10, C15) ---
def ajustar_bomba(tiempos_s: list[float], volumenes_ml: list[float]) -> tuple[float, float]:
    """C09, C10: Obtiene por regresión lineal el caudal real Q (mL/s) y el retardo de cebado t0 (s)."""
    q, v0 = np.polyfit(np.asarray(tiempos_s, float), np.asarray(volumenes_ml, float), 1)
    return float(q), float(-v0 / q)


def volumen_pulso_ml(t_s: float, q_ml_s: float, t0_s: float) -> float:
    """C07: Calcula el volumen efectivo entregado en un pulso descontando el retardo de arranque t0."""
    return max(0.0, q_ml_s * (t_s - t0_s))


def pulsos_con_arranque(zona: ZonaCultivo, v_ml: float, q_ml_s: float, t0_s: float) -> list[float]:
    """C07: Fracciona el volumen bruto requerido compensando el tiempo muerto de cebado t0 en cada pulso."""
    if v_ml <= 0.0:
        return []
    util_max = max(zona.t_max_s - t0_s, 0.1)
    n = max(1, math.ceil(v_ml / (q_ml_s * util_max)))
    t = v_ml / n / q_ml_s + t0_s
    return [round(min(zona.t_max_s, max(zona.t_min_s, t)), 1)] * n


def lectura_suelo_permitida(bomba_activa: bool, s_desde_apagado: float, guarda_s: float = 10.0) -> bool:
    """C15: Bloquea lecturas del ADC mientras opera la bomba y durante la ventana de guarda posterior."""
    return (not bomba_activa) and s_desde_apagado >= guarda_s


# --- Sonda de suelo única (C02, C16, C21) ---
def mediana_muestras_adc(muestras: Sequence[float]) -> float:
    """C02: Obtiene la lectura representativa a partir de la mediana de ráfaga (ej. 16 muestras ADC)."""
    return float(np.median(np.asarray(muestras, float)))


def calidad_sonda_unica(
    theta: float,
    theta_prev: float | None,
    riego_reciente: bool,
    hist_12h: list[float],
    dr_med: float,
    dr_bal: float | None,
    raw_mm: float,
    etc_mm_dia: float,
) -> str:
    """C16, C21: Evalúa la plausibilidad física de una única sonda capacitiva de humedad de suelo.

    Reglas:
    1. Salto > 5 puntos % entre lecturas consecutivas sin riego reciente -> 'INVALIDA'.
    2. Lectura congelada en ventana de 12 h (>= 48 muestras a 15 min) con ETc > 1 mm/d -> 'ADVERTENCIA'.
    3. Divergencia entre agotamiento medido (Dr) y balance teórico (F09) > 0.5 * RAW -> 'ADVERTENCIA'.
    """
    if theta_prev is not None and not riego_reciente and abs(theta - theta_prev) > 5.0:
        return "INVALIDA"
    if len(hist_12h) >= 48 and etc_mm_dia > 1.0 and (max(hist_12h) - min(hist_12h)) < 0.05:
        return "ADVERTENCIA"
    if dr_bal is not None and abs(dr_med - dr_bal) > 0.5 * raw_mm:
        return "ADVERTENCIA"
    return "OK"

