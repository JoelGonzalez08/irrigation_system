"""Módulo de Fórmulas Agrometeorológicas, Psicrometría y Balance Hídrico (F01 a F34 / D1 a D20).

Implementa rigurosamente el catálogo matemático del documento de especificación
"Variables y fórmulas para riego IOT.md" (FAO-56, Tetens, Hargreaves-Samani y
dosificación hidráulica fraccionada para contenedores bajo cubierta en Cartagena).
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple, TYPE_CHECKING
import numpy as np

if TYPE_CHECKING:
    from .zona_cultivo import ZonaCultivo

# =============================================================================
# 2.1 CONSTANTES DEL SISTEMA (FIJAS)
# =============================================================================
G_SC: float = 0.0820                        # Constante solar [MJ m^-2 min^-1]
INV_LAMBDA: float = 0.408                   # Conversión 1/lambda de MJ m^-2 a mm [mm MJ^-1 m^2]
LAT_CARTAGENA_DEG: float = 10.39            # Latitud de Cartagena de Indias [grados N]
LAT_CARTAGENA: float = math.radians(10.39)  # Latitud en radianes [~0.18134 rad]

# Constantes de Hargreaves-Samani (ET0)
HARGREAVES_COEF: float = 0.0023
HARGREAVES_OFFSET_T: float = 17.8
HARGREAVES_EXP: float = 0.5

# Constantes de Tetens (Presión de vapor y VPD)
TETENS_E0_KPA: float = 0.6108
TETENS_A: float = 17.27
TETENS_B_C: float = 237.3

# Conversión geométrica y límites de hardware (VEML7700 / AHT21 / ADC)
FACTOR_LAMINA_MM_M: float = 1000.0
ADC_MIN_VALIDO: float = 800.0
ADC_MAX_VALIDO: float = 3800.0
ADC_RESOLUCION_MAX: int = 4095
BH1750_MAX_LUX: float = 65535.0
BH1750_SATURACION_DEFECTO_LUX: float = 54612.0
LUX_MAX_VEML7700: float = 120000.0
LUX_SATURACION_VEML7700: float = 120000.0

RANGOS_PLAUSIBLES: dict[str, Tuple[float, float]] = {
    "humedad_suelo_cruda": (ADC_MIN_VALIDO, ADC_MAX_VALIDO),
    "humedad_suelo": (0.0, 100.0),
    "temperatura_aire": (10.0, 50.0),
    "temperatura_sht": (-10.0, 60.0),
    "temperatura": (-40.0, 80.0),
    "humedad_aire": (5.0, 100.0),
    "luminosidad": (0.0, 120000.0),
}


# =============================================================================
# 1 & 5.4 FILTROS DE VALIDACIÓN DETERMINISTA DE SENSORES
# =============================================================================
def es_valida(tipo_variable: str, valor: float) -> bool:
    """Valida deterministamente si una lectura cruda cae dentro del rango físico permitido (Tabla 1, 5.4 y C12/C22)."""
    if valor is None or math.isnan(valor):
        return False

    t = tipo_variable.lower().strip()
    if t in RANGOS_PLAUSIBLES:
        lo, hi = RANGOS_PLAUSIBLES[t]
        return lo <= valor <= hi
    if t in ("adc", "r1", "r2"):
        lo, hi = RANGOS_PLAUSIBLES["humedad_suelo_cruda"]
        return lo <= valor <= hi
    if t in ("sht_temperatura",):
        lo, hi = RANGOS_PLAUSIBLES["temperatura_sht"]
        return lo <= valor <= hi
    if t in ("humedad_ambiente", "hr"):
        lo, hi = RANGOS_PLAUSIBLES["humedad_aire"]
        return lo <= valor <= hi
    if t in ("luz", "ev", "veml7700", "bh1750"):
        lo, hi = RANGOS_PLAUSIBLES["luminosidad"]
        return lo <= valor <= hi
    return True


def luminosidad_saturada(lx: float) -> bool:
    """C13 / C22: Indica si el sensor de luz (VEML7700) alcanzó el tope de saturación (>= 120 000 lx)."""
    return lx >= 120000.0


# =============================================================================
# 2.1 HUMEDAD Y BALANCE DEL SUSTRATO (F01 a F09 / D1 a D7)
# =============================================================================
def ajustar_curva_gravimetrica(
    cuentas_adc: Sequence[float],
    theta_grav_pct: Sequence[float],
    densidad_aparente_rb: float = 1.0
) -> Tuple[float, float]:
    """F01 (Calibración). Calcula los coeficientes (a, b) por mínimos cuadrados sobre pares (R, theta_grav)."""
    r_arr = np.asarray(cuentas_adc, dtype=float)
    th_arr = np.asarray(theta_grav_pct, dtype=float) * float(densidad_aparente_rb)
    if len(r_arr) < 2 or len(r_arr) != len(th_arr):
        raise ValueError("Se requieren al menos 2 pares (R, theta) de igual longitud para calibrar F01.")
    a, b = np.polyfit(r_arr, th_arr, 1)
    return float(a), float(b)


def adc_a_theta(
    r_adc: float,
    coef_cal: Tuple[float, float] = (-0.054054054, 172.972973)
) -> float:
    """F01 / D1 (Calibración gravimétrica). Convierte cuentas ADC en humedad volumétrica (%)."""
    c0, c1 = float(coef_cal[0]), float(coef_cal[1])
    if c0 > 100.0 and c1 > 100.0 and c0 > c1:
        denom = c0 - c1
        val = 100.0 * (c0 - float(r_adc)) / denom
    else:
        val = c0 * float(r_adc) + c1
    return float(min(100.0, max(0.0, val)))


def coherencia_sondas(
    theta1_pct: float,
    theta2_pct: float,
    umbral_adv_pct: float = 5.0,
    umbral_inv_pct: float = 12.0
) -> str:
    """F02 / D3 / Sección 5.4. Evalúa la divergencia entre las dos sondas de humedad de la maceta."""
    dif = abs(float(theta1_pct) - float(theta2_pct))
    if dif <= umbral_adv_pct:
        return "OK"
    if dif <= umbral_inv_pct:
        return "ADVERTENCIA"
    return "INVALIDA"


def humedad_representativa(theta1_pct: float, theta2_pct: float) -> Tuple[float, float, str]:
    """F02 / D2 & D3. Calcula la humedad representativa theta = (theta1 + theta2)/2, Delta_theta y calidad."""
    th = (float(theta1_pct) + float(theta2_pct)) / 2.0
    dif = abs(float(theta1_pct) - float(theta2_pct))
    cal = coherencia_sondas(theta1_pct, theta2_pct)
    return th, dif, cal


def calcular_taw_mm(theta_fc: float, theta_wp: float, zr_m: float) -> float:
    """F03 / D5 (Agua Total Disponible). TAW = 1000 * (theta_FC - theta_WP) * Zr [mm]."""
    fc = theta_fc / 100.0 if theta_fc > 1.0 else theta_fc
    wp = theta_wp / 100.0 if theta_wp > 1.0 else theta_wp
    return max(0.0, FACTOR_LAMINA_MM_M * (fc - wp) * float(zr_m))


def calcular_raw_mm(p: float, taw_mm: float) -> float:
    """F04 / D6 (Agua Fácilmente Aprovechable). RAW = p * TAW [mm]."""
    return max(0.0, float(p) * float(taw_mm))


def calcular_theta_umbral_pct(theta_fc: float, theta_wp: float, p: float) -> float:
    """F05 / D7 (Umbral fijo de riego Nivel 2). theta_umbral = 100 * [theta_FC - p * (theta_FC - theta_WP)] [%]."""
    fc = theta_fc / 100.0 if theta_fc > 1.0 else theta_fc
    wp = theta_wp / 100.0 if theta_wp > 1.0 else theta_wp
    return 100.0 * (fc - float(p) * (fc - wp))


def p_ajustado(p_tabla: float, etc_mm_dia: float) -> float:
    """F06 (Fracción de agotamiento ajustada, opcional). p' = clip(p_tabla + 0.04 * (5 - ETc), 0.1, 0.8)."""
    return min(0.8, max(0.1, float(p_tabla) + 0.04 * (5.0 - float(etc_mm_dia))))


