"""monitoreo.py
Parámetros, umbrales, intervalos estandarizados y pipeline secuencial de variables derivadas (D1 a D20).
Depende de core.services.agro_formulas y core.models.zona_cultivo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional, Sequence, Tuple
import numpy as np

from core.models.zona_cultivo import AJI, ALBAHACA, PIMENTON, ZonaCultivo, normalizar_especie
from core.services.agro_formulas import (
    LAT_CARTAGENA,
    adc_a_theta,
    calcular_tiempo_al_umbral_h,
    coherencia_sondas,
    es_valida,
    estado_vpd,
    et0_hargreaves,
    etc_cultivo,
    luminosidad_saturada,
    ra_mm,
    tasa_secado_media_pct_h,
    tasa_secado_pct_h,
    vpd_kpa,
)
from core.services.hardware import (
    calidad_sonda_unica,
    corregir_aht21,
    estado_temp_pimenton,
    lectura_suelo_permitida,
    pulsos_con_arranque,
)

# =============================================================================
# 2.3 y 4 PARÁMETROS, COEFICIENTES E INTERVALOS DE MUESTREO Y EJECUCIÓN
# =============================================================================
KC_ETAPAS: Dict[str, Dict[str, float]] = {
    "Capsicum": {"ini": 0.60, "mid": 1.05, "end": 0.90},                   # FAO-56 Tabla 12
    "Ocimum": {"crecimiento": 0.45, "madurez": 0.59, "senescencia": 0.42},  # Daza-Torres et al. 2017
}

INTERVALOS: Dict[str, Any] = {  # segundos, salvo indicación
    "suelo_normal_s": 900,      # 15 min: el suelo cambia ~0.02 % en 15 min (< 1 cuenta ADC)
    "suelo_rafaga_s": 90,       # 1 a 2 min durante delta_min (20 min) tras un riego
    "aire_luz_s": 600,          # 10 min (5 a 10 min permitido)
    "ciclo_evaluacion_s": 600,  # 10 min: alinea todas las series en el remuestreo de Pandas
    "ventana_tendencia_h": 6,   # 6 h de datos para estimar pendiente por mínimos cuadrados
    "recalculo_et_diaria": "1 vez al dia, al cierre del dia local (ventana 24 h)",
    "recalibracion_sonda": "mensual o ante deriva",
}

UMBRALES_TEMPERATURA: Dict[str, Dict[str, Any]] = {  # grados C, bajo cubierta (Sección 5.3)
    "Capsicum": {"optimo": (24.0, 30.0), "alerta": 35.0, "critico": 38.0},
    "Ocimum": {"optimo": (24.0, 30.0), "alerta": 33.0, "critico": 38.0},
}


# =============================================================================
# 5.3 CLASIFICACIÓN GENERAL DE ESTADOS DE AIRE (INDEPENDIENTES DE VPD)
# =============================================================================
def estado_temperatura(t_c: float, especie: str) -> str:
    """Clasifica la alarma térmica del aire bajo cubierta por especie (Sección 5.3)."""
    esp = normalizar_especie(especie)
    u = UMBRALES_TEMPERATURA.get(esp, UMBRALES_TEMPERATURA["Capsicum"])
    lo, hi = u["optimo"]
    if t_c > u["critico"]:
        return "CRITICA"
    if t_c > u["alerta"]:
        return "ALERTA"
    if t_c > hi:
        return "CALIDA"
    if t_c >= lo:
        return "OPTIMA"
    return "FRESCA"


def estado_hr(hr: float) -> str:
    """Clasifica el estado de la humedad relativa del aire (Sección 4.4 y 5.3)."""
    if hr > 90.0 or hr < 40.0:
        return "MUY_MALO"
    if 65.0 <= hr <= 80.0:
        return "MUY_BUENO"
    if 58.0 <= hr < 65.0:
        return "BUENO"
    if (50.0 <= hr < 58.0) or (80.0 < hr <= 88.0):
        return "ESTANDAR"
    return "MALO"  # 40 <= hr < 50 o 88 < hr <= 90


# =============================================================================
# 3 (D17 / F23) TENDENCIA OBSERVADA POR MÍNIMOS CUADRADOS
# =============================================================================
def pendiente_secado(
    t_horas: Sequence[float],
    theta_pct: Sequence[float]
) -> Tuple[Optional[float], Optional[float]]:
    """F23 / D17. Mínimos cuadrados ordinarios en ventana de 6 h sin riegos.

    Devuelve (r_obs en %/h positivo para secado, R²). Requiere al menos 6 muestras.
    """
    t = np.asarray(t_horas, dtype=float)
    y = np.asarray(theta_pct, dtype=float)
    if len(t) < 6 or len(t) != len(y):
        return None, None
    m, b = np.polyfit(t, y, 1)
    res = y - (m * t + b)
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - (float(np.sum(res ** 2)) / ss_tot) if ss_tot > 0.0 else 0.0
    return -float(m), float(r2)


# =============================================================================
# 0 y 3 PIPELINE SECUENCIAL DE VARIABLES DERIVADAS (D1 a D20)
# =============================================================================
def procesar_ciclo(
    zona: ZonaCultivo,
    kc: float,
    r1: float,
    r2: float | None,
    coef_cal: Tuple[float, float],
    t_c: float,
    hr: float,
    lux: float,
    tmax24: float,
    tmin24: float,
    fecha: datetime,
    min_desde_riego: float,
    serie_h: Optional[Sequence[float]] = None,
    serie_theta: Optional[Sequence[float]] = None,
    k_cubierta: float = 1.0,
    r_hat: Optional[float] = None
) -> Dict[str, Any]:
    """Ejecuta el orden estricto de procesamiento: Validación -> Derivadas (D1..D20) -> Estados -> Dosificación."""
    j = fecha.timetuple().tm_yday
    hora = fecha.hour + (fecha.minute / 60.0)

    # 1. Validación determinista de lecturas crudas (C23: segunda sonda opcional)
    ok_adc = es_valida("humedad_suelo_cruda", r1) and (r2 is None or es_valida("humedad_suelo_cruda", r2))
    ok_aire = es_valida("temperatura_aire", t_c) and es_valida("humedad_aire", hr)
    ok_lux = es_valida("luminosidad", lux)

    out: Dict[str, Any] = {
        "valida_suelo": ok_adc,
        "valida_aire": ok_aire,
        "valida_luz": ok_lux,
        "luz_saturada": luminosidad_saturada(lux),
        "temp": float(t_c),
        "hr": float(hr),
        "lux": float(lux),
    }

    if not ok_adc:
        out.update(calidad="INVALIDA", estado_suelo="SIN_DATO")
        return out

    # 2. Humedad volumétrica (D1, D2, D3 / F01, F02, C02, C23)
    th1 = adc_a_theta(r1, coef_cal)
    th2 = adc_a_theta(r2, coef_cal) if r2 is not None else th1
    calidad = coherencia_sondas(th1, th2) if r2 is not None else "OK"
    theta = (th1 + th2) / 2
    out.update(
        theta1=th1,
        theta2=th2,
        dif_sondas=abs(th1 - th2),
        calidad=calidad,
        theta=theta,
        min_desde_riego=float(min_desde_riego),
    )

    # 3. Balance hídrico medido en el sustrato (D4, D5, D6, D7 / F03..F07)
    out.update(
        dr_mm=zona.dr_mm(theta),
        theta_umbral=zona.theta_umbral_pct,
        taw_mm=zona.taw_mm,
        raw_mm=zona.raw_mm,
        estado_suelo=zona.estado_suelo(theta),
    )

    # 4. Microclima y psicrometría local (D8, D9 / F10..F12, C18, C23)
    if ok_aire:
        vpd = vpd_kpa(t_c, hr)
        out.update(
            vpd=vpd,
            estado_vpd=estado_vpd(vpd, zona.vpd_optimo),
            estado_temp=(
                estado_temp_pimenton(t_c, lux)
                if zona.especie == "Capsicum"
                else estado_temperatura(t_c, zona.especie)
            ),
            estado_hr=estado_hr(hr),
        )

    # 5. Evapotranspiración FAO-56 y tasas teóricas (D11..D16 / F13..F22)
    ra = ra_mm(LAT_CARTAGENA, j)
    et0 = et0_hargreaves(tmax24, tmin24, ra, k_cubierta)
    etc = etc_cultivo(kc, et0)
    out.update(
        ra_mm=ra,
        et0=et0,
        kc=float(kc),
        etc=etc,
        tasa_media=tasa_secado_media_pct_h(etc, zona.zr_m),
        tasa_horaria=tasa_secado_pct_h(etc, zona.zr_m, hora, LAT_CARTAGENA, j),
    )

    # 6. Tendencia observada, selección de tasa y tiempo al umbral (D17, D18, D19 / F23, F25, F26)
    r_obs, r2 = (
        pendiente_secado(serie_h, serie_theta)
        if (serie_h is not None and serie_theta is not None)
        else (None, None)
    )
    out.update(r_obs=r_obs, r2_obs=r2)

    if r_hat is not None:
        r_uso, fuente = float(r_hat), "modelo_gb"
    elif r_obs is not None and r2 is not None and r2 >= 0.7:
        r_uso, fuente = float(r_obs), "observada"
    else:
        r_uso, fuente = float(out["tasa_media"]), "teorica_media"

    t_umbral = calcular_tiempo_al_umbral_h(theta, zona.theta_umbral_pct, r_uso)
    out.update(r_uso=r_uso, fuente_tasa=fuente, t_umbral_h=t_umbral)

    # 7. Dosificación y fraccionamiento por pulsos (D20 / F28, F29)
    v_bruto = zona.volumen_ml(out["dr_mm"])
    out.update(
        volumen_bruto_ml=v_bruto,
        volumen_neto_ml=zona.volumen_neto_ml(out["dr_mm"]),
        pulsos_s=zona.pulsos_s(v_bruto) if v_bruto > 0 else [],
    )
    return out


# =============================================================================
# 6 REGLAS DETERMINISTAS DE DECISIÓN (NIVEL 2 Y COMPUERTA NIVEL 3)
# =============================================================================
def decidir_nivel2(res: Dict[str, Any], zona: ZonaCultivo) -> str:
    """Evalúa de forma determinista la decisión del Nivel 2 (Sección 6).

    Posibles salidas:
    - 'SIN_DATO_VALIDO'
    - 'BLOQUEO_SATURACION'
    - 'REGAR'
    - 'ESPERAR_INFILTRACION'
    - 'NO_REGAR'
    """
    if res.get("calidad") == "INVALIDA":
        return "SIN_DATO_VALIDO"
    if res.get("estado_suelo") == "MUY_MALO_SATURACION" or res.get("theta", 0.0) > zona.theta_sat_pct:
        return "BLOQUEO_SATURACION"
    if res["theta"] <= zona.theta_umbral_pct:
        return "REGAR" if res["min_desde_riego"] >= zona.delta_min_min else "ESPERAR_INFILTRACION"
    return "NO_REGAR"


def invocar_agente_nivel3(res: Dict[str, Any], zona: ZonaCultivo) -> bool:
    """Compuerta determinista general para activar el Nivel 3 (Sección 6)."""
    if res.get("calidad") == "INVALIDA" or "vpd" not in res:
        return False
    if res["theta"] >= zona.lim_muy_bueno_pct or res["min_desde_riego"] < zona.delta_min_min:
        return False
    anomalia = res["vpd"] > 1.60 or res.get("estado_temp") in ("ALERTA", "CRITICA")
    cercano = (
        res.get("t_umbral_h") is not None
        and res["t_umbral_h"] < 4.0
        and res["vpd"] > 1.20
    )
    return res.get("estado_suelo") == "BUENO" and (cercano or anomalia)


def validar_propuesta_agente(
    duracion_s: float,
    min_desde_riego: float,
    theta: float,
    ids_citados: set,
    ids_recuperados: set,
    zona: ZonaCultivo
) -> Tuple[bool, str]:
    """Guardrail determinista sobre la propuesta del futuro agente Nivel 3 (Sección 6)."""
    if not ids_citados or not (ids_citados <= ids_recuperados):
        return False, "fragmentos_no_recuperados"
    if not (zona.t_min_s <= duracion_s <= zona.t_max_s):
        return False, "duracion_fuera_de_limites"
    if min_desde_riego < zona.delta_min_min:
        return False, "intervalo_minimo"
    lim_sup = getattr(zona, "lim_muy_bueno_pct", None)
    if lim_sup is None or (zona.h_max > 25.0 and lim_sup < 25.0):
        lim_sup = zona.h_max
    if theta >= lim_sup:
        return False, "humedad_ya_adecuada"
    return True, "ok"


# =============================================================================
# 7 ORQUESTACIÓN DEL CICLO PRINCIPAL CON MITIGACIONES DE HARDWARE (C25)
# =============================================================================
def ejecutar_ciclo_principal(
    r1: float,
    coef_cal: Tuple[float, float],
    t_leida: float,
    hr_leida: float,
    offset_t: float,
    lux: float,
    tmax24: float,
    tmin24: float,
    fecha: datetime,
    min_desde_riego: float,
    bomba_activa: bool = False,
    s_desde_apagado: float = 999.0,
    theta_prev: Optional[float] = None,
    riego_reciente: bool = False,
    hist_12h: Optional[list[float]] = None,
    dr_bal: Optional[float] = None,
    q_medido: float = 20.0,
    t0_medido: float = 0.0,
    zona: ZonaCultivo = PIMENTON,
    kc: Optional[float] = None,
    avance: float = 0.0,
    serie_h: Optional[Sequence[float]] = None,
    serie_theta: Optional[Sequence[float]] = None,
    k_cubierta: float = 1.0,
    r_hat: Optional[float] = None,
) -> Dict[str, Any]:
    """C25: Ejecuta el bucle principal en el orden estricto de mitigación de hardware:
    A. Evalúa lectura_suelo_permitida(bomba_activa, s_desde_apagado) para ignorar ruido eléctrico del motor en el ADC.
    B. Aplica corrección térmica AHT21 + ENS160: t_real, hr_real, _ = corregir_aht21(t_leida, hr_leida, offset_t).
    C. Ejecuta procesar_ciclo inyectando PIMENTON (o zona), t_real, hr_real y forzando r2=None.
    D. Sobrescribe res["calidad"] = calidad_sonda_unica(...) y construye el diagnóstico con diagnosticar(...).
    E. Calcula los tiempos del actuador compensando el retardo mecánico: pulsos = pulsos_con_arranque(...).
    """
    from core.services.etapas import diagnosticar, obtener_etapa, tasa_esperada_pct_h

    # A. Guarda de ruido eléctrico del motor en el ADC (C15)
    if not lectura_suelo_permitida(bomba_activa, s_desde_apagado):
        return {
            "permitida_suelo": False,
            "motivo_bloqueo": "RUIDO_BOMBA_ADC",
            "calidad": "INVALIDA",
            "estado_suelo": "SIN_DATO",
            "pulsos_s": [],
        }

    # B. Corrección térmica y psicrométrica del AHT21 frente al ENS160 (C03, C11)
    t_real, hr_real, _ = corregir_aht21(t_leida, hr_leida, offset_t)

    etapa_obj = obtener_etapa(zona.especie, zona.etapa_fenologica)
    kc_uso = float(kc) if kc is not None else etapa_obj.kc(avance)

    # C. Procesamiento del ciclo forzando sonda única (r2=None) (C02, C23, C25)
    res = procesar_ciclo(
        zona=zona,
        kc=kc_uso,
        r1=r1,
        r2=None,
        coef_cal=coef_cal,
        t_c=t_real,
        hr=hr_real,
        lux=lux,
        tmax24=tmax24,
        tmin24=tmin24,
        fecha=fecha,
        min_desde_riego=min_desde_riego,
        serie_h=serie_h,
        serie_theta=serie_theta,
        k_cubierta=k_cubierta,
        r_hat=r_hat,
    )
    res["permitida_suelo"] = True

    if not res.get("valida_suelo", False):
        res["diagnostico"] = diagnosticar(zona, etapa_obj, avance, res)
        res["pulsos_s"] = []
        return res

    if "etc" in res:
        j = fecha.timetuple().tm_yday
        h_fin = fecha.hour + (fecha.minute / 60.0)
        res["tasa_horaria_ventana"] = tasa_esperada_pct_h(res["etc"], zona.zr_m, h_fin - 6.0, h_fin, j)

    # D. Validación de plausibilidad física para sonda única y diagnóstico (C16, C21, C25)
    res["calidad"] = calidad_sonda_unica(
        theta=res["theta"],
        theta_prev=theta_prev,
        riego_reciente=riego_reciente,
        hist_12h=list(hist_12h) if hist_12h is not None else [],
        dr_med=res["dr_mm"],
        dr_bal=dr_bal,
        raw_mm=res["raw_mm"],
        etc_mm_dia=res["etc"],
    )
    paquete = diagnosticar(zona, etapa_obj, avance, res)
    res["diagnostico"] = paquete

    # E. Fraccionamiento de pulsos compensando el retardo mecánico de cebado t0 (C07, C09, C10, C25)
    pulsos = pulsos_con_arranque(zona, res["volumen_bruto_ml"], q_medido, t0_medido)
    res["pulsos_s"] = pulsos
    return res

