"""Servicio de Análisis Histórico de Telemetría con Pandas.
Implementa el remuestreo a 10 min, filtrado de ventanas de riego, cálculo de dH/dt y preparación del dataset (Sección 10.3).
"""
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from core.models import ZonaCultivo
from infrastructure.persistence import RepositorioOperativo

logger = logging.getLogger("AnalisisHistorico")


class AnalisisHistorico:
    """Módulo de procesamiento y caracterización analítica de dinámicas microclimáticas e hídricas."""

    def __init__(self, repositorio: RepositorioOperativo):
        self.repositorio = repositorio

    def obtener_dataframe_zona(
        self,
        zona_id: str,
        limite: int = 2000,
        aggfunc: str = "median",
    ) -> pd.DataFrame:
        """Carga las lecturas de una zona desde SQLite y construye un DataFrame temporal estructurado."""
        lecturas_raw = self.repositorio.obtener_historico_zona(zona_id, limite=limite)
        if not lecturas_raw:
            return pd.DataFrame()

        df = pd.DataFrame(lecturas_raw)
        df["fecha_hora"] = pd.to_datetime(df["fecha_hora"], utc=True)
        # Pivotear para tener cada variable en su propia columna: humedad_suelo, temperatura, etc.
        df_pivot = df.pivot_table(
            index="fecha_hora",
            columns="tipo_variable",
            values="valor",
            aggfunc=aggfunc,
        ).sort_index()

        return df_pivot

    def preparar_series_remuestreadas(
        self,
        zona_id: str,
        freq: str = "10min",
        ventana_exclusion_riego_min: int = 30,
        aggfunc: str = "median",
    ) -> pd.DataFrame:
        """Remuestrea a intervalos regulares (10 min por mediana según Etapa E4) y excluye ventanas distorsionadas por riego."""
        df = self.obtener_dataframe_zona(zona_id, aggfunc=aggfunc)
        if df.empty or len(df) < 3:
            return pd.DataFrame()

        # 1. Remuestreo a 10 minutos aplicando mediana (Etapa E4) o media e interpolación temporal
        resampler = df.resample(freq)
        df_agg = resampler.median() if aggfunc == "median" else resampler.mean()
        df_resampled = df_agg.interpolate(method="time")

        # 2. Recuperar eventos de riego para identificar y excluir ventanas de perturbación
        eventos = self.repositorio.obtener_eventos_riego(zona_id, limite=200)
        if eventos:
            mascara_excluir = pd.Series(False, index=df_resampled.index)
            for ev in eventos:
                t_evento = pd.to_datetime(ev["fecha_hora"], utc=True)
                # Ventana de perturbación: desde el inicio del riego hasta N minutos después
                t_inicio = t_evento - pd.Timedelta(minutes=5)
                t_fin = t_evento + pd.Timedelta(minutes=ventana_exclusion_riego_min)
                mascara_excluir |= (df_resampled.index >= t_inicio) & (df_resampled.index <= t_fin)

            # Excluir las filas perturbadas
            df_resampled = df_resampled[~mascara_excluir]

        return df_resampled

    def calcular_tasa_desecacion_actual(self, zona_id: str, ventana_horas: float = 2.0) -> Optional[float]:
        """Calcula la pendiente real observada dH/dt (% de pérdida de humedad por hora).
        
        Retorna la tasa positiva r_hat (puntos porcentuales por hora perdidos) o None si no hay datos.
        """
        df = self.preparar_series_remuestreadas(zona_id)
        if df.empty or "humedad_suelo" not in df.columns or len(df) < 2:
            return None

        # Tomar la ventana más reciente
        ahora = df.index[-1]
        inicio = ahora - pd.Timedelta(hours=ventana_horas)
        df_reciente = df[df.index >= inicio]

        if len(df_reciente) < 2:
            return None

        # Diferencia de humedad y tiempo
        delta_h = df_reciente["humedad_suelo"].iloc[-1] - df_reciente["humedad_suelo"].iloc[0]
        delta_t_horas = (df_reciente.index[-1] - df_reciente.index[0]).total_seconds() / 3600.0

        if delta_t_horas <= 0.05:
            return None

        tasa_variacion = delta_h / delta_t_horas
        # Si la variación es negativa (secado), la tasa de secado r_hat es el valor positivo
        r_hat = -tasa_variacion if tasa_variacion < 0 else 0.0
        return round(float(r_hat), 3)

    def calcular_tendencias_multiventana(
        self,
        zona_id: str,
        ventanas_horas: Tuple[float, ...] = (1.0, 3.0, 6.0),
    ) -> Dict[str, Dict[str, Optional[float]]]:
        """Etapa E6: Calcula pendientes OLS d(theta)/dt y coeficiente R^2 en ventanas de 1h, 3h y 6h."""
        df = self.preparar_series_remuestreadas(zona_id)
        resultado: Dict[str, Dict[str, Optional[float]]] = {}
        if df.empty or "humedad_suelo" not in df.columns or len(df) < 2:
            for vh in ventanas_horas:
                clave = f"{int(vh)}h" if float(vh).is_integer() else f"{vh}h"
                resultado[clave] = {
                    "pendiente_pct_h": None,
                    "tasa_secado_r_hat": None,
                    "r2": None,
                    "n_muestras": 0,
                }
            return resultado

        ahora = df.index[-1]
        for vh in ventanas_horas:
            clave = f"{int(vh)}h" if float(vh).is_integer() else f"{vh}h"
            inicio = ahora - pd.Timedelta(hours=float(vh))
            sub = df[df.index >= inicio]["humedad_suelo"].dropna()
            n = len(sub)
            if n < 2:
                resultado[clave] = {
                    "pendiente_pct_h": None,
                    "tasa_secado_r_hat": None,
                    "r2": None,
                    "n_muestras": n,
                }
                continue

            t_horas = np.array([(ts - sub.index[0]).total_seconds() / 3600.0 for ts in sub.index], dtype=float)
            y_vals = sub.values.astype(float)
            span_h = float(t_horas[-1] - t_horas[0])
            if span_h <= 0.05:
                resultado[clave] = {
                    "pendiente_pct_h": None,
                    "tasa_secado_r_hat": None,
                    "r2": None,
                    "n_muestras": n,
                }
                continue

            t_mean = float(np.mean(t_horas))
            y_mean = float(np.mean(y_vals))
            ss_tt = float(np.sum((t_horas - t_mean) ** 2))
            ss_ty = float(np.sum((t_horas - t_mean) * (y_vals - y_mean)))
            ss_yy = float(np.sum((y_vals - y_mean) ** 2))

            pendiente = ss_ty / ss_tt if ss_tt > 1e-12 else 0.0
            r2 = (ss_ty ** 2) / (ss_tt * ss_yy) if (ss_tt > 1e-12 and ss_yy > 1e-12) else 1.0
            r_hat = max(0.0, -pendiente)
            resultado[clave] = {
                "pendiente_pct_h": round(float(pendiente), 4),
                "tasa_secado_r_hat": round(float(r_hat), 4),
                "r2": round(float(max(0.0, min(1.0, r2))), 4),
                "n_muestras": n,
            }

        return resultado

    def calcular_indicador_estabilidad(self, zona: ZonaCultivo) -> float:
        """Calcula el indicador formal de estabilidad hídrica E (Ecuación 5).
        
        E = (Tiempo en [Hmin, Hmax] / Tiempo total) * 100
        """
        df = self.obtener_dataframe_zona(zona.zona_id)
        if df.empty or "humedad_suelo" not in df.columns:
            return 100.0

        serie = df["humedad_suelo"].dropna()
        if len(serie) == 0:
            return 100.0

        en_rango = (serie >= zona.h_min) & (serie <= zona.h_max)
        porcentaje_estabilidad = (en_rango.sum() / len(serie)) * 100.0
        return round(float(porcentaje_estabilidad), 2)

    def preparar_dataset_modelo_numerico(self, zona_id: str) -> pd.DataFrame:
        """Construye las variables de entrada y objetivo para el Gradient Boosting (Sección 10.3 y 11.1).
        
        Entradas:
        - humedad: Humedad del suelo en el instante t (%)
        - temperatura: Temperatura ambiental en t (°C)
        - luminosidad: Luminosidad en t (relativa o ADC)
        - hora_del_dia: Hora en [0, 23]
        - minutos_desde_ultimo_riego: Tiempo transcurrido desde el último riego
        
        Variable Objetivo (Target):
        - caida_humedad_1h: Pérdida neta de humedad en los siguientes 60 minutos (tasa r)
        """
        df = self.preparar_series_remuestreadas(zona_id, freq="10min")
        if df.empty or len(df) < 7:  # Mínimo 1 hora de muestras de 10 min
            return pd.DataFrame()

        # Requerir columna esencial humedad_suelo sin inventar valores ficticios
        if "humedad_suelo" not in df.columns or df["humedad_suelo"].dropna().empty:
            return pd.DataFrame()
        for col in ("temperatura", "luminosidad"):
            if col not in df.columns:
                df[col] = 25.0 if col == "temperatura" else 0.5

        data = df.copy()

        # 1. Feature: hora del día
        data["hora_del_dia"] = data.index.hour + (data.index.minute / 60.0)

        # 2. Feature: minutos desde último riego (estimado a partir de la serie o repositorio)
        eventos = self.repositorio.obtener_eventos_riego(zona_id, limite=50)
        tiempos_eventos = [pd.to_datetime(e["fecha_hora"], utc=True) for e in eventos]

        minutos_ultimo = []
        for ts in data.index:
            anteriores = [t for t in tiempos_eventos if t <= ts]
            if anteriores:
                delta_m = (ts - max(anteriores)).total_seconds() / 60.0
            else:
                delta_m = 999.0
            minutos_ultimo.append(min(1440.0, delta_m))

        data["minutos_desde_ultimo_riego"] = minutos_ultimo

        # 3. Variable Objetivo: Caída de humedad en la hora siguiente (6 pasos de 10 min)
        # caida = humedad(t) - humedad(t + 1 hora)
        humedad_futura = data["humedad_suelo"].shift(-6)
        data["caida_humedad_1h"] = data["humedad_suelo"] - humedad_futura

        # Eliminar NaNs resultantes del shift
        dataset_final = data.dropna(subset=["caida_humedad_1h"]).copy()

        # Asegurar que la tasa objetivo no sea negativa debido a perturbaciones no filtradas
        dataset_final["caida_humedad_1h"] = dataset_final["caida_humedad_1h"].clip(lower=0.0)

        return dataset_final[[
            "humedad_suelo",
            "temperatura",
            "luminosidad",
            "hora_del_dia",
            "minutos_desde_ultimo_riego",
            "caida_humedad_1h"
        ]]
