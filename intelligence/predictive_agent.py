"""Agente de Decisión Predictivo con Razonamiento Basado en Evidencia y Guardrails Deterministas.
Conforme a las especificaciones de las Secciones 11.1, 11.4 y 11.5 del informe de ingeniería.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, Union

from core.models import ZonaCultivo
from core.strategies.base import ContextoEvaluacion, DecisionRiego
from infrastructure.persistence import RepositorioOperativo
from .agent_tools import (
    ArnesHerramientasAgente,
    ResultadoTerminalPropuesta,
    ResultadoTerminalSinEvidencia,
)

logger = logging.getLogger("AgentePredictivoRAG")


class AgentePredictivoRAG:
    """Motor de decisión que orquesta el arnés de herramientas y valida deterministamente las propuestas."""

    def __init__(
        self,
        arnes_herramientas: ArnesHerramientasAgente,
        repositorio_operativo: RepositorioOperativo,
        max_pasos_razonamiento: int = 6
    ):
        self.arnes = arnes_herramientas
        self.repositorio = repositorio_operativo
        self.max_pasos = max_pasos_razonamiento

    def predecir_demanda(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Punto de entrada compatible con el protocolo IAgentePredictivo del patrón Strategy."""
        zona = self._obtener_zona_activa()
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        self.arnes.reset_sesion()

        # Ejecutar bucle de decisión del agente acotado a 6 pasos (Sección 11.5)
        salida_terminal = self._ejecutar_ciclo_agente(contexto, zona, ahora)

        # 1. Si la salida terminal es "Declarar sin evidencia"
        if isinstance(salida_terminal, ResultadoTerminalSinEvidencia):
            logger.info(f"[Agente] Decisión: Sin evidencia suficiente ({salida_terminal.motivo}). Activando fallback.")
            self._auditar_decision(
                zona_id=zona.zona_id,
                requiere_riego=False,
                duracion=0,
                volumen=0.0,
                motivo=f"Sin evidencia suficiente: {salida_terminal.motivo}",
                fragmentos=[],
                estrategia="SIN_EVIDENCIA_FALLBACK"
            )
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"[Agente RAG: Sin evidencia] {salida_terminal.motivo}",
                estrategia="SIN_EVIDENCIA_FALLBACK"
            )

        # 2. Si la salida terminal es "Proponer riego" -> Someter a las 3 VALIDACIONES DETERMINISTAS (Sección 11.5)
        valida, motivo_error = self._validar_propuesta_determinista(salida_terminal, zona, ahora)
        if not valida:
            logger.warning(f"[Agente] Propuesta de riego RECHAZADA por guardrail de código: {motivo_error}")
            self._auditar_decision(
                zona_id=zona.zona_id,
                requiere_riego=False,
                duracion=salida_terminal.duracion_segundos,
                volumen=salida_terminal.volumen_ml,
                motivo=f"Rechazado por guardrail: {motivo_error}",
                fragmentos=salida_terminal.fragmentos_citados,
                estrategia="RECHAZO_DETERMINISTA"
            )
            # Al fallar la validación y agotar pasos, el código dispone: fallback seguro
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"[Rechazo de Guardrail] {motivo_error}",
                estrategia="RECHAZO_DETERMINISTA"
            )

        # 3. Propuesta aceptada y verificada
        logger.info(f"[Agente] Propuesta aceptada: {salida_terminal.duracion_segundos}s ({salida_terminal.justificacion})")
        self._auditar_decision(
            zona_id=zona.zona_id,
            requiere_riego=True,
            duracion=salida_terminal.duracion_segundos,
            volumen=salida_terminal.volumen_ml,
            motivo=salida_terminal.justificacion,
            fragmentos=salida_terminal.fragmentos_citados,
            estrategia="PREDICTIVA_RAG_ACEPTADA"
        )

        return DecisionRiego(
            requiere_riego=True,
            duracion_segundos=salida_terminal.duracion_segundos,
            volumen_ml=salida_terminal.volumen_ml,
            motivo=salida_terminal.justificacion,
            estrategia="PREDICTIVA_RAG"
        )

    def _ejecutar_ciclo_agente(
        self,
        contexto: ContextoEvaluacion,
        zona: ZonaCultivo,
        ahora: datetime
    ) -> Union[ResultadoTerminalPropuesta, ResultadoTerminalSinEvidencia]:
        """Motor de inferencia que orquesta el arnés de 6 herramientas."""
        hora_float = ahora.hour + (ahora.minute / 60.0)
        minutos_ultimo_riego = self.repositorio.minutos_desde_ultimo_riego(zona.zona_id)

        # Paso 1: Consultar tendencia de secado empírica (Herramienta 2)
        info_tendencia = self.arnes.consultar_tendencia(zona.zona_id)
        tasa_empirica = info_tendencia.get("tasa_desecacion_actual_pct_hora")

        # Paso 2: Proyectar tiempo hasta el umbral crítico Hc mediante el modelo numérico (Herramienta 3)
        info_umbral = self.arnes.predecir_tiempo_a_umbral(
            humedad_actual=contexto.humedad_suelo,
            humedad_critica_hc=zona.hc,
            temperatura=contexto.temperatura,
            luminosidad=contexto.luminosidad,
            hora_del_dia=hora_float,
            minutos_desde_ultimo_riego=minutos_ultimo_riego
        )
        t_umbral = info_umbral.get("tiempo_hasta_umbral_minutos")

        # Paso 3: Consultar pronóstico en vivo de lluvia y ET0 (Herramienta 4)
        pronostico = self.arnes.consultar_pronostico()
        prob_lluvia = pronostico.get("probabilidad_lluvia_max_pct", 0.0)

        # Paso 4: Recuperar evidencia agronómica relevante de FAO-56 para el cultivo (Herramienta 1)
        query_rag = f"coeficiente de cultivo Kc y requerimientos hidricos para {zona.especie}"
        fragmentos_encontrados = self.arnes.buscar_conocimiento(query_rag)
        ids_recuperados = [f["fragmento_id"] for f in fragmentos_encontrados]

        # Evaluación de evidencia
        # Caso A: Si la humedad ya está por debajo de Hc o en el límite y no va a llover fuertemente (> 70%)
        necesita_riego = False
        justificacion = ""

        if contexto.humedad_suelo <= (zona.hc + 3.0):
            necesita_riego = True
            justificacion = (
                f"Humedad del suelo ({contexto.humedad_suelo:.1f}%) en proximidad crítica de Hc ({zona.hc:.1f}%). "
                f"Tiempo proyectado al umbral: {t_umbral if t_umbral is not None else 0:.0f} min. "
                f"Probabilidad de lluvia externa: {prob_lluvia:.0f}%."
            )
        elif t_umbral is not None and t_umbral <= 75.0 and prob_lluvia < 50.0:
            necesita_riego = True
            justificacion = (
                f"Anticipación proactiva: modelo numérico proyecta alcanzar el umbral crítico Hc en {t_umbral:.0f} minutos "
                f"con tasa de secado estimada de {info_umbral.get('tasa_secado_proyectada_r_hat', 0):.2f}%/h."
            )

        if necesita_riego and ids_recuperados:
            # Calcular duración óptima volumétrica basada en déficit hídrico real (Fase B)
            duracion_optima, vol_ml = zona.calcular_dosis_optima(contexto.humedad_suelo)
            # Salida terminal 1 (Herramienta 5)
            return self.arnes.proponer_riego(
                zona=zona,
                duracion_segundos=duracion_optima,
                justificacion=justificacion,
                fragmentos_citados=ids_recuperados[:2],  # Citar fragmentos recuperados legítimos
                humedad_actual=contexto.humedad_suelo
            )

        # Si no hay certeza o el suelo está en rango óptimo sin riesgo
        if not necesita_riego:
            return self.arnes.declarar_sin_evidencia(
                f"Humedad actual ({contexto.humedad_suelo:.1f}%) estable. Tiempo al umbral: {t_umbral if t_umbral else 'No proyectado'} min."
            )

        # Si faltó evidencia agronómica (sin fragmentos)
        return self.arnes.declarar_sin_evidencia("Falta de fragmentos agronómicos suficientes que respalden la decisión.")

    def _validar_propuesta_determinista(
        self,
        propuesta: ResultadoTerminalPropuesta,
        zona: ZonaCultivo,
        ahora: datetime
    ) -> Tuple[bool, str]:
        """Ejecuta las tres validaciones deterministas obligatorias (Sección 11.5).
        
        Regla 1: Solo puede citar fragmentos recuperados en esa misma consulta.
        Regla 2: Duración entre t_min y t_max.
        Regla 3: Intervalo mínimo delta_min.
        """
        # --- REGLA 1: Citas legítimas recuperadas en esta sesión ---
        if not propuesta.fragmentos_citados:
            return False, "Política anti-alucinación: La propuesta no incluyó citas agronómicas justificativas."

        fragmentos_validos = set(self.arnes.fragmentos_recuperados_en_sesion.keys())
        for frag_id in propuesta.fragmentos_citados:
            if frag_id not in fragmentos_validos:
                return False, f"Política anti-alucinación violada: Fragmento citado '{frag_id}' no fue recuperado en esta consulta."

        # --- REGLAS 2 y 3: Validaciones físicas y agronómicas de la zona ---
        valida_zona, motivo_zona = zona.validar_propuesta_riego(propuesta.duracion_segundos, ahora)
        if not valida_zona:
            return False, motivo_zona

        return True, ""

    def _obtener_zona_activa(self) -> ZonaCultivo:
        """Recupera la zona configurada o genera una por defecto."""
        zonas = self.repositorio.listar_zonas()
        if zonas:
            return zonas[0]
        # Zona predeterminada si no existe en base de datos
        zona_default = ZonaCultivo(
            zona_id="ZONA-DEFAULT",
            nombre_zona="Invernadero Principal",
            especie="Tomate",
            humedad_critica_hc=40.0,
            banda_optima_hmin=60.0,
            banda_optima_hmax=75.0,
            duracion_min_tmin=5,
            duracion_max_tmax=25,
            intervalo_min_delta_minutos=15.0,
            caudal_bomba_q_ml_s=25.0
        )
        self.repositorio.guardar_o_actualizar_zona(zona_default)
        return zona_default

    def _auditar_decision(
        self,
        zona_id: str,
        requiere_riego: bool,
        duracion: int,
        volumen: float,
        motivo: str,
        fragmentos: List[str],
        estrategia: str
    ):
        """Almacena la auditoría de la decisión en operativa.db (Sección 10.2)."""
        try:
            self.repositorio.guardar_decision_auditoria({
                "zona_id": zona_id,
                "requiere_riego": requiere_riego,
                "duracion_segundos": duracion,
                "volumen_ml": volumen,
                "estrategia": estrategia,
                "motivo": motivo,
                "fragmentos_citados": fragmentos,
                "confianza": 0.92 if requiere_riego else 0.5
            })
        except Exception as e:
            logger.error(f"Fallo al registrar auditoría de decisión: {e}")