def calcular_dr_mm(theta_pct: float, theta_fc: float, zr_m: float, taw_mm: float) -> float:
    """F07 / D4 (Agotamiento medido en la raíz). Dr = clip(1000 * (theta_FC - theta/100) * Zr, 0, TAW) [mm]."""
    fc = theta_fc / 100.0 if theta_fc > 1.0 else theta_fc
    dr = FACTOR_LAMINA_MM_M * (fc - (float(theta_pct) / 100.0)) * float(zr_m)
    return float(min(float(taw_mm), max(0.0, dr)))


def calcular_indice_agotamiento_ia(dr_mm: float, raw_mm: float) -> float:
    """F08 (Agotamiento relativo). IA = Dr / RAW [adim.]."""
    if raw_mm <= 0.0:
        return 0.0
    return float(dr_mm) / float(raw_mm)


def balance_diario_respaldo_mm(dr_prev_mm: float, etc_dia_mm: float, riego_neto_mm: float, taw_mm: float) -> float:
    """F09 (Balance diario de respaldo si las sondas fallan). Dr,i = clip(Dr,i-1 + ETc,i - I,i, 0, TAW) [mm]."""
    nuevo_dr = float(dr_prev_mm) + float(etc_dia_mm) - float(riego_neto_mm)
    return float(min(float(taw_mm), max(0.0, nuevo_dr)))


