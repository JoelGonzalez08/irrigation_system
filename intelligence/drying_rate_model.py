"""Modelo Numérico de Tasa de Secado del Suelo con Gradient Boosting (scikit-learn).
Conforme a las especificaciones de las Secciones 9.4, 10.3 y 11.1 del informe de ingeniería.
"""
import hashlib
import logging
import os
from typing import Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_squared_error, r2_score

logger = logging.getLogger("ModeloTasaSecado")

FEATURE_NAMES = [
    "humedad_suelo",
    "temperatura",
    "luminosidad",
    "hora_del_dia",
    "minutos_desde_ultimo_riego"
]


class ModeloTasaSecado:
    """Estima la tasa de pérdida de humedad r_hat (%/h) y proyecta el tiempo al umbral crítico tumbral."""

    def __init__(self, model_file_path: Optional[str] = "data/drying_model.joblib"):
        self.model_path = model_file_path
        self.modelo: Optional[GradientBoostingRegressor] = None
        self.entrenado: bool = False
        self.metricas_evaluacion: Dict[str, float] = {}

        # Intentar cargar modelo previamente guardado si existe
        if self.model_path and os.path.exists(self.model_path):
            self.cargar_modelo(self.model_path)

    def entrenar(
        self,
        df_dataset: pd.DataFrame,
        ratio_train: float = 0.8
    ) -> Dict[str, float]:
        """Entrena el regresor con partición estrictamente temporal (sin shuffle) para evitar fuga del futuro."""
        if df_dataset.empty or len(df_dataset) < 10:
            raise ValueError("Dataset insuficiente para entrenar el modelo numérico (mínimo 10 muestras).")

        # Verificar columnas requeridas
        for f in FEATURE_NAMES:
            if f not in df_dataset.columns:
                raise ValueError(f"Falta la variable predictora requerida: {f}")
        if "caida_humedad_1h" not in df_dataset.columns:
            raise ValueError("Falta la variable objetivo: caida_humedad_1h")

        X = df_dataset[FEATURE_NAMES].values
        y = df_dataset["caida_humedad_1h"].values

        # Partición estrictamente temporal
        split_idx = int(len(X) * ratio_train)
        X_train, X_test = X[:split_idx], X[split_idx:]
        y_train, y_test = y[:split_idx], y[split_idx:]

        # Configuración del Gradient Boosting Regressor (Friedman, 2001)
        self.modelo = GradientBoostingRegressor(
            n_estimators=100,
            learning_rate=0.08,
            max_depth=3,
            min_samples_split=4,
            random_state=42
        )
        self.modelo.fit(X_train, y_train)

        # Evaluación en partición de prueba (datos futuros)
        if len(X_test) > 0:
            y_pred = self.modelo.predict(X_test)
            mse = float(mean_squared_error(y_test, y_pred))
            r2 = float(r2_score(y_test, y_pred))
        else:
            mse, r2 = 0.0, 1.0

        self.entrenado = True
        self.metricas_evaluacion = {"mse": round(mse, 4), "r2": round(r2, 4), "n_muestras": len(df_dataset)}
        logger.info(f"Modelo de Tasa de Secado entrenado. Muestras: {len(df_dataset)} | MSE: {mse:.4f} | R2: {r2:.4f}")

        # Guardar en disco si aplica
        if self.model_path:
            self.guardar_modelo(self.model_path)

        return self.metricas_evaluacion

    def predecir_tasa(
        self,
        humedad_suelo: float,
        temperatura: float,
        luminosidad: float,
        hora_del_dia: float,
        minutos_desde_ultimo_riego: float
    ) -> float:
        """Estima la tasa de secado r_hat (%/h). Si el modelo aún no está entrenado, usa estimación física."""
        if self.entrenado and self.modelo is not None:
            # Entrada con el orden estricto de variables
            X_in = np.array([[
                humedad_suelo,
                temperatura,
                luminosidad,
                hora_del_dia,
                minutos_desde_ultimo_riego
            ]])
            r_pred = float(self.modelo.predict(X_in)[0])
            return max(0.0, round(r_pred, 3))

        # Heurística termodinámica base para arranque en frío (Cold Start)
        # Pérdida natural acelerada por temperatura y radiación lumínica
        factor_temp = max(0.2, (temperatura - 18.0) / 15.0)
        factor_luz = max(0.1, luminosidad if luminosidad <= 1.0 else (luminosidad / 1000.0))
        r_heuristico = 0.45 * factor_temp * (0.8 + 0.5 * factor_luz)
        return max(0.0, round(r_heuristico, 3))

    def predecir_tiempo_al_umbral(
        self,
        humedad_actual: float,
        humedad_critica_hc: float,
        temperatura: float,
        luminosidad: float,
        hora_del_dia: float,
        minutos_desde_ultimo_riego: float
    ) -> Optional[float]:
        """Calcula el tiempo estimado en minutos hasta alcanzar la humedad crítica Hc (Ecuación 3).
        
        tumbral = ((Ha - Hc) / r_hat) * 60
        Regla del informe: Si r_hat <= 0.01 no se proyecta secado y retorna None.
        """
        r_hat = self.predecir_tasa(
            humedad_suelo=humedad_actual,
            temperatura=temperatura,
            luminosidad=luminosidad,
            hora_del_dia=hora_del_dia,
            minutos_desde_ultimo_riego=minutos_desde_ultimo_riego
        )

        # Regla de corte de la Sección 9.4: r_hat <= 0.01
        if r_hat <= 0.01:
            return None

        if humedad_actual <= humedad_critica_hc:
            return 0.0

        t_minutos = ((humedad_actual - humedad_critica_hc) / r_hat) * 60.0
        return round(float(t_minutos), 1)

    @staticmethod
    def calcular_sha256(path: str) -> str:
        """Calcula el digest SHA-256 hexadecimal de un archivo en disco."""
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @classmethod
    def verificar_hash_modelo(cls, path: str) -> bool:
        """Verifica la integridad criptográfica SHA-256 del artefacto joblib frente a su archivo .sha256."""
        hash_file = f"{path}.sha256"
        if not os.path.exists(path):
            return False
        if not os.path.exists(hash_file):
            return True
        try:
            esperado = open(hash_file, "r", encoding="utf-8").read().strip().split()[0]
            actual = cls.calcular_sha256(path)
            return actual.lower() == esperado.lower()
        except Exception as e:
            logger.error(f"Error verificando SHA-256 de {path}: {e}")
            return False

    def guardar_modelo(self, path: str):
        """Serializa el modelo a disco junto con su firma de integridad SHA-256."""
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        joblib.dump({"modelo": self.modelo, "metricas": self.metricas_evaluacion}, path)
        digest = self.calcular_sha256(path)
        with open(f"{path}.sha256", "w", encoding="utf-8") as f:
            f.write(f"{digest}  {os.path.basename(path)}\n")
        logger.info(f"Modelo guardado en: {path} (SHA-256: {digest[:12]}...)")

    def cargar_modelo(self, path: str, verificar_integridad: bool = True):
        """Carga el modelo serializado tras validar su integridad SHA-256."""
        try:
            if verificar_integridad and not self.verificar_hash_modelo(path):
                raise ValueError(f"Verificación de integridad SHA-256 fallida para el modelo: {path}")
            data = joblib.load(path)
            self.modelo = data["modelo"]
            self.metricas_evaluacion = data.get("metricas", {})
            self.entrenado = True
            logger.info(f"Modelo cargado desde: {path}")
        except Exception as e:
            self.modelo = None
            self.entrenado = False
            logger.warning(f"No se pudo cargar el modelo desde {path}: {e}")
