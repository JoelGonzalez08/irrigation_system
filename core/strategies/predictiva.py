"""Estrategia de Riego Predictivo Inteligente (Nivel 3 con Compuerta Determinista y Fallback a Nivel 2)."""
import logging
from typing import Optional, Protocol
from core.models.zona_cultivo import ZonaCultivo
from .base import ContextoEvaluacion, DecisionRiego, EstrategiaRiego
from .umbral_fijo import EstrategiaUmbralFija

logger = logging.getLogger("EstrategiaPredictiva")


class IAgentePredictivo(Protocol):
    """Protocolo / Interfaz que desacopla la estrategia del Agente RAG concreto."""
    def predecir_demanda(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        ...


class EstrategiaPredictiva(EstrategiaRiego):
    """Estrategia predictiva que evalúa la compuerta determinista Nivel 3 y cae de forma segura al Nivel 2."""

    def __init__(
        self,
        agente_predictivo: Optional[IAgentePredictivo] = None,
        estrategia_fallback: Optional[EstrategiaUmbralFija] = None,
        umbral_anticipacion_humedad: float = 45.0,
        tasa_desecacion_alerta: float = 1.5,
        zona: Optional[ZonaCultivo] = None
    ):
        super().__init__(tipo="PREDICTIVA_RAG")
        self.zona = zona
        self.agente_predictivo = agente_predictivo
        self.estrategia_fallback = estrategia_fallback or EstrategiaUmbralFija(
            umbral_minimo=zona.theta_umbral_pct if zona else 40.0,
            zona=zona
        )
        self.umbral_anticipacion = umbral_anticipacion_humedad
        self.tasa_alerta = tasa_desecacion_alerta

    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Evalúa proactivamente respetando bloqueo de saturación y el contrato de diagnóstico."""
        # 0. Bloqueo determinista de saturación o calidad inválida
        if contexto.calidad_lectura == "INVALIDA":
            return DecisionRiego(
                requiere_riego=False,
                motivo="SIN_DATO_VALIDO: lectura inválida descartada.",
                estrategia=self.tipo,
                codigo_decision="SIN_DATO_VALIDO",
            )

        lim_sat = self.zona.theta_sat_pct if self.zona else 40.0
        if self.zona is not None and contexto.humedad_suelo > lim_sat:
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"BLOQUEO_SATURACION: humedad ({contexto.humedad_suelo:.1f}%) > {lim_sat:.1f}%.",
                estrategia=self.tipo,
                codigo_decision="BLOQUEO_SATURACION",
            )

        # 1. Si viene un contrato de diagnóstico precalculado (Tarea 4) y no invoca Nivel 3,
        # resolver directamente con la decisión determinista de Nivel 2
        if contexto.diagnostico is not None and not contexto.diagnostico.get("invoca_nivel3", False):
            dec_n2 = self.estrategia_fallback.evaluar(contexto)
            return DecisionRiego(
                requiere_riego=dec_n2.requiere_riego,
                duracion_segundos=dec_n2.duracion_segundos,
                volumen_ml=dec_n2.volumen_ml,
                motivo=f"[Nivel 2 Determinista: {contexto.diagnostico.get('decision_nivel2')}] {dec_n2.motivo}",
                estrategia=dec_n2.estrategia if dec_n2.requiere_riego else self.tipo,
                codigo_decision=contexto.diagnostico.get("decision_nivel2", dec_n2.codigo_decision),
                pulsos_fraccionados_s=dec_n2.pulsos_fraccionados_s,
                volumen_total_reposicion_ml=dec_n2.volumen_total_reposicion_ml,
            )

        # 2. Si existe un agente predictivo conectado, intenta resolver por Nivel 3
        if self.agente_predictivo:
            try:
                decision = self.agente_predictivo.predecir_demanda(contexto)
                if decision:
                    return decision
            except Exception as e:
                logger.error(f"Fallo en Agente Predictivo: {e}. Activando fallback a umbral fijo (Nivel 2).")

        # 3. Análisis heurístico de tendencias si el agente aún no está codificado/conectado
        if contexto.tasa_desecacion_estimada is not None and contexto.tasa_desecacion_estimada >= self.tasa_alerta:
            if contexto.humedad_suelo <= self.umbral_anticipacion:
                if self.zona and self.zona.h_max <= 25.0:
                    dur_opt, vol_opt = self.zona.calcular_dosis_optima(contexto.humedad_suelo)
                    duracion = dur_opt if dur_opt > 0 else self.zona.t_min
                    vol = vol_opt if vol_opt > 0 else self.zona.calcular_volumen(duracion)
                else:
                    duracion = min(self.zona.t_max, max(self.zona.t_min, 12)) if self.zona else 12
                    vol = self.zona.calcular_volumen(duracion) if self.zona else 300.0
                return DecisionRiego(
                    requiere_riego=True,
                    duracion_segundos=duracion,
                    volumen_ml=vol,
                    motivo=(
                        f"Anticipación predictiva: desecación acelerada ({contexto.tasa_desecacion_estimada:.2f}%/h) "
                        f"con humedad actual en {contexto.humedad_suelo:.1f}%."
                    ),
                    estrategia=self.tipo,
                    codigo_decision="REGAR",
                    pulsos_fraccionados_s=(float(duracion),),
                    volumen_total_reposicion_ml=vol,
                )

        # 4. Fallback seguro a umbral fijo (Nivel 2)
        decision_fallback = self.estrategia_fallback.evaluar(contexto)
        return DecisionRiego(
            requiere_riego=decision_fallback.requiere_riego,
            duracion_segundos=decision_fallback.duracion_segundos,
            volumen_ml=decision_fallback.volumen_ml,
            motivo=f"[Fallback Convencional] {decision_fallback.motivo}",
            estrategia="FALLBACK_UMBRAL_CONVENCIONAL",
            codigo_decision=decision_fallback.codigo_decision,
            pulsos_fraccionados_s=decision_fallback.pulsos_fraccionados_s,
            volumen_total_reposicion_ml=decision_fallback.volumen_total_reposicion_ml,
        )


def construir_estrategia_predictiva_integrada(
    repositorio: Optional[object] = None,
    zona: Optional[ZonaCultivo] = None,
    aplicar_cooldown: bool = False,
) -> EstrategiaPredictiva:
    """Construye e inicializa una EstrategiaPredictiva completamente cableada con el Agente Nivel 3.

    Integra:
    - Motor RAG de 3 capas con base vectorial activa (SQLite o Supabase pgvector).
    - Arnés determinista de 9 herramientas (FAO-56, Saxton & Rawls 2006, Open-Meteo en vivo).
    - Agente Google Gemini (gemini-2.0-flash) con fallback local offline garantizado.
    """
    from config import settings
    from core.services import AnalisisHistorico
    from infrastructure.persistence import RepositorioConocimiento, RepositorioOperativo
    from intelligence import (
        AgenteGeminiPredictivo,
        ArnesHerramientasAgente,
        ModeloTasaSecado,
        OpenMeteoClient,
        RAGEngine,
    )

    repo_op = repositorio or RepositorioOperativo(
        db_path=settings.DB_OPERATIVA_PATH,
        enable_wal=settings.SQLITE_ENABLE_WAL,
    )
    repo_con = RepositorioConocimiento(settings.DB_CONOCIMIENTO_PATH)
    rag = RAGEngine(repo_con)
    rag.cargar_corpus_predeterminado()
    arnes = ArnesHerramientasAgente(
        rag_engine=rag,
        analisis_historico=AnalisisHistorico(repo_op),
        modelo_tasa_secado=ModeloTasaSecado(model_file_path=None),
        weather_client=OpenMeteoClient(timeout_seconds=1.5),
    )
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo_op,
        aplicar_cooldown=aplicar_cooldown,
    )
    return EstrategiaPredictiva(agente_predictivo=agente, zona=zona)