# =============================================================================
# 2.2 MICROCLIMA Y PSICROMETRÍA LOCAL (F10 a F12 / D8 y D9)
# =============================================================================
def presion_saturacion_es_kpa(t_c: float) -> float:
    """F10 / D8 (Presión de vapor de saturación de Tetens). es = 0.6108 * exp(17.27 * T / (T + 237.3)) [kPa]."""
    return TETENS_E0_KPA * math.exp((TETENS_A * float(t_c)) / (float(t_c) + TETENS_B_C))


# Alias corto utilizado por el módulo de abstracción física (hardware.py)
es_kpa = presion_saturacion_es_kpa


def presion_actual_ea_kpa(t_c: float, hr_pct: float) -> float:
    """F11 (Presión real de vapor). ea = es * (HR / 100) [kPa]."""
    es = presion_saturacion_es_kpa(t_c)
    hr_clamped = min(100.0, max(0.0, float(hr_pct)))
    return es * (hr_clamped / 100.0)


def vpd_kpa(t_c: float, hr_pct: float) -> float:
    """F12 / D9 (Déficit de Presión de Vapor). VPD = es - ea = es * (1 - HR/100) [kPa]."""
    es = presion_saturacion_es_kpa(t_c)
    hr_clamped = min(100.0, max(0.0, float(hr_pct)))
    return max(0.0, es * (1.0 - hr_clamped / 100.0))


def estado_vpd(vpd_val: float, banda_optima: Tuple[float, float] = (0.80, 1.20)) -> str:
    """Clasificación general de VPD (Sección 5.2) cuando no se desglosa por etapa fenológica."""
    lo, hi = banda_optima
    if vpd_val < 0.40 or vpd_val > 2.20:
        return "MUY_MALO"
    if 0.40 <= vpd_val < lo:
        return "ESTANDAR_HUMEDO"
    if lo <= vpd_val <= hi:
        return "MUY_BUENO"
    if hi < vpd_val <= 1.45:
        return "BUENO"
    if 1.45 < vpd_val <= 1.60:
        return "ESTANDAR_SECO"
    return "MALO"


# =============================================================================
# 2.3 ASTRONOMÍA Y EVAPOTRANSPIRACIÓN FAO-56 (F13 a F20 / D11 a D14)
# =============================================================================
def distancia_relativa_dr(j: int) -> float:
    """F13 (Distancia relativa inversa Tierra-Sol). dr = 1 + 0.033 * cos(2*pi*J / 365)."""
    return 1.0 + 0.033 * math.cos((2.0 * math.pi * int(j)) / 365.0)


def declinacion_solar_delta(j: int) -> float:
    """F14 (Declinación solar). delta = 0.409 * sin(2*pi*J / 365 - 1.39) [rad]."""
    return 0.409 * math.sin(((2.0 * math.pi * int(j)) / 365.0) - 1.39)


def angulo_horario_puesta_ws(lat_rad: float, delta_rad: float) -> float:
    """F15 (Ángulo horario a la puesta del sol). ws = arccos(-tan(phi) * tan(delta)) [rad]."""
    arg = -math.tan(float(lat_rad)) * math.tan(float(delta_rad))
    arg_clamped = min(1.0, max(-1.0, arg))
    return math.acos(arg_clamped)


