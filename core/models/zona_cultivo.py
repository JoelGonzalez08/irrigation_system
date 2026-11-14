"""Modelo de Dominio para la Zona de Cultivo bajo cubierta.
Incorpora los parámetros físicos, edáficos y fenológicos de 'Variables y fórmulas para riego IOT.md'
(Secciones 2.2, 2.3, 3, 4.1, 5.1) manteniendo retrocompatibilidad total con el resto del sistema.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from .actuador import Actuador
from .agro_formulas import (
    calcular_dr_mm,
    calcular_indice_agotamiento_ia,
    calcular_pulsos_riego,
    calcular_raw_mm,
    calcular_taw_mm,
    calcular_theta_umbral_pct,
    calcular_tiempo_al_umbral_h,
    calcular_volumen_reposicion_ml,
    etc_cultivo,
)
from .sensor import Sensor

# Mapa de coeficientes Kc por especie y etapa (Sección 2.3 y 3)
KC_POR_ESPECIE_ETAPA: Dict[str, Dict[str, float]] = {
    "Capsicum": {
        "INICIAL": 0.60,
        "DESARROLLO": 0.825,
        "MEDIA": 1.05,
        "FINAL": 0.90,
        "ini": 0.60,
        "mid": 1.05,
        "end": 0.90,
    },
    "Ocimum": {
        "CRECIMIENTO": 0.45,
        "MADUREZ": 0.59,
        "SENESCENCIA": 0.42,
        "crecimiento": 0.45,
        "madurez": 0.59,
        "senescencia": 0.42,
    },
}


def normalizar_especie(especie: str) -> str:
    """Normaliza nombres comunes o científicos a los identificadores canónicos ('Capsicum' o 'Ocimum')."""
    s = especie.lower().strip()
    if any(k in s for k in ("capsicum", "aji", "ají", "pimiento", "pimenton", "pimentón")):
        return "Capsicum"
    if any(k in s for k in ("ocimum", "albahaca", "basil")):
        return "Ocimum"
    return especie


class ZonaCultivo:
    """Modela una parcela o unidad de contenedor bajo cubierta con sus propiedades físicas y agronómicas."""

    def __init__(
        self,
        nombre_zona: str = "Zona 1",
        especie: str = "Capsicum",
        humedad_critica_hc: Optional[float] = None,
        banda_optima_hmin: Optional[float] = None,
        banda_optima_hmax: Optional[float] = None,
        duracion_min_tmin: int = 5,
        duracion_max_tmax: int = 15,
        intervalo_min_delta_minutos: float = 20.0,
        caudal_bomba_q_ml_s: float = 20.0,
        coeficiente_kc: Optional[float] = None,
        etapa_fenologica: str = "MEDIA",
        area_m2: float = 0.07,
        zona_id: Optional[str] = None,
        # Parámetros físicos del sustrato y contenedor (Sección 2.2 - Suelo Franco-Arenoso / Sandy Loam, Saxton & Rawls 2006 / FAO-56)
        theta_fc: float = 0.18,
        theta_wp: float = 0.08,
        zr_m: float = 0.20,
        p: float = 0.30,
        eta: float = 0.90,
        k_cubierta: float = 1.0,
        lim_muy_bueno_pct: Optional[float] = None,
        lim_estandar_inf_pct: Optional[float] = None,
        lim_critico_pct: Optional[float] = None,
        theta_sat_pct: float = 40.0,
        vpd_optimo: Optional[Tuple[float, float]] = None,
        coeficientes_kc: Optional[Dict[str, float]] = None,
        avance_etapa: float = 0.0,
        velocidad_infiltracion_ib_mm_h: float = 25.0,
        # Alias y parámetros de dosificación volumétrica directa (compatibilidad con main)
        profundidad_radicular_zr_m: Optional[float] = None,
        eficiencia_riego_eta: Optional[float] = None,
        volumen_sustrato_litros: Optional[float] = None,
        humedad_objetivo_theta: Optional[float] = None,
        v_max_diario_ml: float = 2000.0,
    ):
        self.id: UUID = uuid4()
        self.zona_id: str = zona_id or f"ZONA-{str(self.id)[:8]}"
        self.nombre_zona: str = nombre_zona
        self.especie_original: str = especie
        self.especie: str = (
            normalizar_especie(especie)
            if especie in ("Capsicum", "Ocimum", "Ají", "Aji", "Albahaca")
            else especie
        )
        self.v_max_diario_ml: float = float(v_max_diario_ml)

        es_ocimum = normalizar_especie(especie) == "Ocimum"

        # Propiedades del sustrato y geometría (normalizadas a fracción m³/m³ en [0, 1])
        self.theta_fc: float = theta_fc / 100.0 if theta_fc > 1.0 else float(theta_fc)
        self.theta_wp: float = theta_wp / 100.0 if theta_wp > 1.0 else float(theta_wp)
        self.zr_m: float = float(profundidad_radicular_zr_m) if profundidad_radicular_zr_m is not None else float(zr_m)
        self.p: float = float(p)
        self.area_m2: float = float(area_m2)
        self.eta: float = float(eficiencia_riego_eta) if eficiencia_riego_eta is not None else float(eta)
        self.k_cubierta: float = float(k_cubierta)
        self.volumen_sustrato_l: Optional[float] = (
            float(volumen_sustrato_litros) if volumen_sustrato_litros is not None else None
        )

        # Caudal, infiltración básica Ib (20-30 mm/h Franco-Arenoso) y restricciones hidráulicas
        self.q_ml_s: float = float(caudal_bomba_q_ml_s)
        self.ib_mm_h: float = float(velocidad_infiltracion_ib_mm_h)
        self.t_min: int = int(duracion_min_tmin)
        self.t_max: int = int(duracion_max_tmax)
        self.delta_min_minutos: float = float(intervalo_min_delta_minutos)

        # Umbrales y bandas de humedad del sustrato (Sección 2.2 y 4.1)
        # Se calculan dinámicamente a partir de theta_FC, theta_WP y p si no se proveen explícitamente
        self.theta_sat_pct: float = float(theta_sat_pct)
        taw_pct = (self.theta_fc - self.theta_wp) * 100.0
        umbral_calc = self.theta_umbral_pct

        if lim_muy_bueno_pct is not None:
            self.lim_muy_bueno_pct = float(lim_muy_bueno_pct)
        elif banda_optima_hmax is not None and float(banda_optima_hmax) > 25.0:
            self.lim_muy_bueno_pct = float(banda_optima_hmax)
        else:
            self.lim_muy_bueno_pct = round(self.theta_fc * 100.0 - 0.70 * self.p * taw_pct, 4)

        if lim_estandar_inf_pct is not None:
            self.lim_estandar_inf_pct = float(lim_estandar_inf_pct)
        elif banda_optima_hmin is not None and float(banda_optima_hmin) > 25.0:
            self.lim_estandar_inf_pct = float(banda_optima_hmin)
        else:
            self.lim_estandar_inf_pct = round(umbral_calc - 0.05 * taw_pct, 4)

        if lim_critico_pct is not None:
            self.lim_critico_pct = float(lim_critico_pct)
        elif humedad_critica_hc is not None and float(humedad_critica_hc) > 25.0:
            self.lim_critico_pct = float(humedad_critica_hc)
        else:
            self.lim_critico_pct = round((self.theta_wp * 100.0) + 0.25 * taw_pct, 4)
        self.vpd_optimo: Tuple[float, float] = vpd_optimo or ((0.60, 1.00) if es_ocimum else (0.80, 1.20))

        # Etapa fenológica y coeficientes Kc
        self.etapa_fenologica: str = etapa_fenologica
        self.avance_etapa: float = float(avance_etapa)
        esp_canon = normalizar_especie(especie)
        self.coeficientes_kc: Dict[str, float] = coeficientes_kc or dict(
            KC_POR_ESPECIE_ETAPA.get(esp_canon, {"INICIAL": 0.60, "MEDIA": 1.00, "FINAL": 0.80})
        )
        if coeficiente_kc is not None:
            self.kc: float = float(coeficiente_kc)
        else:
            self.kc = float(self.coeficientes_kc.get(etapa_fenologica, 1.0))

        # Compatibilidad con atributos previos (hc, h_min, h_max, theta_target)
        # Si no se especificó humedad_critica_hc, toma el umbral F05 calculado (29.0% ají, 30.0% albahaca)
        self.hc: float = float(humedad_critica_hc) if humedad_critica_hc is not None else self.theta_umbral_pct
        self.h_min: float = float(banda_optima_hmin) if banda_optima_hmin is not None else self.theta_umbral_pct
        self.h_max: float = float(banda_optima_hmax) if banda_optima_hmax is not None else self.theta_sat_pct
        self.theta_target: float = (
            float(humedad_objetivo_theta)
            if humedad_objetivo_theta is not None
            else (self.h_min + self.h_max) / 2.0
        )

        self.sensores: Dict[str, Sensor] = {}
        self.actuadores: Dict[str, Actuador] = {}
        self.ultimo_riego_timestamp: Optional[datetime] = None

    # =========================================================================
    # PROPIEDADES Y MÉTODOS PUROS DEL SUSTRATO (F03, F04, F05, F07, F08, F28, F29)
    # =========================================================================
    @property
    def theta_fc_pct(self) -> float:
        """Capacidad de contenedor expresada en porcentaje (%)."""
        return round(self.theta_fc * 100.0, 4)

    @property
    def theta_wp_pct(self) -> float:
        """Punto de marchitamiento expresado en porcentaje (%)."""
        return round(self.theta_wp * 100.0, 4)

    @property
    def taw_mm(self) -> float:
        """F03 / D5: Agua Total Disponible TAW = 1000 * (theta_FC - theta_WP) * Zr [mm]."""
        return round(calcular_taw_mm(self.theta_fc, self.theta_wp, self.zr_m), 4)

    @property
    def raw_mm(self) -> float:
        """F04 / D6: Agua Fácilmente Aprovechable RAW = p * TAW [mm]."""
        return round(calcular_raw_mm(self.p, self.taw_mm), 4)

    @property
    def theta_umbral_pct(self) -> float:
        """F05 / D7: Umbral volumétrico de riego Nivel 2: 100 * [theta_FC - p * (theta_FC - theta_WP)] [%]."""
        return round(calcular_theta_umbral_pct(self.theta_fc, self.theta_wp, self.p), 4)

    @property
    def t_min_s(self) -> int:
        """Alias formal de duración mínima de pulso (s)."""
        return self.t_min

    @property
    def t_max_s(self) -> int:
        """Alias formal de duración máxima de pulso (s)."""
        return self.t_max

    @property
    def delta_min_min(self) -> float:
        """Alias formal de intervalo mínimo entre pulsos (min)."""
        return self.delta_min_minutos

    def dr_mm(self, theta_pct: float) -> float:
        """F07 / D4: Agotamiento hídrico medido en la zona radicular Dr [mm], acotado a [0, TAW]."""
        return round(calcular_dr_mm(theta_pct, self.theta_fc, self.zr_m, self.taw_mm), 4)

    def ia(self, theta_pct: float) -> float:
        """F08: Índice de agotamiento relativo IA = Dr / RAW [adim.]."""
        return round(calcular_indice_agotamiento_ia(self.dr_mm(theta_pct), self.raw_mm), 4)

    def estado_suelo(self, theta_pct: float) -> str:
        """Clasifica el estado hídrico del sustrato según los intervalos semiabiertos (Sección 4.1 y 5.1).

        Orden de evaluación:
        - MUY_MALO_SATURACION : theta > theta_sat_pct (40.0%) -> Bloqueo del relé
        - MUY_BUENO           : lim_muy_bueno <= theta <= theta_sat_pct
        - BUENO               : theta_umbral < theta < lim_muy_bueno
        - ESTANDAR_UMBRAL     : lim_estandar_inf < theta <= theta_umbral
        - MALO                : lim_critico < theta <= lim_estandar_inf
        - MUY_MALO_SEQUIA     : theta <= lim_critico
        """
        th = float(theta_pct)
        if th > self.theta_sat_pct:
            return "MUY_MALO_SATURACION"
        if th >= self.lim_muy_bueno_pct:
            return "MUY_BUENO"
        if th > self.theta_umbral_pct:
            return "BUENO"
        if th > self.lim_estandar_inf_pct:
            return "ESTANDAR_UMBRAL"
        if th > self.lim_critico_pct:
            return "MALO"
        return "MUY_MALO_SEQUIA"

    def volumen_ml(self, dr_mm_val: float) -> float:
        """F28 / D20: Volumen bruto de reposición V_bruto = (Dr * Area / eta) * 1000 [mL]."""
        v_bruto, _ = calcular_volumen_reposicion_ml(dr_mm_val, self.area_m2, self.eta)
        return round(v_bruto, 2)

    def volumen_neto_ml(self, dr_mm_val: float) -> float:
        """F28 / D20: Volumen neto de reposición V_neto = Dr * Area * 1000 [mL]."""
        _, v_neto = calcular_volumen_reposicion_ml(dr_mm_val, self.area_m2, self.eta)
        return round(v_neto, 2)

    def pulsos_s(self, volumen_ml_val: float) -> List[float]:
        """F29 / D20: Fraccionamiento hidráulico de pulsos respetando [t_min, t_max] y caudal Q."""
        return calcular_pulsos_riego(
            volumen_ml=volumen_ml_val,
            q_ml_s=self.q_ml_s,
            t_min_s=float(self.t_min),
            t_max_s=float(self.t_max)
        )

    def clonar(self, **cambios: Any) -> "ZonaCultivo":
        """Crea una copia inmutable de la ZonaCultivo reemplazando los atributos indicados."""
        params = {
            "nombre_zona": self.nombre_zona,
            "especie": self.especie,
            "duracion_min_tmin": self.t_min,
            "duracion_max_tmax": self.t_max,
            "intervalo_min_delta_minutos": self.delta_min_minutos,
            "caudal_bomba_q_ml_s": self.q_ml_s,
            "coeficiente_kc": self.kc,
            "etapa_fenologica": self.etapa_fenologica,
            "area_m2": self.area_m2,
            "zona_id": self.zona_id,
            "theta_fc": self.theta_fc,
            "theta_wp": self.theta_wp,
            "zr_m": self.zr_m,
            "p": self.p,
            "eta": self.eta,
            "k_cubierta": self.k_cubierta,
            "lim_muy_bueno_pct": self.lim_muy_bueno_pct,
            "lim_estandar_inf_pct": self.lim_estandar_inf_pct,
            "lim_critico_pct": self.lim_critico_pct,
            "theta_sat_pct": self.theta_sat_pct,
            "vpd_optimo": self.vpd_optimo,
            "coeficientes_kc": dict(self.coeficientes_kc),
            "avance_etapa": self.avance_etapa,
            "velocidad_infiltracion_ib_mm_h": self.ib_mm_h,
            "volumen_sustrato_litros": self.volumen_sustrato_l,
            "humedad_objetivo_theta": self.theta_target,
            "v_max_diario_ml": self.v_max_diario_ml,
        }
        params.update(cambios)
        return ZonaCultivo(**params)

    # =========================================================================
    # MÉTODOS OPERATIVOS Y DE VALIDACIÓN EXISTENTES
    # =========================================================================
    def agregar_sensor(self, sensor: Sensor):
        """Asocia un sensor a esta zona de cultivo."""
        self.sensores[sensor.sensor_id] = sensor

    def agregar_actuador(self, actuador: Actuador):
        """Asocia un actuador de riego a esta zona de cultivo."""
        self.actuadores[actuador.actuador_id] = actuador

    def evaluar_condicion_hidrica(self, humedad_actual: Optional[float] = None) -> str:
        """Evalúa la condición hídrica de la zona según el Diagrama de Clases UML."""
        hum = humedad_actual if humedad_actual is not None else self.obtener_humedad_promedio()
        if hum is None:
            return "SIN_DATO"
        return self.estado_suelo(hum)

    def evaluarCondicionHidrica(self, humedad_actual: Optional[float] = None) -> str:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.evaluar_condicion_hidrica(humedad_actual=humedad_actual)

    def obtener_humedad_promedio(self) -> Optional[float]:
        """Calcula la humedad promedio de las sondas de suelo asociadas a la zona (UML)."""
        valores: List[float] = []
        for s in self.sensores.values():
            if getattr(s, "tipo", "") == "humedad_suelo":
                val = s.obtener_ultima_lectura()
                if val is not None:
                    valores.append(float(val))
        if not valores:
            return None
        return round(sum(valores) / len(valores), 2)

    def obtenerHumedadPromedio(self) -> Optional[float]:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.obtener_humedad_promedio()

    def esta_en_saturacion(self, humedad_actual: float) -> bool:
        """Bloqueo determinista: determina si theta_actual > theta_sat_pct (40.0%)."""
        return float(humedad_actual) > self.theta_sat_pct

    def esta_en_estres_hidrico(self, humedad_actual: float) -> bool:
        """Determina si la humedad del suelo descendió al umbral crítico Hc / theta_umbral."""
        return float(humedad_actual) <= self.hc

    def esta_en_banda_optima(self, humedad_actual: float) -> bool:
        """Determina si la humedad actual se encuentra dentro de la banda óptima [Hmin, Hmax]."""
        return self.h_min <= float(humedad_actual) <= self.h_max

    def ha_pasado_intervalo_minimo(self, ahora: Optional[datetime] = None) -> Tuple[bool, float]:
        """Comprueba la regla determinista de infiltración / descanso del sustrato delta_min."""
        if self.ultimo_riego_timestamp is None:
            return True, 999999.0

        ts_ahora = ahora or datetime.now(timezone.utc)
        delta_seg = (ts_ahora - self.ultimo_riego_timestamp).total_seconds()
        minutos = delta_seg / 60.0
        return minutos >= self.delta_min_minutos, minutos

    def registrar_riego(self, ahora: Optional[datetime] = None):
        """Actualiza la marca de tiempo del último riego."""
        self.ultimo_riego_timestamp = ahora or datetime.now(timezone.utc)

    def calcular_volumen(self, tiempo_segundos: float) -> float:
        """Volumen aplicado en un pulso V = Q * t [mL]."""
        return self.q_ml_s * float(tiempo_segundos)

    def calcular_dosis_optima(
        self,
        humedad_actual: float,
        humedad_objetivo: Optional[float] = None
    ) -> Tuple[int, float]:
        """Calcula la duración óptima de pulso (s) y volumen bruto (mL) para restituir el déficit hídrico.

        Aplica el balance hídrico volumétrico formal de FAO-56 y física de sustratos:
        1. V_sustrato (L) = A * Zr * 1000 (o volumen_sustrato_l explícito).
        2. Déficit volumétrico Delta_theta (%) = max(0.0, theta_target - theta_actual).
        3. Volumen neto (mL) = V_sustrato (L) * (Delta_theta / 100.0) * 1000.
        4. Volumen bruto (mL) = V_neto / eta_eficiencia.
        5. Duración teórica (s) = V_bruto / Q.
        6. Acotamiento determinista al rango de pulso seguro [t_min, t_max].

        Returns:
            Tuple[int, float]: (duracion_segundos, volumen_ml_entregado)
        """
        target = humedad_objetivo if humedad_objetivo is not None else self.theta_target
        deficit_pct = max(0.0, target - humedad_actual)
        if deficit_pct <= 0.0:
            return 0, 0.0

        # Volumen de sustrato en litros
        vol_sustrato_l = (
            self.volumen_sustrato_l
            if self.volumen_sustrato_l is not None
            else (self.area_m2 * self.zr_m * 1000.0)
        )

        vol_neto_ml = vol_sustrato_l * (deficit_pct / 100.0) * 1000.0
        vol_bruto_ml = vol_neto_ml / max(0.1, self.eta)
        t_teorico = vol_bruto_ml / max(0.1, self.q_ml_s)

        duracion_acotada = max(self.t_min, min(self.t_max, int(round(t_teorico))))
        volumen_real_ml = round(duracion_acotada * self.q_ml_s, 2)
        return duracion_acotada, volumen_real_ml

    def calcular_tiempo_hasta_umbral(self, humedad_actual: float, tasa_secado_r_hora: float) -> Optional[float]:
        """Calcula el tiempo hasta el umbral crítico en minutos (para retrocompatibilidad) usando F26."""
        t_horas = calcular_tiempo_al_umbral_h(humedad_actual, self.hc, tasa_secado_r_hora)
        if t_horas is None:
            return None
        return max(0.0, t_horas * 60.0)

    def calcular_demanda_etc(self, et0_mm_dia: float) -> float:
        """F20: ETc = Kc * ET0 [mm/d]."""
        return etc_cultivo(self.kc, et0_mm_dia)

    def validar_propuesta_riego(
        self,
        duracion_segundos: float,
        ahora: Optional[datetime] = None,
        humedad_actual: Optional[float] = None,
        volumen_acumulado_hoy_ml: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Validaciones deterministas obligatorias (Sección 6 y etapa E12):
        1. Bloqueo por saturación si humedad_actual > theta_sat_pct (40.0%)
        2. t_min <= duracion <= t_max
        3. delta_minutos >= delta_min
        4. Tope volumétrico diario: V_acum_hoy + V_propuesto <= V_max_diario (E12)
        """
        if humedad_actual is not None and self.esta_en_saturacion(humedad_actual):
            return False, f"Bloqueo por saturación: humedad actual ({humedad_actual:.1f}%) > {self.theta_sat_pct:.1f}%."

        if not (self.t_min <= duracion_segundos <= self.t_max):
            return False, f"Duración {duracion_segundos}s fuera de los límites permitidos [{self.t_min}s, {self.t_max}s]."

        cumple_delta, min_trans = self.ha_pasado_intervalo_minimo(ahora)
        if not cumple_delta:
            return (
                False,
                f"Intervalo mínimo no cumplido: han pasado {min_trans:.1f}m desde el último riego "
                f"(mínimo {self.delta_min_minutos}m)."
            )

        if volumen_acumulado_hoy_ml is not None:
            vol_propuesto = self.calcular_volumen(duracion_segundos)
            if (float(volumen_acumulado_hoy_ml) + vol_propuesto) > self.v_max_diario_ml:
                return (
                    False,
                    f"Tope volumétrico diario excedido: acumulado hoy ({volumen_acumulado_hoy_ml:.1f} mL) + "
                    f"propuesto ({vol_propuesto:.1f} mL) > V_max_diario ({self.v_max_diario_ml:.1f} mL)."
                )

        return True, ""


