"""Estrategia de Riego Predictivo Inteligente (Nivel 2 y 3 - Decisión Proactiva y RAG)."""
import logging
from typing import Optional, Protocol
from .base import EstrategiaRiego, ContextoEvaluacion, DecisionRiego
from .umbral_fijo import EstrategiaUmbralFija

logger = logging.getLogger("EstrategiaPredictiva")


class IAgentePredictivo(Protocol):
    """Protocolo / Interfaz que desacopla la estrategia del Agente RAG concreto."""
    def predecir_demanda(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        ...


class EstrategiaPredictiva(EstrategiaRiego):
    """Estrategia predictiva con soporte de fallback automático ante fallos de IA."""

    def __init__(
        self,
        agente_predictivo: Optional[IAgentePredictivo] = None,
        estrategia_fallback: Optional[EstrategiaUmbralFija] = None,
        umbral_anticipacion_humedad: float = 45.0,  # Regar antes de que caiga a 40% si dH/dt es alta
        tasa_desecacion_alerta: float = 1.5         # % por hora de pérdida
    ):
        super().__init__(tipo="PREDICTIVA_RAG")
        self.agente_predictivo = agente_predictivo
        self.estrategia_fallback = estrategia_fallback or EstrategiaUmbralFija(umbral_minimo=40.0)
        self.umbral_anticipacion = umbral_anticipacion_humedad
        self.tasa_alerta = tasa_desecacion_alerta

    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Evalúa proactivamente mediante el agente inteligente, con fallback de contingencia."""
        # 1. Si existe un agente predictivo conectado, intenta resolver por IA/RAG
        if self.agente_predictivo:
            try:
                decision = self.agente_predictivo.predecir_demanda(contexto)
                if decision:
                    return decision
            except Exception as e:
                logger.error(f"Fallo en Agente Predictivo: {e}. Activando fallback a umbral fijo.")

        # 2. Análisis heurístico de tendencias si el agente no está disponible
        # Anticipación: si la humedad está cerca del umbral y la desecación es acelerada
        if contexto.tasa_desecacion_estimada is not None and contexto.tasa_desecacion_estimada >= self.tasa_alerta:
            if contexto.humedad_suelo <= self.umbral_anticipacion:
                return DecisionRiego(
                    requiere_riego=True,
                    duracion_segundos=12,
                    volumen_ml=300.0,
                    motivo=(
                        f"Anticipación predictiva: desecación acelerada ({contexto.tasa_desecacion_estimada:.2f}%/h) "
                        f"con humedad actual en {contexto.humedad_suelo:.1f}%."
                    ),
                    estrategia=self.tipo
                )

        # 3. Fallback seguro a umbral fijo
        decision_fallback = self.estrategia_fallback.evaluar(contexto)
        return DecisionRiego(
            requiere_riego=decision_fallback.requiere_riego,
            duracion_segundos=decision_fallback.duracion_segundos,
            volumen_ml=decision_fallback.volumen_ml,
            motivo=f"[Fallback Convencional] {decision_fallback.motivo}",
            estrategia="FALLBACK_UMBRAL_CONVENCIONAL"
        )