def horas_luz_n(lat_rad: float, j: int) -> float:
    """F16 (Fotoperíodo astronómico). N = 24 * ws / pi [horas]."""
    delta = declinacion_solar_delta(j)
    ws = angulo_horario_puesta_ws(lat_rad, delta)
    return (24.0 * ws) / math.pi


def ra_mj_m2_dia(lat_rad: float, j: int) -> float:
    """F17a / D12 (Radiación extraterrestre en MJ m^-2 d^-1)."""
    dr = distancia_relativa_dr(j)
    delta = declinacion_solar_delta(j)
    ws = angulo_horario_puesta_ws(lat_rad, delta)
    termino_angular = (
        ws * math.sin(lat_rad) * math.sin(delta)
        + math.cos(lat_rad) * math.cos(delta) * math.sin(ws)
    )
    return (1440.0 / math.pi) * G_SC * dr * max(0.0, termino_angular)


def ra_mm(lat_rad: float, j: int) -> float:
    """F17b / D12 (Radiación extraterrestre convertida a lámina equivalente en mm/día).

    REGLA DIMENSIONAL OBLIGATORIA: Ra_mm = 0.408 * Ra_MJ.
    """
    return INV_LAMBDA * ra_mj_m2_dia(lat_rad, j)


def et0_hargreaves(
    tmax_c: float,
    tmin_c: float,
    ra_mm_dia: float,
    k_cubierta: float = 1.0
) -> float:
    """F18 / D13 (Evapotranspiración de referencia por Hargreaves-Samani) [mm/d]."""
    tmed = (float(tmax_c) + float(tmin_c)) / 2.0
    amplitud_termica = max(0.0, float(tmax_c) - float(tmin_c))
    return (
        float(k_cubierta)
        * HARGREAVES_COEF
        * (tmed + HARGREAVES_OFFSET_T)
        * (amplitud_termica ** HARGREAVES_EXP)
        * float(ra_mm_dia)
    )


def kc_etapa(kc_ini: float, kc_fin: float, avance: float = 0.0) -> float:
    """F19 (Coeficiente de cultivo interpolado en la etapa). Kc = Kc_ini + a * (Kc_fin - Kc_ini)."""
    a = min(1.0, max(0.0, float(avance)))
    return float(kc_ini) + a * (float(kc_fin) - float(kc_ini))


def etc_cultivo(kc: float, et0_mm_dia: float) -> float:
    """F20 / D14 (Evapotranspiración del cultivo). ETc = Kc * ET0 [mm/d]."""
    return max(0.0, float(kc) * float(et0_mm_dia))


# =============================================================================
# 2.4 TASA DE SECADO Y PREDICCIÓN (F21 a F27 / D15 a D19)
# =============================================================================
def tasa_secado_media_pct_h(etc_mm_dia: float, zr_m: float) -> float:
    """F21 / D15 (Tasa teórica media de secado). r_media = (ETc / (Zr * 1000)) * (100 / 24) [%/h]."""
    if zr_m <= 0.0:
        return 0.0
    return (float(etc_mm_dia) / (float(zr_m) * FACTOR_LAMINA_MM_M)) * (100.0 / 24.0)


def fraccion_horaria(hora_solar: float, lat_rad: float = LAT_CARTAGENA, j: int = 297) -> float:
    """F22a (Perfil senoidal diurno f(h))."""
    n_horas = horas_luz_n(lat_rad, j)
    if n_horas <= 0.0:
        return 0.0
    h_amanecer = 12.0 - (n_horas / 2.0)
    h_ocaso = 12.0 + (n_horas / 2.0)
    if hora_solar <= h_amanecer or hora_solar >= h_ocaso:
        return 0.0
    fase = (math.pi * (float(hora_solar) - h_amanecer)) / n_horas
    return max(0.0, (math.pi / (2.0 * n_horas)) * math.sin(fase))


def tasa_secado_pct_h(
    etc_mm_dia: float,
    zr_m: float,
    hora_del_dia: float,
    lat_rad: float = LAT_CARTAGENA,
    j: int = 297
) -> float:
    """F22b / D16 (Tasa teórica horaria de secado). r_h = (ETc / (Zr * 1000)) * 100 * f(h) [%/h]."""
    if zr_m <= 0.0:
        return 0.0
    fh = fraccion_horaria(hora_del_dia, lat_rad, j)
    return (float(etc_mm_dia) / (float(zr_m) * FACTOR_LAMINA_MM_M)) * 100.0 * fh


