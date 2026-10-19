"""Modelo de Dominio para la Zona de Cultivo bajo cubierta.
Incorpora todos los parámetros configurables de la Tabla 6 y los cálculos físicos de las Ecuaciones (2), (3) y (4).
"""
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple
from uuid import UUID, uuid4
from .sensor import Sensor
from .actuador import Actuador


class ZonaCultivo:
    """Modela una parcela o sector bajo cubierta con sus parámetros operativos y agronómicos."""

    def __init__(
        self,
        nombre_zona: str,
        especie: str,
        humedad_critica_hc: float = 40.0,
        banda_optima_hmin: float = 60.0,
        banda_optima_hmax: float = 75.0,
        duracion_min_tmin: int = 5,
        duracion_max_tmax: int = 30,
        intervalo_min_delta_minutos: float = 15.0,
        caudal_bomba_q_ml_s: float = 25.0,
        coeficiente_kc: float = 1.0,
        etapa_fenologica: str = "Vegetativa",
        area_m2: float = 1.0,
        zona_id: Optional[str] = None,
        profundidad_radicular_zr_m: float = 0.25,
        eficiencia_riego_eta: float = 0.90,
        volumen_sustrato_litros: Optional[float] = None,
        humedad_objetivo_theta: Optional[float] = None
    ):
        self.id: UUID = uuid4()
        self.zona_id: str = zona_id or f"ZONA-{str(self.id)[:8]}"
        self.nombre_zona: str = nombre_zona
        self.especie: str = especie

        # Parámetros configurables de la Tabla 6 y física de sustratos
        self.hc: float = humedad_critica_hc
        self.h_min: float = banda_optima_hmin
        self.h_max: float = banda_optima_hmax
        self.t_min: int = duracion_min_tmin
        self.t_max: int = duracion_max_tmax
        self.delta_min_minutos: float = intervalo_min_delta_minutos
        self.q_ml_s: float = caudal_bomba_q_ml_s
        self.kc: float = coeficiente_kc
        self.etapa_fenologica: str = etapa_fenologica
        self.area_m2: float = area_m2
        self.zr_m: float = profundidad_radicular_zr_m
        self.eta: float = eficiencia_riego_eta
        self.volumen_sustrato_l: Optional[float] = volumen_sustrato_litros
        self.theta_target: float = (
            humedad_objetivo_theta
            if humedad_objetivo_theta is not None
            else (self.h_min + self.h_max) / 2.0
        )

        self.sensores: Dict[str, Sensor] = {}
        self.actuadores: Dict[str, Actuador] = {}
        self.ultimo_riego_timestamp: Optional[datetime] = None

    def agregar_sensor(self, sensor: Sensor):
        """Asocia un sensor a esta zona de cultivo."""
        self.sensores[sensor.sensor_id] = sensor

    def agregar_actuador(self, actuador: Actuador):
        """Asocia un actuador de riego a esta zona de cultivo."""
        self.actuadores[actuador.actuador_id] = actuador

    def esta_en_estres_hidrico(self, humedad_actual: float) -> bool:
        """Determina si la humedad del suelo descendió a la humedad crítica Hc."""
        return humedad_actual <= self.hc

    def esta_en_banda_optima(self, humedad_actual: float) -> bool:
        """Determina si la humedad actual se encuentra dentro del rango óptimo [Hmin, Hmax]."""
        return self.h_min <= humedad_actual <= self.h_max

    def ha_pasado_intervalo_minimo(self, ahora: Optional[datetime] = None) -> Tuple[bool, float]:
        """Comprueba la regla determinista de descanso del suelo delta_min (Sección 11.5).
        
        Retorna (puede_regar, minutos_transcurridos).
        """
        if self.ultimo_riego_timestamp is None:
            return True, 999999.0

        ts_ahora = ahora or datetime.now(timezone.utc)
        delta_seg = (ts_ahora - self.ultimo_riego_timestamp).total_seconds()
        minutos = delta_seg / 60.0
        return minutos >= self.delta_min_minutos, minutos

    def registrar_riego(self, ahora: Optional[datetime] = None):
        """Actualiza la marca de tiempo del último riego."""
        self.ultimo_riego_timestamp = ahora or datetime.now(timezone.utc)

    # --- CÁLCULOS FÍSICOS FORMALES (Sección 9.4) ---

    def calcular_volumen(self, tiempo_segundos: float) -> float:
        """Ecuación (2): V = Q * t (Volumen en ml a partir del caudal Q y duración t)."""
        return self.q_ml_s * tiempo_segundos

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
        """Ecuación (3): tumbral = ((Ha - Hc) / r) * 60 minutos.
        
        Regla del informe: si r <= 0.01 no se proyecta secado y retorna None.
        """
        if tasa_secado_r_hora <= 0.01:
            return None

        if humedad_actual <= self.hc:
            return 0.0

        t_minutos = ((humedad_actual - self.hc) / tasa_secado_r_hora) * 60.0
        return max(0.0, t_minutos)

    def calcular_demanda_etc(self, et0_mm_dia: float) -> float:
        """Ecuación (4): ETc = Kc * ET0 (Evapotranspiración del cultivo según Allen et al., 1998)."""
        return self.kc * et0_mm_dia

    def validar_propuesta_riego(self, duracion_segundos: int, ahora: Optional[datetime] = None) -> Tuple[bool, str]:
        """Validaciones deterministas obligatorias según la Sección 11.5:
        1. t_min <= duracion <= t_max
        2. delta_minutos >= delta_min
        """
        # Regla 1: Duración entre t_min y t_max
        if not (self.t_min <= duracion_segundos <= self.t_max):
            return False, f"Duración {duracion_segundos}s fuera de los límites permitidos [{self.t_min}s, {self.t_max}s]."

        # Regla 2: Intervalo mínimo delta_min
        cumple_delta, min_trans = self.ha_pasado_intervalo_minimo(ahora)
        if not cumple_delta:
            return False, f"Intervalo mínimo no cumplido: han pasado {min_trans:.1f}m desde el último riego (mínimo {self.delta_min_minutos}m)."

        return True, ""
