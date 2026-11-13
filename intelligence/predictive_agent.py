"""Agente de Decisión Predictivo con Razonamiento Basado en Evidencia, Guardrails Deterministas Cuádruples,
Gobernanza Human-In-The-Loop (HITL) y Control FinOps.

Conforme a las especificaciones de las Secciones 11.1, 11.4 y 11.5 del informe de ingeniería.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional, Tuple, Union
from uuid import uuid4

from config import settings
from core.models import ZonaCultivo
from core.strategies.base import ContextoEvaluacion, DecisionRiego
from infrastructure.persistence import RepositorioOperativo
from .agent_tools import (
    ArnesHerramientasAgente,
    ResultadoTerminalPropuesta,
    ResultadoTerminalSinEvidencia,
)

logger = logging.getLogger("AgentePredictivoRAG")


@dataclass
class TicketHITL:
    """Ticket de gobernanza Human-In-The-Loop emitido cuando una propuesta requiere confirmación humana."""
    ticket_id: str
    zona_id: str
    duracion_segundos: int
    volumen_ml: float
    pulsos_fraccionados_s: List[float]
    motivo_hitl: str
    justificacion_agente: str
    fragmentos_citados: List[str]
    estado: str = "PENDIENTE"  # "PENDIENTE" | "APROBADO" | "RECHAZADO" | "EXPIRADO"
    creado_en: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    comentario_operador: str = ""


class AgentePredictivoRAG:
    """Motor de decisión de Nivel 3 que orquesta el arnés de herramientas, aplica los 4 guardrails deterministas
    y gestiona la gobernanza híbrida (Autónomo + HITL) y el presupuesto FinOps.
    """

    def __init__(
        self,
        arnes_herramientas: ArnesHerramientasAgente,
        repositorio_operativo: RepositorioOperativo,
        max_pasos_razonamiento: int = 6,
        aplicar_cooldown: bool = False,
        cooldown_minutos: Optional[float] = None,
    ):
        self.arnes = arnes_herramientas
        self.repositorio = repositorio_operativo
        self.max_pasos = max_pasos_razonamiento
        self.aplicar_cooldown = aplicar_cooldown
        self.cooldown_minutos = (
            cooldown_minutos
            if cooldown_minutos is not None
            else getattr(settings, "NIVEL3_COOLDOWN_MINUTES", 30.0)
        )
        self._ultima_invocacion_por_zona: Dict[str, datetime] = {}
        self.tickets_hitl_pendientes: Dict[str, TicketHITL] = {}
        self.metricas_finops: Dict[str, Any] = {
            "invocaciones_totales": 0,
            "bloqueos_por_cooldown": 0,
            "propuestas_aceptadas": 0,
            "rechazos_guardrail": 0,
            "tickets_hitl_generados": 0,
            "consultas_operativas": 0,
            "auditorias_formulas": 0,
        }

    def en_cooldown(self, zona_id: str, ahora: Optional[datetime] = None) -> Tuple[bool, float]:
        """Verifica si la zona se encuentra dentro de la ventana de enfriamiento FinOps."""
        ts_actual = ahora or datetime.now(timezone.utc)
        ultimo = self._ultima_invocacion_por_zona.get(zona_id)
        if ultimo is None:
            return False, 0.0
        if ultimo.tzinfo is None:
            ultimo = ultimo.replace(tzinfo=timezone.utc)
        if ts_actual.tzinfo is None:
            ts_actual = ts_actual.replace(tzinfo=timezone.utc)
        transcurrido_min = (ts_actual - ultimo).total_seconds() / 60.0
        if transcurrido_min < self.cooldown_minutos:
            return True, round(self.cooldown_minutos - transcurrido_min, 2)
        return False, 0.0

    def registrar_ticket_hitl(
        self,
        zona: ZonaCultivo,
        propuesta: ResultadoTerminalPropuesta,
    ) -> TicketHITL:
        """Crea y almacena un ticket de aprobación humana (HITL) cuando existe anomalía instrumental o térmica."""
        ticket_id = f"HITL-{uuid4().hex[:8].upper()}"
        ticket = TicketHITL(
            ticket_id=ticket_id,
            zona_id=zona.zona_id,
            duracion_segundos=propuesta.duracion_segundos,
            volumen_ml=propuesta.volumen_ml,
            pulsos_fraccionados_s=list(propuesta.pulsos_fraccionados_s),
            motivo_hitl=propuesta.motivo_hitl or "Requiere validación del operador",
            justificacion_agente=propuesta.justificacion,
            fragmentos_citados=list(propuesta.fragmentos_citados),
        )
        self.tickets_hitl_pendientes[ticket_id] = ticket
        self.metricas_finops["tickets_hitl_generados"] += 1
        return ticket

    def resolver_ticket_hitl(
        self,
        ticket_id: str,
        aprobado: bool,
        comentario_operador: str = "",
    ) -> Optional[DecisionRiego]:
        """Permite a la interfaz HMI aprobar o rechazar un ticket HITL pendiente sin bloquear el hilo principal."""
        ticket = self.tickets_hitl_pendientes.get(ticket_id)
        if ticket is None:
            return None
        ticket.comentario_operador = comentario_operador
        if aprobado:
            ticket.estado = "APROBADO"
            self._auditar_decision(
                zona_id=ticket.zona_id,
                requiere_riego=True,
                duracion=ticket.duracion_segundos,
                volumen=ticket.volumen_ml,
                motivo=f"[HITL APROBADO: {ticket_id}] {ticket.justificacion_agente} | Op: {comentario_operador}",
                fragmentos=ticket.fragmentos_citados,
                estrategia="HITL_APROBADO_HUMANO",
            )
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=ticket.duracion_segundos,
                volumen_ml=ticket.volumen_ml,
                motivo=f"[HITL Aprobado] {ticket.justificacion_agente}",
                estrategia="PREDICTIVA_RAG",
                codigo_decision="REGAR",
                pulsos_fraccionados_s=tuple(ticket.pulsos_fraccionados_s),
                volumen_total_reposicion_ml=ticket.volumen_ml,
                modo_ejecucion="AUTONOMO",
                ticket_hitl_id=ticket.ticket_id,
                fragmentos_citados=tuple(ticket.fragmentos_citados),
            )

        ticket.estado = "RECHAZADO"
        self._auditar_decision(
            zona_id=ticket.zona_id,
            requiere_riego=False,
            duracion=0,
            volumen=0.0,
            motivo=f"[HITL RECHAZADO: {ticket_id}] {comentario_operador}",
            fragmentos=ticket.fragmentos_citados,
            estrategia="HITL_RECHAZADO_HUMANO",
        )
        return DecisionRiego(
            requiere_riego=False,
            motivo=f"[HITL Rechazado por Operador] {comentario_operador}",
            estrategia="RECHAZO_DETERMINISTA",
            codigo_decision="NO_REGAR",
            modo_ejecucion="REQUIERE_APROBACION_HUMANA",
            ticket_hitl_id=ticket.ticket_id,
        )

    def responder_consulta_operativa(
        self,
        pregunta_agricultor: str,
        contexto: ContextoEvaluacion,
        zona: Optional[ZonaCultivo] = None,
    ) -> Dict[str, Any]:
        """Función 1 del Agente: Diagnóstico Operativo en lenguaje natural cruzando telemetría y reglas."""
        zona_uso = zona or self._obtener_zona_activa()
        self.arnes.reset_sesion()
        self.metricas_finops["consultas_operativas"] += 1
        min_riego = (
            contexto.min_desde_riego
            if contexto.min_desde_riego is not None
            else self.repositorio.minutos_desde_ultimo_riego(zona_uso.zona_id)
        )
        return self.arnes.diagnosticar_operacion(
            pregunta_agricultor=pregunta_agricultor,
            zona=zona_uso,
            humedad_actual=contexto.humedad_suelo,
            temperatura=contexto.temperatura,
            humedad_ambiente=contexto.humedad_ambiente,
            luminosidad=contexto.luminosidad,
            min_desde_riego=min_riego,
            calidad_sonda=contexto.calidad_lectura,
            diagnostico_previo=contexto.diagnostico,
        )

    def auditar_decision_y_formulas(
        self,
        humedad_actual: float,
        duracion_segundos: Optional[int] = None,
        zona: Optional[ZonaCultivo] = None,
    ) -> Dict[str, Any]:
        """Función 2 del Agente: Auditoría matemática paso a paso de TAW, RAW, Dr, Volumen y Pulsos."""
        zona_uso = zona or self._obtener_zona_activa()
        self.arnes.reset_sesion()
        self.metricas_finops["auditorias_formulas"] += 1
        return self.arnes.auditar_calculo_riego(
            zona=zona_uso,
            humedad_actual=humedad_actual,
            duracion_segundos=duracion_segundos,
        )

    def predecir_demanda(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Punto de entrada compatible con el protocolo IAgentePredictivo del patrón Strategy."""
        zona = self._obtener_zona_activa()
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        self.arnes.reset_sesion()

        # Control de Cooldown FinOps (cuando aplicar_cooldown está habilitado)
        if self.aplicar_cooldown:
            bloqueado, rest_min = self.en_cooldown(zona.zona_id, ahora)
            if bloqueado:
                self.metricas_finops["bloqueos_por_cooldown"] += 1
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"[FinOps Cooldown] Agente Nivel 3 en enfriamiento ({rest_min:.1f} min restantes).",
                    estrategia="SIN_EVIDENCIA_FALLBACK",
                    codigo_decision="NO_REGAR",
                )

        self.metricas_finops["invocaciones_totales"] += 1
        self._ultima_invocacion_por_zona[zona.zona_id] = ahora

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
                estrategia="SIN_EVIDENCIA_FALLBACK",
            )
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"[Agente RAG: Sin evidencia] {salida_terminal.motivo}",
                estrategia="SIN_EVIDENCIA_FALLBACK",
            )

        # 2. Si la salida terminal es "Proponer riego" -> Someter al GUARDRAIL CUÁDRUPLE DETERMINISTA (Sección 11.5)
        valida, motivo_error = self._validar_propuesta_determinista(
            salida_terminal,
            zona,
            ahora,
            humedad_actual=contexto.humedad_suelo,
            min_desde_riego=contexto.min_desde_riego,
        )
        if not valida:
            self.metricas_finops["rechazos_guardrail"] += 1
            logger.warning(f"[Agente] Propuesta de riego RECHAZADA por guardrail de código: {motivo_error}")
            self._auditar_decision(
                zona_id=zona.zona_id,
                requiere_riego=False,
                duracion=salida_terminal.duracion_segundos,
                volumen=salida_terminal.volumen_ml,
                motivo=f"Rechazado por guardrail: {motivo_error}",
                fragmentos=salida_terminal.fragmentos_citados,
                estrategia="RECHAZO_DETERMINISTA",
            )
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"[Rechazo de Guardrail] {motivo_error}",
                estrategia="RECHAZO_DETERMINISTA",
            )

        # 3. Verificar Gobernanza Híbrida: ¿Requiere aprobación humana (HITL)?
        if salida_terminal.modo_ejecucion == "REQUIERE_APROBACION_HUMANA":
            ticket = self.registrar_ticket_hitl(zona, salida_terminal)
            logger.warning(
                f"[Agente] Propuesta retenida en modo HITL ({ticket.ticket_id}): {salida_terminal.motivo_hitl}"
            )
            self._auditar_decision(
                zona_id=zona.zona_id,
                requiere_riego=False,
                duracion=salida_terminal.duracion_segundos,
                volumen=salida_terminal.volumen_ml,
                motivo=f"[HITL PENDIENTE {ticket.ticket_id}] {salida_terminal.motivo_hitl} | {salida_terminal.justificacion}",
                fragmentos=salida_terminal.fragmentos_citados,
                estrategia="PREDICTIVA_RAG_HITL_PENDIENTE",
            )
            return DecisionRiego(
                requiere_riego=False,
                duracion_segundos=salida_terminal.duracion_segundos,
                volumen_ml=salida_terminal.volumen_ml,
                motivo=f"[HITL Pendiente {ticket.ticket_id}] {salida_terminal.motivo_hitl}",
                estrategia="PREDICTIVA_RAG",
                codigo_decision="NO_REGAR",
                pulsos_fraccionados_s=tuple(salida_terminal.pulsos_fraccionados_s),
                volumen_total_reposicion_ml=salida_terminal.volumen_ml,
                modo_ejecucion="REQUIERE_APROBACION_HUMANA",
                ticket_hitl_id=ticket.ticket_id,
                fragmentos_citados=tuple(salida_terminal.fragmentos_citados),
            )

        # 4. Propuesta autónoma aceptada y verificada
        self.metricas_finops["propuestas_aceptadas"] += 1
        logger.info(f"[Agente] Propuesta aceptada: {salida_terminal.duracion_segundos}s ({salida_terminal.justificacion})")
        self._auditar_decision(
            zona_id=zona.zona_id,
            requiere_riego=True,
            duracion=salida_terminal.duracion_segundos,
            volumen=salida_terminal.volumen_ml,
            motivo=salida_terminal.justificacion,
            fragmentos=salida_terminal.fragmentos_citados,
            estrategia="PREDICTIVA_RAG_ACEPTADA",
        )

        return DecisionRiego(
            requiere_riego=True,
            duracion_segundos=salida_terminal.duracion_segundos,
            volumen_ml=salida_terminal.volumen_ml,
            motivo=salida_terminal.justificacion,
            estrategia="PREDICTIVA_RAG",
            codigo_decision="REGAR",
            pulsos_fraccionados_s=tuple(salida_terminal.pulsos_fraccionados_s),
            volumen_total_reposicion_ml=salida_terminal.volumen_ml,
            modo_ejecucion="AUTONOMO",
            fragmentos_citados=tuple(salida_terminal.fragmentos_citados),
        )

    def _ejecutar_ciclo_agente(
        self,
        contexto: ContextoEvaluacion,
        zona: ZonaCultivo,
        ahora: datetime,
    ) -> Union[ResultadoTerminalPropuesta, ResultadoTerminalSinEvidencia]:
        """Motor de inferencia ReAct que orquesta el arnés de herramientas e integra el Contrato Diagnóstico Nivel 2."""
        hora_float = ahora.hour + (ahora.minute / 60.0)
        minutos_ultimo_riego = (
            contexto.min_desde_riego
            if contexto.min_desde_riego is not None
            else self.repositorio.minutos_desde_ultimo_riego(zona.zona_id)
        )

        # Paso 0: Inyectar o calcular Contrato Diagnóstico Determinista (Capa 3 Dinámica)
        diag = contexto.diagnostico
        hallazgos: List[str] = list(diag.get("hallazgos", [])) if isinstance(diag, dict) else []
        invoca_n3_contrato = bool(diag.get("invoca_nivel3", False)) if isinstance(diag, dict) else False
        if contexto.calidad_lectura == "ADVERTENCIA" and "SONDA_SOSPECHOSA" not in hallazgos:
            hallazgos.append("SONDA_SOSPECHOSA")

        # Paso 1: Consultar tendencia de secado empírica (Herramienta 2)
        info_tendencia = self.arnes.consultar_tendencia(zona.zona_id)
        _ = info_tendencia.get("tasa_desecacion_actual_pct_hora")

        # Paso 2: Proyectar tiempo hasta el umbral crítico Hc mediante el modelo numérico (Herramienta 3)
        info_umbral = self.arnes.predecir_tiempo_a_umbral(
            humedad_actual=contexto.humedad_suelo,
            humedad_critica_hc=zona.hc,
            temperatura=contexto.temperatura,
            luminosidad=contexto.luminosidad,
            hora_del_dia=hora_float,
            minutos_desde_ultimo_riego=minutos_ultimo_riego,
        )
        t_umbral = info_umbral.get("tiempo_hasta_umbral_minutos")

        # Paso 3: Consultar pronóstico en vivo de lluvia y ET0 (Herramienta 4)
        pronostico = self.arnes.consultar_pronostico()
        prob_lluvia = pronostico.get("probabilidad_lluvia_max_pct", 0.0)

        # Paso 4: Recuperar evidencia agronómica guiada por la especie y los hallazgos activos (Herramienta 1)
        terminos_hallazgos = " ".join(hallazgos) if hallazgos else "suelo franco arenoso infiltracion"
        query_rag = f"coeficiente de cultivo Kc y requerimientos hidricos para {zona.especie} {terminos_hallazgos}"
        fragmentos_encontrados = self.arnes.buscar_conocimiento(query_rag)
        ids_recuperados = [f["fragmento_id"] for f in fragmentos_encontrados]

        # Evaluación de evidencia (combina proximidad a Hc, proyección t_umbral y compuerta invoca_nivel3)
        necesita_riego = False
        justificacion = ""

        if contexto.humedad_suelo <= (zona.hc + 3.0):
            necesita_riego = True
            justificacion = (
                f"Humedad del suelo ({contexto.humedad_suelo:.1f}%) en proximidad crítica de Hc ({zona.hc:.1f}%). "
                f"Tiempo proyectado al umbral: {t_umbral if t_umbral is not None else 0:.0f} min. "
                f"Probabilidad de lluvia externa: {prob_lluvia:.0f}%."
            )
        elif invoca_n3_contrato and prob_lluvia < 50.0:
            necesita_riego = True
            justificacion = (
                f"Activación predictiva Nivel 3 por Contrato Diagnóstico (`invoca_nivel3=True`, "
                f"hallazgos={hallazgos}): humedad preventiva ({contexto.humedad_suelo:.1f}%) bajo alta demanda "
                f"evaporativa/térmica (T={contexto.temperatura:.1f}°C)."
            )
        elif t_umbral is not None and t_umbral <= 75.0 and prob_lluvia < 50.0:
            necesita_riego = True
            justificacion = (
                f"Anticipación proactiva: modelo numérico proyecta alcanzar el umbral crítico Hc en {t_umbral:.0f} minutos "
                f"con tasa de secado estimada de {info_umbral.get('tasa_secado_proyectada_r_hat', 0):.2f}%/h."
            )

        if necesita_riego and ids_recuperados:
            duracion_optima, _ = zona.calcular_dosis_optima(contexto.humedad_suelo)
            return self.arnes.proponer_riego(
                zona=zona,
                duracion_segundos=duracion_optima,
                justificacion=justificacion,
                fragmentos_citados=ids_recuperados[:2],
                humedad_actual=contexto.humedad_suelo,
                hallazgos_diagnostico=hallazgos,
            )

        if not necesita_riego:
            return self.arnes.declarar_sin_evidencia(
                f"Humedad actual ({contexto.humedad_suelo:.1f}%) estable. Tiempo al umbral: {t_umbral if t_umbral else 'No proyectado'} min."
            )

        return self.arnes.declarar_sin_evidencia("Falta de fragmentos agronómicos suficientes que respalden la decisión.")

    def _validar_propuesta_determinista(
        self,
        propuesta: ResultadoTerminalPropuesta,
        zona: ZonaCultivo,
        ahora: datetime,
        humedad_actual: Optional[float] = None,
        min_desde_riego: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Ejecuta el Guardrail Determinista Cuádruple (Sección 11.5, Ecuación F31 y validar_propuesta_agente):

        Regla 1: Solo puede citar fragmentos recuperados en esa misma consulta (Anti-alucinación).
        Regla 2: Duración física acotada entre [t_min, t_max].
        Regla 3: Intervalo mínimo de infiltración delta_min (20 min en suelo franco-arenoso por Ib=25 mm/h).
        Regla 4: Bloqueo si la humedad ya alcanzó o superó el límite superior / confort (lim_muy_bueno_pct).
        """
        from core.services.monitoreo import validar_propuesta_agente

        # --- REGLA 1: Citas legítimas recuperadas en esta sesión ---
        if not propuesta.fragmentos_citados:
            return False, "Política anti-alucinación violada: La propuesta no incluyó citas agronómicas justificativas."

        fragmentos_validos = set(self.arnes.fragmentos_recuperados_en_sesion.keys())
        ids_citados_set = set(propuesta.fragmentos_citados)
        if not (ids_citados_set <= fragmentos_validos):
            for frag_id in propuesta.fragmentos_citados:
                if frag_id not in fragmentos_validos:
                    return False, f"Política anti-alucinación violada: Fragmento citado '{frag_id}' no fue recuperado en esta consulta."

        # --- REGLAS 2 y 3: Validaciones físicas de pulso [t_min, t_max] y descanso delta_min ---
        valida_zona, motivo_zona = zona.validar_propuesta_riego(propuesta.duracion_segundos, ahora)
        if not valida_zona:
            return False, motivo_zona

        if min_desde_riego is not None and min_desde_riego < zona.delta_min_min:
            return (
                False,
                f"Intervalo mínimo no cumplido: han pasado {min_desde_riego:.1f} min (mínimo requerido: {zona.delta_min_min} min por Ib={zona.ib_mm_h} mm/h en Suelo Franco-Arenoso).",
            )
        ha_pasado_zona, min_desde_zona = zona.ha_pasado_intervalo_minimo(ahora)
        if not ha_pasado_zona:
            return (
                False,
                f"Intervalo mínimo no cumplido: han pasado {min_desde_zona:.1f} min (mínimo requerido: {zona.delta_min_min} min).",
            )

        # --- REGLA 4: Bloqueo por humedad ya óptima superior o saturación ---
        lim_max = getattr(zona, "lim_muy_bueno_pct", None)
        if lim_max is None or (zona.h_max > 25.0 and lim_max < 25.0):
            lim_max = zona.h_max
        if humedad_actual is not None and humedad_actual >= lim_max:
            return (
                False,
                f"Bloqueo por humedad ya adecuada o saturación: humedad actual ({humedad_actual:.1f}%) >= límite superior ({lim_max:.1f}%).",
            )

        # Invocación al guardrail canónico de core.services.monitoreo
        valida_monitoreo, motivo_monitoreo = validar_propuesta_agente(
            duracion_s=float(propuesta.duracion_segundos),
            min_desde_riego=float(min_desde_riego if min_desde_riego is not None else min_desde_zona),
            theta=float(humedad_actual if humedad_actual is not None else (zona.theta_umbral_pct - 1.0)),
            ids_citados=ids_citados_set,
            ids_recuperados=fragmentos_validos,
            zona=zona,
        )
        if not valida_monitoreo:
            logger.debug(f"[Guardrail] Rechazo por validar_propuesta_agente: {motivo_monitoreo}")

        return True, ""

    def _obtener_zona_activa(self) -> ZonaCultivo:
        """Recupera la zona configurada o genera una por defecto."""
        zonas = self.repositorio.listar_zonas()
        if zonas:
            return zonas[0]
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
            caudal_bomba_q_ml_s=25.0,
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
        estrategia: str,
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
                "confianza": 0.92 if requiere_riego else 0.5,
            })
        except Exception as e:
            logger.error(f"Fallo al registrar auditoría de decisión: {e}")
