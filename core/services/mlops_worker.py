"""Servicio MLOps para Reentrenamiento Continuo y Hot-Reload del Modelo de Secado.
Conforme a la Fase D de maduración técnica del sistema.
Monitorea la acumulación de datos en SQLite operativa.db, evalúa candidatos y actualiza
el modelo de Gradient Boosting en caliente ('hot-reload') sin interrumpir la operación del sistema.
"""
from datetime import datetime, timezone
import logging
import math
import os
import threading
import time
from typing import Any, Dict, List, Optional

import pandas as pd

from core.services.analysis_service import AnalisisHistorico
from infrastructure.persistence import RepositorioOperativo
from intelligence.drying_rate_model import FEATURE_NAMES, ModeloTasaSecado

logger = logging.getLogger("MLOpsWorker")


class MLOpsWorker:
    """Orquestador de MLOps continuo para el ciclo de vida del modelo de desecación."""

    def __init__(
        self,
        repositorio: RepositorioOperativo,
        modelo_en_memoria: Optional[ModeloTasaSecado] = None,
        model_path: str = "data/drying_model.joblib",
        min_muestras_requeridas: int = 30,
        umbral_min_r2: float = 0.70,
        intervalo_chequeo_segundos: float = 3600.0,
        ratio_train: float = 0.8,
    ):
        self.repositorio = repositorio
        self.modelo_en_memoria = modelo_en_memoria
        self.model_path = model_path
        self.min_muestras = min_muestras_requeridas
        self.umbral_min_r2 = umbral_min_r2
        self.intervalo_chequeo = intervalo_chequeo_segundos
        self.ratio_train = ratio_train

        self.analisis = AnalisisHistorico(repositorio=self.repositorio)
        self.historial_reentrenamientos: List[Dict[str, Any]] = []

        # Control de hilo en segundo plano
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self):
        """Inicia el trabajador en segundo plano como demonio."""
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._bucle_monitoreo,
            daemon=True,
            name="MLOps-RetrainingWorker",
        )
        self._thread.start()
        logger.info(
            f"[MLOpsWorker] Servicio de MLOps iniciado. Verificación cada {self.intervalo_chequeo:.0f}s."
        )

    def stop(self):
        """Detiene el hilo en segundo plano de forma segura."""
        self._running = False
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("[MLOpsWorker] Servicio de MLOps detenido.")

    def ejecutar_ciclo_reentrenamiento(
        self,
        zona_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Ejecuta un ciclo completo de reentrenamiento, validación de métricas y hot-reload.
        
        Pasos:
        1. Ingesta y filtrado de dataset histórico desde SQLite mediante AnalisisHistorico.
        2. Entrenamiento de un modelo candidato (GradientBoostingRegressor) con partición temporal.
        3. Evaluación de métricas (R2, MSE, RMSE).
        4. Guardrail de calidad: Solo promueve si R2 >= umbral_min_r2.
        5. Hot-reload en disco y en memoria sin reiniciar el servicio.
        """
        id_zona = zona_id or self._determinar_zona_principal()
        if not id_zona:
            return {
                "reentrenado": False,
                "promovido": False,
                "motivo": "No se encontraron zonas de cultivo activas en el repositorio.",
            }

        dataset = self.analisis.preparar_dataset_modelo_numerico(id_zona)
        if dataset.empty or len(dataset) < self.min_muestras:
            logger.info(
                f"[MLOpsWorker] Datos insuficientes para reentrenamiento en zona '{id_zona}': "
                f"{len(dataset)}/{self.min_muestras} muestras necesarias."
            )
            return {
                "reentrenado": False,
                "promovido": False,
                "motivo": f"Muestras insuficientes ({len(dataset)}/{self.min_muestras})",
                "n_muestras": len(dataset),
            }

        logger.info(
            f"[MLOpsWorker] Iniciando reentrenamiento con {len(dataset)} muestras de campo para zona '{id_zona}'."
        )

        # Entrenar modelo candidato en memoria sin sobreescribir el disco aún
        candidato = ModeloTasaSecado(model_file_path=None)
        try:
            metricas_candidato = candidato.entrenar(dataset, ratio_train=self.ratio_train)
        except Exception as e:
            logger.error(f"[MLOpsWorker] Error entrenando modelo candidato: {e}")
            return {
                "reentrenado": False,
                "promovido": False,
                "motivo": f"Excepción en entrenamiento: {e}",
            }

        r2_candidato = metricas_candidato.get("r2", -1.0)
        mse_candidato = metricas_candidato.get("mse", 999.0)
        rmse_candidato = math.sqrt(mse_candidato)

        # Guardrail de promoción: debe alcanzar el umbral mínimo de R2
        promovido = False
        motivo_promocion = ""

        # Comparar con métricas del modelo actual si existen
        r2_actual = -1.0
        if self.modelo_en_memoria and self.modelo_en_memoria.metricas_evaluacion:
            r2_actual = self.modelo_en_memoria.metricas_evaluacion.get("r2", -1.0)

        if r2_candidato >= self.umbral_min_r2:
            # Si supera el umbral y no degrada significativamente el modelo actual
            if r2_actual < 0 or r2_candidato >= (r2_actual - 0.05):
                promovido = True
                motivo_promocion = (
                    f"R2 candidato ({r2_candidato:.4f}) supera umbral mínimo ({self.umbral_min_r2:.2f}) "
                    f"con RMSE={rmse_candidato:.4f}%/h."
                )
            else:
                motivo_promocion = (
                    f"R2 candidato ({r2_candidato:.4f}) es inferior al modelo actual ({r2_actual:.4f})."
                )
        else:
            motivo_promocion = (
                f"R2 candidato ({r2_candidato:.4f}) no alcanza el umbral mínimo requerido ({self.umbral_min_r2:.2f})."
            )

        registro_resultado = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "zona_id": id_zona,
            "n_muestras": len(dataset),
            "reentrenado": True,
            "promovido": promovido,
            "motivo": motivo_promocion,
            "r2_candidato": r2_candidato,
            "mse_candidato": mse_candidato,
            "rmse_candidato": round(rmse_candidato, 4),
            "r2_anterior": r2_actual,
        }
        self.historial_reentrenamientos.append(registro_resultado)

        if promovido:
            # 1. Guardar nuevo modelo serializado a disco
            os.makedirs(os.path.dirname(os.path.abspath(self.model_path)), exist_ok=True)
            candidato.guardar_modelo(self.model_path)
            logger.info(f"[MLOpsWorker] Nuevo modelo serializado en '{self.model_path}'.")

            # 2. Hot-Reload en memoria del modelo activo
            if self.modelo_en_memoria:
                self.modelo_en_memoria.cargar_modelo(self.model_path)
                logger.info(
                    "[MLOpsWorker] Hot-Reload completado exitosamente en el ModeloTasaSecado en memoria."
                )

        logger.info(f"[MLOpsWorker] Ciclo finalizado. Promovido={promovido}. {motivo_promocion}")
        return registro_resultado

    def _determinar_zona_principal(self) -> Optional[str]:
        """Obtiene el ID de la primera zona configurada en el repositorio."""
        zonas = self.repositorio.listar_zonas()
        if zonas:
            return zonas[0].zona_id
        return None

    def _bucle_monitoreo(self):
        """Hilo de fondo que evalúa periódicamente la telemetría acumulada."""
        while self._running:
            # Espera no bloqueante cancelable por self._stop_event
            if self._stop_event.wait(timeout=self.intervalo_chequeo):
                break
            try:
                self.ejecutar_ciclo_reentrenamiento()
            except Exception as e:
                logger.error(f"[MLOpsWorker] Error inesperado en ciclo periódico: {e}")
