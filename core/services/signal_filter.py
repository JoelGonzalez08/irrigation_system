"""Servicio de Filtrado Digital y Compensación Edafológica de Señales de Telemetría.
Conforme a la Fase A de maduración técnica del sistema.
Combina:
1. Filtro Hampel para rechazo de anomalías y ruido impulsivo de alta frecuencia.
2. Compensación de deriva térmica del sensor capacitivo (beta = 0.18 %/°C).
3. Filtro de Kalman unidimensional para estimación óptima del contenido volumétrico de agua.
"""
from collections import deque
import logging
import math
from typing import Deque, List, Optional, Tuple

import numpy as np

logger = logging.getLogger("SignalFilter")


class FiltroKalman1D:
    """Filtro de Kalman lineal de una dimensión para estimación óptima del estado de humedad."""

    def __init__(self, q_proceso: float = 0.05, r_medicion: float = 1.8):
        """
        Args:
            q_proceso: Varianza del proceso (dinámica lenta de secado natural del sustrato).
            r_medicion: Varianza del ruido de medición del ADC (ruido electromagnético ESP32/Wi-Fi).
        """
        self.q = float(q_proceso)
        self.r = float(r_medicion)
        self.x_est: Optional[float] = None  # Estado estimado actual
        self.p_cov: float = 1.0             # Covarianza del error de estimación

    def actualizar(self, z_medicion: float, delta_rapido_esperado: bool = False) -> float:
        """Actualiza la estimación incorporando una nueva medición.
        
        Args:
            z_medicion: Lectura observada por el sensor.
            delta_rapido_esperado: True si la bomba está activa (aumenta transitoriamente Q para seguir el pulso).
        """
        if self.x_est is None:
            self.x_est = float(z_medicion)
            self.p_cov = 1.0
            return self.x_est

        # Si hay inyección de agua por bomba, la dinámica física se acelera transitoriamente
        q_efectivo = self.q * 10.0 if delta_rapido_esperado else self.q

        # 1. Paso de Predicción (A priori)
        x_pred = self.x_est
        p_pred = self.p_cov + q_efectivo

        # 2. Ganancia de Kalman
        k_gain = p_pred / (p_pred + self.r)

        # 3. Paso de Corrección / Actualización (A posteriori)
        self.x_est = x_pred + k_gain * (z_medicion - x_pred)
        self.p_cov = (1.0 - k_gain) * p_pred

        return round(float(self.x_est), 2)

    def reset(self, valor_inicial: Optional[float] = None):
        """Restablece el estado del filtro."""
        self.x_est = float(valor_inicial) if valor_inicial is not None else None
        self.p_cov = 1.0


class CompensadorTermico:
    """Compensa la deriva de la constante dieléctrica del sensor capacitivo por temperatura."""

    def __init__(self, beta_coef: float = 0.18, temp_referencia_c: float = 25.0):
        """
        Args:
            beta_coef: Coeficiente empírico de deriva (% de humedad por °C de desviación).
            temp_referencia_c: Temperatura estándar de referencia (°C).
        """
        self.beta = beta_coef
        self.t_ref = temp_referencia_c

    def compensar(self, humedad_raw: float, temperatura_c: float) -> float:
        """Aplica la corrección térmica: H_comp = H_raw - beta * (T - T_ref)."""
        delta_temp = temperatura_c - self.t_ref
        h_comp = humedad_raw - (self.beta * delta_temp)
        # Bounding en rango físico válido [0.0, 100.0]
        return max(0.0, min(100.0, round(float(h_comp), 2)))


class DetectorAnomaliasHampel:
    """Detector de picos y outliers espurios basado en la mediana absoluta de desviaciones (MAD)."""

    def __init__(self, tamano_ventana: int = 7, umbral_sigmas: float = 3.0, salto_maximo: float = 16.0):
        self.ventana: Deque[float] = deque(maxlen=tamano_ventana)
        self.tamano_ventana = tamano_ventana
        self.umbral_sigmas = umbral_sigmas
        self.salto_maximo = salto_maximo

    def procesar(self, valor: float, permitir_salto_positivo: bool = False) -> Tuple[float, bool]:
        """Evalúa si el valor es un outlier.
        
        Retorna (valor_limpio, es_outlier).
        """
        if len(self.ventana) < 3:
            self.ventana.append(valor)
            return valor, False

        mediana = float(np.median(self.ventana))
        desviaciones = [abs(x - mediana) for x in self.ventana]
        mad = float(np.median(desviaciones))
        sigma_est = 1.4826 * mad

        # Salto respecto a la última muestra válida
        ultimo_valor = self.ventana[-1]
        salto = valor - ultimo_valor

        es_outlier = False

        # Si la bomba no está activa, saltos abruptos (> salto_maximo) son espurios
        if not permitir_salto_positivo and abs(salto) > self.salto_maximo:
            es_outlier = True
        elif sigma_est > 0.05 and abs(valor - mediana) > (self.umbral_sigmas * sigma_est):
            # Salto impulsivo frente al historial
            if not (permitir_salto_positivo and salto > 0):
                es_outlier = True

        if es_outlier:
            logger.warning(
                f"[FiltroHampel] Outlier detectado: valor crudo={valor:.1f}%, "
                f"mediana={mediana:.1f}%. Sustituyendo por mediana."
            )
            valor_corregido = mediana
        else:
            valor_corregido = valor
            self.ventana.append(valor)

        return valor_corregido, es_outlier

    def reset(self):
        self.ventana.clear()


class FiltroEdafolico:
    """Procesador integral de señal para humedad de suelo en entornos IoT de campo."""

    def __init__(
        self,
        beta_termico: float = 0.18,
        temp_referencia: float = 25.0,
        q_kalman: float = 0.05,
        r_kalman: float = 1.8,
        tamano_ventana_hampel: int = 7
    ):
        self.compensador = CompensadorTermico(beta_coef=beta_termico, temp_referencia_c=temp_referencia)
        self.detector_hampel = DetectorAnomaliasHampel(tamano_ventana=tamano_ventana_hampel)
        self.kalman = FiltroKalman1D(q_proceso=q_kalman, r_medicion=r_kalman)

    def filtrar_lectura(
        self,
        humedad_raw: float,
        temperatura_c: float = 25.0,
        bomba_activa: bool = False
    ) -> Tuple[float, bool]:
        """Ejecuta el pipeline completo: Hampel -> Compensación Térmica -> Kalman 1D.
        
        Args:
            humedad_raw: Porcentaje de humedad reportado por el ADC.
            temperatura_c: Temperatura ambiental o del sustrato.
            bomba_activa: True si el actuador de riego está encendido en este instante.
            
        Returns:
            Tuple[float, bool]: (humedad_filtrada, fue_outlier_corregido)
        """
        # 1. Detección y supresión de outliers espurios
        hum_sin_outlier, fue_outlier = self.detector_hampel.procesar(
            humedad_raw, permitir_salto_positivo=bomba_activa
        )

        # 2. Compensación de deriva por temperatura
        hum_compensada = self.compensador.compensar(hum_sin_outlier, temperatura_c)

        # 3. Filtrado de Kalman unidimensional
        hum_filtrada = self.kalman.actualizar(hum_compensada, delta_rapido_esperado=bomba_activa)

        return hum_filtrada, fue_outlier

    def reset(self):
        """Restablece los filtros para reiniciar calibración o sesión."""
        self.detector_hampel.reset()
        self.kalman.reset()
