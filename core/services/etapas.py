"""etapas.py
Catálogo de etapas fenológicas, bandas multi-variable y construcción del contrato
cerrado de diagnóstico determinista (diagnosticar) para el futuro LLM.
Depende de core.services.agro_formulas y core.services.monitoreo.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from core.models.zona_cultivo import AJI, ALBAHACA, PIMENTON, ZonaCultivo, normalizar_especie
from core.services.agro_formulas import (
    LAT_CARTAGENA,
    fraccion_horaria,
    kc_etapa,
    p_ajustado,
)
from core.services.hardware import estado_temp_pimenton
from core.services.monitoreo import decidir_nivel2, estado_hr


@dataclass(frozen=True)
class Etapa:
    """Define los coeficientes Kc, bandas microclimáticas y horizonte predictivo de una etapa fenológica."""
    especie: str
    nombre: str
    kc_ini: float
    kc_fin: float
    # (limite_bajo_critico, optimo_min, optimo_max, bueno_hasta, malo_desde, muy_malo_desde) en kPa
    vpd: Tuple[float, float, float, float, float, float]
    # (optima_min, optima_max, alerta, critica) en grados C
    temp: Tuple[float, float, float, float]
    # banda indicativa (min, max) en lx
    lux: Tuple[float, float]
    # ventana predictiva H del Nivel 3 en horas
    horizonte_h: float

    def kc(self, avance: float = 0.0) -> float:
        """F19: Interpola linealmente Kc según el avance [0, 1] dentro de la etapa."""
        return kc_etapa(self.kc_ini, self.kc_fin, avance)


# Catálogo estandarizado de etapas fenológicas por especie (Secciones 3 y 4)
ETAPAS: Dict[Tuple[str, str], Etapa] = {
    ("Capsicum", "INICIAL"): Etapa(
        "Capsicum", "INICIAL", 0.60, 0.60,
        (0.30, 0.40, 0.80, 1.00, 1.20, 1.60),
        (24.0, 30.0, 33.0, 36.0),
        (8000.0, 25000.0),
        3.0,
    ),
    ("Capsicum", "DESARROLLO"): Etapa(
        "Capsicum", "DESARROLLO", 0.60, 1.05,
        (0.40, 0.80, 1.20, 1.45, 1.60, 2.20),
        (24.0, 30.0, 35.0, 38.0),
        (15000.0, 45000.0),
        4.0,
    ),
    ("Capsicum", "MEDIA"): Etapa(
        "Capsicum", "MEDIA", 1.05, 1.05,
        (0.40, 0.80, 1.40, 1.50, 1.60, 2.20),
        (24.0, 30.0, 33.0, 36.0),
        (15000.0, 45000.0),
        6.0,
    ),
    ("Capsicum", "FINAL"): Etapa(
        "Capsicum", "FINAL", 0.90, 0.90,
        (0.40, 0.80, 1.40, 1.50, 1.60, 2.20),
        (24.0, 30.0, 35.0, 38.0),
        (15000.0, 45000.0),
        4.0,
    ),
    ("Ocimum", "CRECIMIENTO"): Etapa(
        "Ocimum", "CRECIMIENTO", 0.45, 0.45,
        (0.30, 0.50, 1.00, 1.25, 1.45, 2.00),
        (22.0, 30.0, 33.0, 36.0),
        (8000.0, 25000.0),
        3.0,
    ),
    ("Ocimum", "MADUREZ"): Etapa(
        "Ocimum", "MADUREZ", 0.59, 0.59,
        (0.40, 0.60, 1.10, 1.30, 1.45, 2.00),
        (22.0, 30.0, 33.0, 38.0),
        (12000.0, 35000.0),
        4.0,
    ),
    ("Ocimum", "SENESCENCIA"): Etapa(
        "Ocimum", "SENESCENCIA", 0.42, 0.42,
        (0.40, 0.60, 1.10, 1.30, 1.45, 2.00),
        (22.0, 30.0, 33.0, 38.0),
        (12000.0, 35000.0),
        4.0,
    ),
}


def obtener_etapa(especie: str, nombre_etapa: str) -> Etapa:
    """Recupera la configuración de Etapa normalizando especie y nombre."""
    esp = normalizar_especie(especie)
    et = nombre_etapa.upper().strip()
    clave = (esp, et)
    if clave in ETAPAS:
        return ETAPAS[clave]
    # Fallback por especie
    if esp == "Ocimum":
        return ETAPAS[("Ocimum", "MADUREZ")]
    return ETAPAS[("Capsicum", "MEDIA")]


# =============================================================================
# 4 CLASIFICACIÓN DE ESTADOS POR VARIABLE, ESPECIE Y ETAPA (Tarea 3)
# =============================================================================
def estado_vpd_etapa(v: float, e: Etapa) -> str:
    """Sección 4.2: Clasifica el VPD (kPa) según la especie y etapa fenológica."""
    bc, lo, hi, bh, md, mmd = e.vpd
    if v < bc or v > mmd:
        return "MUY_MALO"
    if v < lo:
        return "ESTANDAR_HUMEDO"
    if v <= hi:
        return "MUY_BUENO"
    if v <= bh:
        return "BUENO"
    if v <= md:
        return "ESTANDAR_SECO"
    return "MALO"


def estado_temp_etapa(t: float, e: Etapa) -> str:
    """Sección 4.3: Clasifica la temperatura del aire (°C) según la etapa fenológica."""
    lo, hi, alerta, critica = e.temp
    if t > critica:
        return "CRITICA"
    if t > alerta:
        return "ALERTA"
    if t > hi:
        return "CALIDA"
    if t >= lo:
        return "OPTIMA"
    return "FRESCA"


def estado_luz(lux: float, e: Etapa) -> str:
    """Sección 4.5 / C13 / C24: Clasifica la iluminancia (lx) de forma indicativa con VEML7700."""
    lo, hi = e.lux
    if lux >= 120000:
        return "SATURADA"
    if lux < 1.0:
        return "NOCHE"
    if lux < lo:
        return "BAJA"
    return "ADECUADA" if lux <= hi else "ALTA"


def estado_et0(et0: float) -> str:
    """Sección 4.6: Clasifica la demanda evaporativa diaria ET0 (mm/d)."""
    if et0 < 3.0:
        return "BAJA"
    if et0 <= 4.5:
        return "NORMAL"
    if et0 <= 5.5:
        return "ALTA"
    return "MUY_ALTA"


def estado_razon_secado(rho: float) -> str:
    """Sección 4.6 / F24: Clasifica la razón de secado observada vs teórica rho."""
    if rho < 0.5:
        return "MUY_LENTA"
    if rho < 0.8:
        return "LENTA"
    if rho <= 1.3:
        return "NORMAL"
    if rho <= 2.0:
        return "RAPIDA"
    return "ANOMALA"


def estado_t_umbral(t_h: Optional[float], e: Etapa) -> str:
    """Sección 4.7: Clasifica el tiempo proyectado al umbral con horizonte H por etapa."""
    if t_h is None:
        return "ESTABLE"
    if t_h <= 0.0:
        return "EN_UMBRAL"
    if t_h <= 2.0:
        return "INMINENTE"
    if t_h <= e.horizonte_h:
        return "PROXIMO"
    return "NORMAL" if t_h <= 12.0 else "HOLGADO"


def estado_desviacion_et(dev: float) -> str:
    """Sección 4.6 / F27: Clasifica la desviación relativa entre ETc medido y modelado."""
    a = abs(dev)
    return "OK" if a <= 0.20 else ("ADVERTENCIA" if a <= 0.40 else "REVISAR_KC")


def estado_completitud(validas: int, esperadas: int) -> str:
    """Sección 4.6: Clasifica la completitud diaria de lecturas válidas."""
    p = (validas / esperadas) if esperadas else 0.0
    return "OK" if p >= 0.95 else ("ADVERTENCIA" if p >= 0.80 else "DEFICIENTE")


def estado_estabilidad(e_pct: float) -> str:
    """Sección 4.6 / F31: Clasifica el indicador de estabilidad hídrica E (%)."""
    return (
        "EXCELENTE" if e_pct >= 90.0
        else "BUENA" if e_pct >= 80.0
        else "REGULAR" if e_pct >= 60.0
        else "DEFICIENTE"
    )


# =============================================================================
# 2.4 y 2.5 FÓRMULAS COMPLEMENTARIAS DE ETAPA Y RESPUESTA AL RIEGO (F24, F27, F30)
# =============================================================================
def tasa_esperada_pct_h(
    etc_mm_dia: float,
    zr_m: float,
    h_ini: float,
    h_fin: float,
    j: int
) -> float:
    """F24: Tasa teórica promedio en una ventana horaria [h_ini, h_fin] con el perfil diurno."""
    if h_fin <= h_ini or zr_m <= 0.0:
        return 0.0
    n = max(1, int(round((h_fin - h_ini) / 0.1)))
    paso = (h_fin - h_ini) / n
    acum = sum(fraccion_horaria(h_ini + (i + 0.5) * paso, LAT_CARTAGENA, j) for i in range(n)) * paso
    return (etc_mm_dia / (zr_m * 1000.0)) * 100.0 * (acum / (h_fin - h_ini))


def etc_medido_mm(theta_ini: float, theta_fin: float, zr_m: float) -> float:
    """F27: ETc observado en ventana de 24 h sin riego ni drenaje [mm/d]."""
    return 10.0 * float(zr_m) * (float(theta_ini) - float(theta_fin))


def desviacion_etc(etc_med: float, etc_mod: float) -> float:
    """F27: Desviación relativa (ETc_med - ETc) / ETc."""
    return (float(etc_med) - float(etc_mod)) / float(etc_mod) if etc_mod else float("nan")


def respuesta_esperada_pct_100ml(zona: ZonaCultivo) -> float:
    """F30: Aumento esperado de humedad (puntos %) por cada 100 mL aplicados.

    Arroja ~0.64 % para Ají (Zr=0.20 m) y ~0.86 % para Albahaca (Zr=0.15 m).
    """
    lamina_mm = 0.1 / zona.area_m2  # 100 mL = 0.1 L sobre el área (m²), en mm
    return (zona.eta * lamina_mm / (zona.zr_m * 1000.0)) * 100.0


def estado_respuesta_riego(delta_theta: float, volumen_ml: float, zona: ZonaCultivo) -> str:
    """F30 / Sección 4.6: Clasifica la respuesta real del sensor tras un riego frente a la esperada."""
    esperado = respuesta_esperada_pct_100ml(zona) * (float(volumen_ml) / 100.0)
    ratio = (float(delta_theta) / esperado) if esperado else 0.0
    if ratio < 0.5:
        return "CANALIZACION_O_SONDA_AISLADA"
    if ratio < 0.8:
        return "BAJA"
    return "NORMAL" if ratio <= 1.2 else "ALTA"


# =============================================================================
# 5 y Tarea 4 SEVERIDAD GLOBAL (F34) Y CONTRATO DE DATOS PARA EL FUTURO LLM
# =============================================================================
_ORDEN_SEVERIDAD: List[Tuple[str, int]] = [
    ("MUY_MALO", 4),
    ("CRITICA", 4),
    ("MALO", 3),
    ("ALERTA", 3),
    ("ESTANDAR", 2),
    ("MUY_BUENO", 0),
    ("OPTIMA", 0),
    ("BUENO", 1),
    ("CALIDA", 1),
    ("FRESCA", 1),
]

_ETIQUETA_SEVERIDAD: Dict[int, str] = {
    0: "MUY_BUENO",
    1: "BUENO",
    2: "ESTANDAR",
    3: "MALO",
    4: "MUY_MALO",
}


def severidad(estado: str) -> int:
    """F34: Convierte una etiqueta de estado a su nivel numérico de severidad [0..4]."""
    for pref, s in _ORDEN_SEVERIDAD:
        if estado.startswith(pref):
            return s
    return 0


def diagnosticar(
    zona: ZonaCultivo,
    etapa: Etapa,
    avance: float,
    res: Dict[str, Any]
) -> Dict[str, Any]:
    """Tarea 4: Construye el contrato de datos (payload JSON cerrado) con estados, hallazgos y decisiones.

    Incluye obligatoriamente:
    - especie, etapa, kc
    - estado_global, factores_dominantes
    - estados (suelo, vpd, temperatura, hr, et0, t_umbral, luz, secado)
    - hallazgos (lista de alertas deterministas)
    - decision_nivel2 ('REGAR', 'NO_REGAR', 'ESPERAR_INFILTRACION', 'BLOQUEO_SATURACION', 'SIN_DATO_VALIDO')
    - invoca_nivel3 (booleano estricto según compuerta determinista)
    """
    estados: Dict[str, str] = {"suelo": res["estado_suelo"]}
    hall: List[str] = []

    if res.get("calidad") == "INVALIDA":
        return {
            "especie": zona.especie,
            "etapa": etapa.nombre,
            "kc": round(etapa.kc(avance), 3),
            "estado_global": "MUY_MALO",
            "factores_dominantes": ["suelo"],
            "estados": estados,
            "hallazgos": ["SIN_DATO_VALIDO"],
            "decision_nivel2": "SIN_DATO_VALIDO",
            "invoca_nivel3": False,
        }

    if res.get("calidad") == "ADVERTENCIA":
        hall.append("SONDA_SOSPECHOSA")

    if "vpd" in res:
        estados["vpd"] = estado_vpd_etapa(res["vpd"], etapa)
        estados["temperatura"] = (
            estado_temp_pimenton(res["temp"], res["lux"])
            if zona.especie == "Capsicum"
            else estado_temp_etapa(res["temp"], etapa)
        )
        estados["hr"] = estado_hr(res["hr"])

        if res["vpd"] > etapa.vpd[4]:
            hall.append("VPD_ALTO")
        if res["vpd"] < etapa.vpd[0]:
            hall.append("VPD_BAJO_RIESGO_FUNGICO")
        if estados["temperatura"] in ("ALERTA", "CRITICA"):
            hall.append("TEMPERATURA_" + estados["temperatura"])

    estados["et0"] = estado_et0(res["et0"])
    estados["t_umbral"] = estado_t_umbral(res["t_umbral_h"], etapa)
    estados["luz"] = estado_luz(res["lux"], etapa)

    if res["estado_suelo"] in ("ESTANDAR_UMBRAL", "MALO", "MUY_MALO_SEQUIA"):
        hall.append("SUELO_EN_UMBRAL_O_BAJO")
    if res["estado_suelo"] == "MUY_MALO_SATURACION":
        hall.append("SATURACION")
    if res.get("luz_saturada"):
        hall.append("LUZ_SATURADA")

    if res.get("r_obs") is not None and (res.get("r2_obs") or 0.0) >= 0.7:
        esp = res.get("tasa_horaria_ventana")
        if esp:
            estados["secado"] = estado_razon_secado(res["r_obs"] / esp)
            if estados["secado"] in ("ANOMALA", "MUY_LENTA"):
                hall.append("SECADO_" + estados["secado"])

    # F34: Estado global y factores dominantes
    sev = {k: severidad(v) for k, v in estados.items() if k in ("suelo", "vpd", "temperatura", "hr")}
    smax = max(sev.values()) if sev else 0
    factores = [k for k, v in sev.items() if v == smax]

    # Compuerta determinista Nivel 3 (Tarea 4):
    # invoca_nivel3 es True únicamente si:
    # - suelo está en estado "BUENO"
    # - min_desde_riego >= Delta_min
    # - theta < limite_muy_bueno
    # - y concurre t_umbral próximo (INMINENTE o PROXIMO con VPD > 1.20) o anomalía (VPD_ALTO o Temp ALERTA/CRITICA)
    anomalia = ("VPD_ALTO" in hall) or (estados.get("temperatura") in ("ALERTA", "CRITICA"))
    proximo = (
        estados["t_umbral"] in ("INMINENTE", "PROXIMO")
        and res.get("vpd", 0.0) > 1.20
    )
    invoca = bool(
        res["estado_suelo"] == "BUENO"
        and (proximo or anomalia)
        and res["theta"] < zona.lim_muy_bueno_pct
        and res["min_desde_riego"] >= zona.delta_min_min
    )

    return {
        "especie": zona.especie,
        "etapa": etapa.nombre,
        "kc": round(etapa.kc(avance), 3),
        "estado_global": _ETIQUETA_SEVERIDAD[smax],
        "factores_dominantes": factores,
        "estados": estados,
        "hallazgos": hall,
        "decision_nivel2": decidir_nivel2(res, zona),
        "invoca_nivel3": invoca,
    }