def calcular_tiempo_al_umbral_h(
    theta_pct: float,
    theta_umbral_pct: float,
    r_uso_pct_h: float
) -> Optional[float]:
    """F26 / D19 (Tiempo al umbral en horas)."""
    if float(theta_pct) <= float(theta_umbral_pct):
        return 0.0
    if r_uso_pct_h is None or float(r_uso_pct_h) <= 0.01:
        return None
    return (float(theta_pct) - float(theta_umbral_pct)) / float(r_uso_pct_h)


# =============================================================================
# 2.5 DOSIFICACIÓN HIDRÁULICA Y FRACCIONAMIENTO (F28 a F30 / D20)
# =============================================================================
def calcular_volumen_reposicion_ml(
    dr_mm: float,
    area_m2: float = 0.07,
    eta: float = 0.90
) -> Tuple[float, float]:
    """F28 / D20 (Volumen de reposición bruto y neto en mL).

    REGLA DIMENSIONAL OBLIGATORIA:
    Dr [mm] * Area [m²] arroja Litros; se multiplica por 1000 para obtener mililitros (mL).
    Retorna (volumen_bruto_ml, volumen_neto_ml).
    """
    if dr_mm <= 0.0:
        return 0.0, 0.0
    v_neto_ml = float(dr_mm) * float(area_m2) * 1000.0
    v_bruto_ml = v_neto_ml / float(eta) if eta > 0.0 else v_neto_ml
    return v_bruto_ml, v_neto_ml


def calcular_pulsos_riego(
    volumen_ml: float,
    q_ml_s: float = 20.0,
    t_min_s: float = 5.0,
    t_max_s: float = 15.0
) -> List[float]:
    """F29 / D20 (Fraccionamiento hidráulico de pulsos)."""
    if volumen_ml <= 0.0 or q_ml_s <= 0.0 or t_max_s <= 0.0:
        return []
    vol_max_por_pulso = float(q_ml_s) * float(t_max_s)
    n_pulsos = max(1, int(math.ceil(float(volumen_ml) / vol_max_por_pulso)))
    duracion_por_pulso = float(volumen_ml) / (n_pulsos * float(q_ml_s))
    duracion_acotada = round(min(float(t_max_s), max(float(t_min_s), duracion_por_pulso)), 2)
    return [duracion_acotada for _ in range(n_pulsos)]


# =============================================================================
# 2.6 INDICADORES DE MONITOREO (F31 a F33)
# =============================================================================
def calcular_indicador_estabilidad_f31(
    lecturas_theta_pct: Sequence[float],
    theta_umbral_pct: float,
    theta_fc_pct: float = 35.0
) -> float:
    """F31 (Estabilidad hídrica E). E = 100 * T_[theta_umbral, theta_FC] / T_total [%]."""
    arr = np.asarray(lecturas_theta_pct, dtype=float)
    if len(arr) == 0:
        return 100.0
    fc_pct = theta_fc_pct * 100.0 if theta_fc_pct <= 1.0 else theta_fc_pct
    en_banda = np.logical_and(arr >= float(theta_umbral_pct), arr <= fc_pct)
    return round(float(np.sum(en_banda) / len(arr)) * 100.0, 2)


def calcular_horas_estres_f32(
    valores: Sequence[float],
    umbral: float,
    paso_horas: float = 10.0 / 60.0,
    modo: str = "hidrico"
) -> float:
    """F32 (Horas de estrés hídrico o atmosférico)."""
    arr = np.asarray(valores, dtype=float)
    if len(arr) == 0:
        return 0.0
    if modo == "hidrico":
        en_estres = arr < float(umbral)
    else:
        en_estres = arr > float(umbral)
    return round(float(np.sum(en_estres)) * float(paso_horas), 3)


def calcular_ahorro_agua_f33(v_ref_ml: float, v_est_ml: float) -> float:
    """F33 (Ahorro relativo de agua A). A = ((V_ref - V_est) / V_ref) * 100 [%]."""
    if v_ref_ml <= 0.0:
        return 0.0
    return round(((float(v_ref_ml) - float(v_est_ml)) / float(v_ref_ml)) * 100.0, 2)