# =============================================================================
# PARAMETRIZACIÓN DE LAS DOS ZONAS BASE DEL PROYECTO (Tarea 1 / Sección 2.2)
# Suelo Franco-Arenoso (Sandy Loam) según Saxton & Rawls (USDA, 2006) y FAO-56:
# - Capacidad de Campo (theta_FC a -33 kPa) = 0.18 (18.0%)
# - Punto de Marchitamiento Permanente (theta_WP a -1500 kPa) = 0.08 (8.0%)
# - Velocidad de Infiltración Básica (Ib) = 20 a 30 mm/h (25.0 mm/h nominal)
# =============================================================================
AJI = ZonaCultivo(
    zona_id="ZONA-AJI-01",
    nombre_zona="Zona 1 - Pimentón / Ají (Capsicum annuum) - Suelo Franco-Arenoso",
    especie="Capsicum",
    etapa_fenologica="MEDIA",
    coeficiente_kc=1.05,
    theta_fc=0.18,
    theta_wp=0.08,
    zr_m=0.20,
    p=0.30,
    area_m2=0.07,
    eta=0.90,
    caudal_bomba_q_ml_s=20.0,
    duracion_min_tmin=5,
    duracion_max_tmax=15,
    intervalo_min_delta_minutos=20.0,
    k_cubierta=1.0,
    lim_muy_bueno_pct=16.0,
    lim_estandar_inf_pct=14.0,
    lim_critico_pct=10.5,
    theta_sat_pct=40.0,
    vpd_optimo=(0.80, 1.20),
    velocidad_infiltracion_ib_mm_h=25.0,
)

# C05 / C22: Alias taxonómico para Pimentón (Capsicum annuum)
PIMENTON = AJI

ALBAHACA = ZonaCultivo(
    zona_id="ZONA-ALBAHACA-02",
    nombre_zona="Zona 2 - Albahaca (Ocimum basilicum) - Suelo Franco-Arenoso",
    especie="Ocimum",
    etapa_fenologica="MADUREZ",
    coeficiente_kc=0.59,
    theta_fc=0.18,
    theta_wp=0.08,
    zr_m=0.15,
    p=0.25,
    area_m2=0.07,
    eta=0.90,
    caudal_bomba_q_ml_s=20.0,
    duracion_min_tmin=5,
    duracion_max_tmax=12,
    intervalo_min_delta_minutos=20.0,
    k_cubierta=1.0,
    lim_muy_bueno_pct=16.25,
    lim_estandar_inf_pct=14.5,
    lim_critico_pct=10.5,
    theta_sat_pct=40.0,
    vpd_optimo=(0.60, 1.00),
    velocidad_infiltracion_ib_mm_h=25.0,
)
