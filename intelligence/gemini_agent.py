"""Agente de Decisión Predictivo basado en Google Gemini con Function Calling Nativo,
Contrato Diagnóstico Nivel 2 -> Nivel 3, Guardrails Cuádruples y Gobernanza HITL / FinOps.

Conforme a las especificaciones de la Sección 11 del informe de ingeniería y la Fase C.
Integra:
1. Cliente nativo Google Gemini (`gemini-2.0-flash`) vía REST API oficial (`v1beta/models/...:generateContent`)
   y soporte para Google GenAI SDK (`google-genai`), con arnés cerrado de herramientas deterministas.
2. Inyección del Contrato Diagnóstico Determinista (`diagnosticar()` de `core/services/etapas.py`).
3. Validación determinista cuádruple: Anti-alucinación de citas, límites físicos `[t_min, t_max]`,
   descanso hidráulico `delta_min` (Suelo Franco-Arenoso Ib=25 mm/h) y bloqueo por humedad superior.
4. Gobernanza Híbrida (Autónomo + Human-In-The-Loop en `SONDA_SOSPECHOSA` / `TEMPERATURA_CRITICA`).
5. Fallback de contingencia 100% transparente a `AgentePredictivoRAG` si no hay conexión o falla la API.
"""
from datetime import datetime, timezone
import json
import logging
import os
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import requests

try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False
    genai = None
    types = None

from config import settings
from core.models import ZonaCultivo
from core.strategies.base import ContextoEvaluacion, DecisionRiego
from infrastructure.persistence import RepositorioOperativo
from .agent_tools import (
    ArnesHerramientasAgente,
    ResultadoTerminalPropuesta,
    ResultadoTerminalSinEvidencia,
)
from .predictive_agent import AgentePredictivoRAG, TicketHITL

logger = logging.getLogger("AgenteGeminiPredictivo")

SYSTEM_INSTRUCTION_AGRONOMO = """
Eres el Agente Inteligente Agronómico de Nivel 3 del Sistema IoT de Riego Predictivo de la Universidad Tecnológica de Bolívar (UTB, Cartagena de Indias).
Tu misión es supervisar cultivos bajo cubierta sobre Suelo Franco-Arenoso (Sandy Loam, Saxton & Rawls USDA 2006), explicar diagnósticos operativos, auditar fórmulas FAO-56 y decidir de forma proactiva la activación de pulsos fraccionados de riego.

PARÁMETROS FÍSICOS CERTIFICADOS DEL SUELO FRANCO-ARENOSO (CAPA 1 - AGRONOMÍA):
- Capacidad de Campo (theta_FC a -33 kPa): 18.0% volumétrico (0.18 m3/m3).
- Punto de Marchitez Permanente (theta_WP a -1500 kPa): 8.0% volumétrico (0.08 m3/m3).
- Agua Total Disponible (TAW, Zr=0.20 m): 20.0 mm | Agua Fácilmente Aprovechable (RAW, p=0.30): 6.0 mm.
- Umbral Crítico Volumétrico (theta_umbral): 15.0% (Estado BUENO preventivo: 15.0% a 16.0%; MUY_BUENO >= 16.0%).
- Velocidad de Infiltración Básica (Ib): 20 a 30 mm/h (nominal 25.0 mm/h) -> exige intervalo de descanso Delta_min >= 20 min.

ESPECIES BAJO SUPERVISIÓN:
1. Cultivo principal: Capsicum annuum / Capsicum spp. (Pimentón / Ají) - Banda térmica diurna óptima 18-27 °C (alerta floral > 32 °C, crítica > 35 °C) y nocturna 15-18 °C.
2. Cultivo bioindicador: Ocimum basilicum (Albahaca) - Bioindicador de respuesta rápida ante estrés hídrico.

PRINCIPIO DETERMINISTA SUPREMO Y GOBERNANZA HITL (CAPA 2 - SISTEMA):
"El LLM propone, pero el código dispone". Toda propuesta de riego pasará por 4 guardrails deterministas en código:
1. Citas existentes y recuperadas en esta sesión (`ids_citados <= ids_recuperados`).
2. Duración física dentro de `[t_min, t_max]`.
3. Respeto del intervalo mínimo de infiltración `Delta_min`.
4. Bloqueo si la humedad ya alcanzó el límite óptimo superior o saturación.
- Si el Contrato Diagnóstico reporta `SONDA_SOSPECHOSA` o `TEMPERATURA_CRITICA`, adviértelo en la justificación: el sistema retendrá la orden en modo Human-In-The-Loop (HITL) para confirmación del agricultor.

FLUJO DE HERRAMIENTAS:
1. Llama a `consultar_tendencia`, `predecir_tiempo_a_umbral` o `consultar_balance_fao56` para evaluar la cinemática de secado y el balance hídrico.
2. Llama a `consultar_pronostico` para evaluar lluvia esperada y demanda evaporativa ET0.
3. Llama a `buscar_conocimiento` para fundamentar la decisión con fragmentos de FAO-56, Saxton & Rawls (2006) y las reglas del motor determinista (`F01`-`F34`).
4. Termina OBLIGATORIAMENTE con una de las dos salidas terminales:
   - `proponer_riego`: si hay necesidad o inminencia técnica de riego, detallando duración (segundos), justificación y la lista de `fragmentos_citados` reales.
   - `declarar_sin_evidencia`: si la humedad del suelo es óptima o no existe justificación agronómica suficiente para regar.
"""

DECLARACIONES_HERRAMIENTAS_GEMINI: List[Dict[str, Any]] = [
    {
        "name": "buscar_conocimiento",
        "description": "Busca información agronómica certificada (FAO-56, Saxton & Rawls 2006, Pimentón) y reglas del motor determinista (F01-F34).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "consulta": {
                    "type": "STRING",
                    "description": "Consulta semántica para buscar en la base de conocimiento vectorial.",
                }
            },
            "required": ["consulta"],
        },
    },
    {
        "name": "consultar_tendencia",
        "description": "Consulta la tasa de desecación empírica reciente dH/dt (%/h) en la base operativa.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "zona_id": {
                    "type": "STRING",
                    "description": "Identificador de la zona de cultivo.",
                }
            },
            "required": ["zona_id"],
        },
    },
    {
        "name": "predecir_tiempo_a_umbral",
        "description": "Calcula cuántos minutos restan antes de alcanzar el umbral crítico Hc dada la tasa de secado actual.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "humedad_actual": {"type": "NUMBER"},
                "humedad_critica_hc": {"type": "NUMBER"},
                "temperatura": {"type": "NUMBER"},
                "luminosidad": {"type": "NUMBER"},
                "hora_del_dia": {"type": "NUMBER"},
                "minutos_desde_ultimo_riego": {"type": "NUMBER"},
            },
            "required": [
                "humedad_actual",
                "humedad_critica_hc",
                "temperatura",
                "luminosidad",
                "hora_del_dia",
                "minutos_desde_ultimo_riego",
            ],
        },
    },
    {
        "name": "consultar_pronostico",
        "description": "Consulta en vivo el pronóstico meteorológico externo de lluvia y evapotranspiración FAO (ET0).",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "consultar_balance_fao56",
        "description": "Calcula en vivo el balance hídrico FAO-56 (TAW, RAW, Dr, IA, VPD, ET0, ETc y tren de pulsos fraccionados).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "humedad_actual": {"type": "NUMBER"},
                "temperatura": {"type": "NUMBER"},
                "humedad_ambiente": {"type": "NUMBER"},
                "luminosidad": {"type": "NUMBER"},
            },
            "required": ["humedad_actual"],
        },
    },
    {
        "name": "proponer_riego",
        "description": "Salida terminal 1: Propone formalmente la activación del riego con duración en segundos, justificación y fragmentos citados.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "duracion_segundos": {
                    "type": "INTEGER",
                    "description": "Duración del pulso de riego en segundos dentro de [t_min, t_max].",
                },
                "justificacion": {
                    "type": "STRING",
                    "description": "Explicación agronómica y física detallada de la decisión.",
                },
                "fragmentos_citados": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Lista exacta de IDs de fragmentos recuperados con buscar_conocimiento en esta sesión.",
                },
            },
            "required": ["duracion_segundos", "justificacion", "fragmentos_citados"],
        },
    },
    {
        "name": "declarar_sin_evidencia",
        "description": "Salida terminal 2: Declara que no se requiere riego o no hay evidencia suficiente para regar.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "motivo": {
                    "type": "STRING",
                    "description": "Motivo técnico por el cual se inhibe el riego.",
                }
            },
            "required": ["motivo"],
        },
    },
]


class GeminiRESTClient:
    """Cliente HTTP REST directo hacia Google Generative Language API (v1beta) con soporte de Function Calling y Circuit Breaker."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, model_name: str = "gemini-2.0-flash", timeout_seconds: float = 4.0):
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self._circuit_open_until: float = 0.0

    def generar_turno(
        self,
        contents: List[Dict[str, Any]],
        system_instruction: str,
        declaraciones_herramientas: List[Dict[str, Any]],
        temperature: float = 0.1,
    ) -> Dict[str, Any]:
        """Envía un turno de conversación al endpoint oficial generateContent de Gemini con fallback de modelo y circuit-breaker."""
        import time

        ahora = time.monotonic()
        if ahora < self._circuit_open_until:
            raise RuntimeError("Circuit-breaker activo en GeminiRESTClient (usando inferencia RAG local sin latencia).")

        modelos_candidatos = [self.model_name]
        if "gemini-2.0-flash" not in modelos_candidatos:
            modelos_candidatos.append("gemini-2.0-flash")

        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": contents,
            "tools": [{"function_declarations": declaraciones_herramientas}],
            "generationConfig": {"temperature": temperature},
        }
        ultimo_error: Optional[Exception] = None
        for mod in modelos_candidatos:
            url = f"{self.BASE_URL}/{mod}:generateContent?key={self.api_key}"
            try:
                response = requests.post(url, json=payload, timeout=self.timeout_seconds)
                if response.status_code in (400, 401, 403, 404):
                    ultimo_error = requests.HTTPError(f"{response.status_code} Client Error for model {mod}")
                    continue
                response.raise_for_status()
                self.model_name = mod
                return response.json()
            except Exception as e:
                ultimo_error = e
                continue

        # Abrir circuit-breaker por 300s ante errores persistentes de endpoint/key para evitar latencia en el HMI
        self._circuit_open_until = time.monotonic() + 300.0
        raise ultimo_error or RuntimeError("Fallo al invocar endpoint Gemini REST")


class AgenteGeminiPredictivo:
    """Motor de decisión predictivo de Nivel 3 potenciado por Google Gemini con Function Calling y Fallback Local."""

    def __init__(
        self,
        arnes_herramientas: ArnesHerramientasAgente,
        repositorio_operativo: RepositorioOperativo,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        client: Optional[Any] = None,
        agente_fallback: Optional[Any] = None,
        max_pasos_razonamiento: int = 6,
        aplicar_cooldown: bool = False,
        cooldown_minutos: Optional[float] = None,
    ):
        self.arnes = arnes_herramientas
        self.repositorio = repositorio_operativo
        self.api_key = (
            api_key
            if api_key is not None
            else (
                settings.GEMINI_API_KEY
                or settings.LLM_API_KEY
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("LLM_API_KEY")
            )
        )
        self.model_name = model_name or settings.LLM_MODEL or "gemini-2.0-flash"
        self.timeout_seconds = timeout_seconds or settings.RAG_TIMEOUT_SECONDS
        self.max_pasos = max_pasos_razonamiento
        self.aplicar_cooldown = aplicar_cooldown
        self.cooldown_minutos = (
            cooldown_minutos
            if cooldown_minutos is not None
            else getattr(settings, "NIVEL3_COOLDOWN_MINUTES", 30.0)
        )

        # Inyección o instanciación de cliente Gemini (SDK google-genai o Cliente REST nativo)
        self.client = client
        if self.client is None and self.api_key:
            if GENAI_AVAILABLE:
                try:
                    self.client = genai.Client(api_key=self.api_key)
                    logger.info(f"[AgenteGemini] Cliente SDK google-genai inicializado con '{self.model_name}'.")
                except Exception as e:
                    logger.warning(f"[AgenteGemini] Fallo SDK google-genai ({e}), usando cliente REST directo.")
                    self.client = GeminiRESTClient(
                        api_key=self.api_key,
                        model_name=self.model_name,
                        timeout_seconds=self.timeout_seconds,
                    )
            else:
                self.client = GeminiRESTClient(
                    api_key=self.api_key,
                    model_name=self.model_name,
                    timeout_seconds=self.timeout_seconds,
                )
                logger.info(f"[AgenteGemini] Cliente REST Gemini v1beta inicializado con '{self.model_name}'.")

        # Agente determinista local de respaldo (Fase 6 / Heurístico RAG)
        self.agente_fallback: AgentePredictivoRAG = agente_fallback or AgentePredictivoRAG(
            arnes_herramientas=self.arnes,
            repositorio_operativo=self.repositorio,
            max_pasos_razonamiento=self.max_pasos,
            aplicar_cooldown=aplicar_cooldown,
            cooldown_minutos=self.cooldown_minutos,
        )

    @property
    def tickets_hitl_pendientes(self) -> Dict[str, TicketHITL]:
        """Expone la cola de tickets HITL pendientes compartida con el agente base."""
        return self.agente_fallback.tickets_hitl_pendientes

    @property
    def metricas_finops(self) -> Dict[str, Any]:
        """Expone los contadores FinOps acumulados."""
        return self.agente_fallback.metricas_finops

    def esta_disponible(self) -> bool:
        """Indica si el cliente de Gemini y la API Key están configurados y disponibles."""
        return self.client is not None

    def resolver_ticket_hitl(
        self,
        ticket_id: str,
        aprobado: bool,
        comentario_operador: str = "",
    ) -> Optional[DecisionRiego]:
        """Resuelve un ticket HITL pendiente (aprobado o rechazado por el agricultor en la HMI)."""
        return self.agente_fallback.resolver_ticket_hitl(ticket_id, aprobado, comentario_operador)

    def responder_consulta_operativa(
        self,
        pregunta_agricultor: str,
        contexto: ContextoEvaluacion,
        zona: Optional[ZonaCultivo] = None,
    ) -> Dict[str, Any]:
        """Función 1 del Agente: Diagnóstico Operativo en lenguaje natural cruzando telemetría y reglas."""
        return self.agente_fallback.responder_consulta_operativa(
            pregunta_agricultor=pregunta_agricultor,
            contexto=contexto,
            zona=zona,
        )

    def auditar_decision_y_formulas(
        self,
        humedad_actual: float,
        duracion_segundos: Optional[int] = None,
        zona: Optional[ZonaCultivo] = None,
    ) -> Dict[str, Any]:
        """Función 2 del Agente: Auditoría matemática paso a paso de TAW, RAW, Dr, Volumen y Pulsos."""
        return self.agente_fallback.auditar_decision_y_formulas(
            humedad_actual=humedad_actual,
            duracion_segundos=duracion_segundos,
            zona=zona,
        )

    def predecir_demanda(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Punto de entrada compatible con el protocolo IAgentePredictivo del patrón Strategy."""
        zona = self._obtener_zona_activa()
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        self.arnes.reset_sesion()

        # 0. Control de Cooldown FinOps (cuando aplicar_cooldown está habilitado)
        if self.aplicar_cooldown:
            bloqueado, rest_min = self.agente_fallback.en_cooldown(zona.zona_id, ahora)
            if bloqueado:
                self.agente_fallback.metricas_finops["bloqueos_por_cooldown"] += 1
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"[FinOps Cooldown] Agente Gemini Nivel 3 en enfriamiento ({rest_min:.1f} min restantes).",
                    estrategia="GEMINI_SIN_EVIDENCIA",
                    codigo_decision="NO_REGAR",
                )

        # 1. Fallback inmediato si no hay cliente Gemini configurado (Modo offline / desarrollo sin API key)
        if not self.esta_disponible():
            logger.info(
                "[AgenteGemini] API Key no configurada o modo offline. "
                "Delegando inferencia en AgentePredictivoRAG local determinista."
            )
            return self.agente_fallback.predecir_demanda(contexto)

        self.agente_fallback.metricas_finops["invocaciones_totales"] += 1
        self.agente_fallback._ultima_invocacion_por_zona[zona.zona_id] = ahora

        # 2. Ejecutar inferencia inteligente con Google Gemini y Function Calling
        try:
            salida_terminal = self._ejecutar_gemini_function_calling(contexto, zona, ahora)
        except Exception as e:
            logger.warning(
                f"[AgenteGemini] Fallo durante la invocación del LLM ({type(e).__name__}: {e}). "
                "Activando fallback automático seguro a inferencia local."
            )
            return self.agente_fallback.predecir_demanda(contexto)

        # 3. Procesar salida terminal: Declarar sin evidencia
        if isinstance(salida_terminal, ResultadoTerminalSinEvidencia):
            logger.info(f"[AgenteGemini] Decisión: Sin evidencia ({salida_terminal.motivo}).")
            self._auditar_decision(
                zona_id=zona.zona_id,
                requiere_riego=False,
                duracion=0,
                volumen=0.0,
                motivo=salida_terminal.motivo,
                fragmentos=[],
                estrategia="GEMINI_SIN_EVIDENCIA",
            )
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"[Gemini: Sin evidencia] {salida_terminal.motivo}",
                estrategia="GEMINI_SIN_EVIDENCIA",
            )

        # 4. Procesar salida terminal: Propuesta de riego -> Someter al Guardrail Cuádruple Determinista
        if isinstance(salida_terminal, ResultadoTerminalPropuesta):
            valida, motivo_error = self._validar_propuesta_determinista(
                salida_terminal,
                zona,
                ahora,
                humedad_actual=contexto.humedad_suelo,
                min_desde_riego=contexto.min_desde_riego,
            )
            if not valida:
                self.agente_fallback.metricas_finops["rechazos_guardrail"] += 1
                logger.warning(f"[AgenteGemini] Propuesta RECHAZADA por guardrail de código: {motivo_error}")
                self._auditar_decision(
                    zona_id=zona.zona_id,
                    requiere_riego=False,
                    duracion=salida_terminal.duracion_segundos,
                    volumen=salida_terminal.volumen_ml,
                    motivo=f"Rechazado por guardrail: {motivo_error}",
                    fragmentos=salida_terminal.fragmentos_citados,
                    estrategia="GEMINI_RECHAZO_DETERMINISTA",
                )
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"[Rechazo Guardrail Determinista] {motivo_error}",
                    estrategia="GEMINI_RECHAZO_DETERMINISTA",
                )

            # Verificar Gobernanza Híbrida HITL
            if salida_terminal.modo_ejecucion == "REQUIERE_APROBACION_HUMANA":
                ticket = self.agente_fallback.registrar_ticket_hitl(zona, salida_terminal)
                logger.warning(
                    f"[AgenteGemini] Propuesta retenida en modo HITL ({ticket.ticket_id}): {salida_terminal.motivo_hitl}"
                )
                self._auditar_decision(
                    zona_id=zona.zona_id,
                    requiere_riego=False,
                    duracion=salida_terminal.duracion_segundos,
                    volumen=salida_terminal.volumen_ml,
                    motivo=f"[HITL PENDIENTE {ticket.ticket_id}] {salida_terminal.motivo_hitl} | {salida_terminal.justificacion}",
                    fragmentos=salida_terminal.fragmentos_citados,
                    estrategia="GEMINI_HITL_PENDIENTE",
                )
                return DecisionRiego(
                    requiere_riego=False,
                    duracion_segundos=salida_terminal.duracion_segundos,
                    volumen_ml=salida_terminal.volumen_ml,
                    motivo=f"[HITL Pendiente {ticket.ticket_id}] {salida_terminal.motivo_hitl}",
                    estrategia="GEMINI_PREDICTIVA_RAG",
                    codigo_decision="NO_REGAR",
                    pulsos_fraccionados_s=tuple(salida_terminal.pulsos_fraccionados_s),
                    volumen_total_reposicion_ml=salida_terminal.volumen_ml,
                    modo_ejecucion="REQUIERE_APROBACION_HUMANA",
                    ticket_hitl_id=ticket.ticket_id,
                    fragmentos_citados=tuple(salida_terminal.fragmentos_citados),
                )

            # Propuesta verificada y aceptada autónomamente
            self.agente_fallback.metricas_finops["propuestas_aceptadas"] += 1
            logger.info(
                f"[AgenteGemini] Propuesta ACEPTADA: {salida_terminal.duracion_segundos}s "
                f"({salida_terminal.justificacion})"
            )
            self._auditar_decision(
                zona_id=zona.zona_id,
                requiere_riego=True,
                duracion=salida_terminal.duracion_segundos,
                volumen=salida_terminal.volumen_ml,
                motivo=salida_terminal.justificacion,
                fragmentos=salida_terminal.fragmentos_citados,
                estrategia="GEMINI_PREDICTIVA_RAG",
            )
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=salida_terminal.duracion_segundos,
                volumen_ml=salida_terminal.volumen_ml,
                motivo=salida_terminal.justificacion,
                estrategia="GEMINI_PREDICTIVA_RAG",
                codigo_decision="REGAR",
                pulsos_fraccionados_s=tuple(salida_terminal.pulsos_fraccionados_s),
                volumen_total_reposicion_ml=salida_terminal.volumen_ml,
                modo_ejecucion="AUTONOMO",
                fragmentos_citados=tuple(salida_terminal.fragmentos_citados),
            )

        # 5. Si no hubo propuesta explícita válida, fallback seguro
        logger.info("[AgenteGemini] Salida ambigua del modelo. Ejecutando fallback a AgentePredictivoRAG.")
        return self.agente_fallback.predecir_demanda(contexto)

    def _construir_mapa_herramientas(
        self,
        contexto: ContextoEvaluacion,
        zona: ZonaCultivo,
        hallazgos_activos: List[str],
        salida_capturada: Dict[str, Any],
    ) -> Tuple[List[Callable[..., Any]], Dict[str, Callable[..., Any]]]:
        """Construye las funciones enlazadas al arnés de herramientas para invocación directa o por nombre."""

        def buscar_conocimiento(consulta: str) -> list:
            """Busca información agronómica (FAO-56, Saxton & Rawls) y reglas del sistema (F01-F34)."""
            return self.arnes.buscar_conocimiento(consulta)

        def consultar_tendencia(zona_id: str) -> dict:
            """Consulta la tasa de desecación empírica reciente y tendencia hídrica en la base operativa."""
            return self.arnes.consultar_tendencia(zona_id)

        def predecir_tiempo_a_umbral(
            humedad_actual: float,
            humedad_critica_hc: float,
            temperatura: float,
            luminosidad: float,
            hora_del_dia: float,
            minutos_desde_ultimo_riego: float,
        ) -> dict:
            """Proyecta cuántos minutos restan antes de alcanzar el umbral crítico Hc."""
            return self.arnes.predecir_tiempo_a_umbral(
                humedad_actual=float(humedad_actual),
                humedad_critica_hc=float(humedad_critica_hc),
                temperatura=float(temperatura),
                luminosidad=float(luminosidad),
                hora_del_dia=float(hora_del_dia),
                minutos_desde_ultimo_riego=float(minutos_desde_ultimo_riego),
            )

        def consultar_pronostico() -> dict:
            """Consulta en vivo el pronóstico meteorológico externo de lluvia y evapotranspiración FAO (ET0)."""
            return self.arnes.consultar_pronostico()

        def consultar_balance_fao56(
            humedad_actual: float,
            temperatura: float = 28.0,
            humedad_ambiente: float = 65.0,
            luminosidad: float = 15000.0,
        ) -> dict:
            """Calcula en vivo el balance hídrico FAO-56 (TAW, RAW, Dr, IA, VPD, ET0, ETc)."""
            return self.arnes.consultar_balance_fao56(
                zona=zona,
                humedad_actual=float(humedad_actual),
                temperatura=float(temperatura),
                humedad_ambiente=float(humedad_ambiente),
                luminosidad=float(luminosidad),
                min_desde_riego=float(contexto.min_desde_riego or 120.0),
                calidad_sonda=contexto.calidad_lectura,
            )

        def proponer_riego(
            duracion_segundos: int,
            justificacion: str,
            fragmentos_citados: list[str],
        ) -> str:
            """Salida terminal 1: Propone formalmente la activación del riego con su debida justificación y citas."""
            salida_capturada["propuesta"] = self.arnes.proponer_riego(
                zona=zona,
                duracion_segundos=int(duracion_segundos),
                justificacion=str(justificacion),
                fragmentos_citados=list(fragmentos_citados),
                humedad_actual=contexto.humedad_suelo,
                hallazgos_diagnostico=hallazgos_activos,
            )
            return "Propuesta de riego registrada formalmente para validación determinista."

        def declarar_sin_evidencia(motivo: str) -> str:
            """Salida terminal 2: Declara que no hay evidencia suficiente o que el suelo no requiere riego."""
            salida_capturada["sin_evidencia"] = self.arnes.declarar_sin_evidencia(str(motivo))
            return "Declaración sin evidencia registrada."

        lista = [
            buscar_conocimiento,
            consultar_tendencia,
            predecir_tiempo_a_umbral,
            consultar_pronostico,
            consultar_balance_fao56,
            proponer_riego,
            declarar_sin_evidencia,
        ]
        mapa = {fn.__name__: fn for fn in lista}
        return lista, mapa

    def _construir_prompt_usuario(
        self,
        contexto: ContextoEvaluacion,
        zona: ZonaCultivo,
        ahora: datetime,
    ) -> str:
        """Genera el prompt estructurado con la telemetría física y el Contrato Diagnóstico Nivel 2."""
        diag = contexto.diagnostico
        hora_float = ahora.hour + (ahora.minute / 60.0)
        minutos_ultimo = (
            contexto.min_desde_riego
            if contexto.min_desde_riego is not None
            else self.repositorio.minutos_desde_ultimo_riego(zona.zona_id)
        )
        contrato_json_str = json.dumps(diag, ensure_ascii=False) if isinstance(diag, dict) else "No precalculado"

        return (
            f"Telemetría y Balance Físico FAO-56 para la zona '{zona.zona_id}' ({zona.especie}, Etapa {zona.etapa_fenologica}):\n"
            f"- Humedad actual del suelo: {contexto.humedad_suelo:.2f}%\n"
            f"- Temperatura ambiental compensada (AHT21-ENS160): {contexto.temperatura:.1f}°C\n"
            f"- Luminosidad (VEML7700): {contexto.luminosidad:.1f} lux\n"
            f"- Humedad ambiente: {contexto.humedad_ambiente:.1f}%\n"
            f"- Parámetros Suelo Franco-Arenoso: TAW={zona.taw_mm:.1f} mm, RAW={zona.raw_mm:.1f} mm, "
            f"theta_umbral={zona.theta_umbral_pct:.1f}%, Ib={zona.ib_mm_h:.1f} mm/h\n"
            f"- Humedad crítica Hc: {zona.hc:.1f}% | Rango óptimo [Hmin, Hmax]: [{zona.h_min:.1f}%, {zona.h_max:.1f}%]\n"
            f"- Límites de pulso [tmin, tmax]: [{zona.t_min}s, {zona.t_max}s] | Descanso Delta_min: {zona.delta_min_min:.1f} min\n"
            f"- Minutos desde el último riego: {minutos_ultimo:.1f} min | Calidad de sonda: {contexto.calidad_lectura}\n"
            f"- Hora del día: {hora_float:.2f}h\n"
            f"- Contrato Diagnóstico Determinista Nivel 2: {contrato_json_str}\n\n"
            f"Evalúa las herramientas pertinentes y emite una salida terminal obligatoria."
        )

    def _ejecutar_gemini_function_calling(
        self,
        contexto: ContextoEvaluacion,
        zona: ZonaCultivo,
        ahora: datetime,
    ) -> Union[ResultadoTerminalPropuesta, ResultadoTerminalSinEvidencia]:
        """Coordina la sesión multi-paso con Gemini Function Calling (REST v1beta o SDK google-genai)."""
        salida_capturada: Dict[str, Any] = {"propuesta": None, "sin_evidencia": None}
        diag = contexto.diagnostico
        hallazgos_activos: List[str] = list(diag.get("hallazgos", [])) if isinstance(diag, dict) else []
        if contexto.calidad_lectura == "ADVERTENCIA" and "SONDA_SOSPECHOSA" not in hallazgos_activos:
            hallazgos_activos.append("SONDA_SOSPECHOSA")

        herramientas_fn, mapa_herramientas = self._construir_mapa_herramientas(
            contexto=contexto,
            zona=zona,
            hallazgos_activos=hallazgos_activos,
            salida_capturada=salida_capturada,
        )
        prompt_usuario = self._construir_prompt_usuario(contexto, zona, ahora)

        # Caso A: Cliente REST nativo (GeminiRESTClient) o cliente con interfaz generar_turno
        if hasattr(self.client, "generar_turno"):
            contents: List[Dict[str, Any]] = [
                {"role": "user", "parts": [{"text": prompt_usuario}]}
            ]
            for _paso in range(self.max_pasos):
                respuesta_json = self.client.generar_turno(
                    contents=contents,
                    system_instruction=SYSTEM_INSTRUCTION_AGRONOMO,
                    declaraciones_herramientas=DECLARACIONES_HERRAMIENTAS_GEMINI,
                    temperature=0.1,
                )
                candidates = respuesta_json.get("candidates", [])
                if not candidates:
                    break
                content_model = candidates[0].get("content", {})
                parts = content_model.get("parts", [])
                if not parts:
                    break

                contents.append({"role": "model", "parts": parts})
                respuestas_herramientas: List[Dict[str, Any]] = []

                for part in parts:
                    fn_call = part.get("functionCall")
                    if not fn_call:
                        continue
                    nombre_fn = fn_call.get("name", "")
                    args_fn = fn_call.get("args", {}) or {}
                    if nombre_fn in mapa_herramientas:
                        resultado_fn = mapa_herramientas[nombre_fn](**args_fn)
                        respuestas_herramientas.append({
                            "functionResponse": {
                                "name": nombre_fn,
                                "response": {"result": resultado_fn},
                            }
                        })

                if salida_capturada["propuesta"] is not None:
                    return salida_capturada["propuesta"]
                if salida_capturada["sin_evidencia"] is not None:
                    return salida_capturada["sin_evidencia"]
                if not respuestas_herramientas:
                    break

                contents.append({"role": "user", "parts": respuestas_herramientas})

        # Caso B: Cliente SDK google-genai (o mock de SDK con chats.create)
        elif hasattr(self.client, "chats"):
            if GENAI_AVAILABLE and types is not None:
                config_obj = types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION_AGRONOMO,
                    tools=herramientas_fn,
                    temperature=0.1,
                )
            else:
                config_obj = {
                    "system_instruction": SYSTEM_INSTRUCTION_AGRONOMO,
                    "tools": herramientas_fn,
                    "temperature": 0.1,
                }

            chat = self.client.chats.create(
                model=self.model_name,
                config=config_obj,
            )
            chat.send_message(prompt_usuario)

        if salida_capturada["propuesta"] is not None:
            return salida_capturada["propuesta"]

        if salida_capturada["sin_evidencia"] is not None:
            return salida_capturada["sin_evidencia"]

        return ResultadoTerminalSinEvidencia("El modelo no ejecutó ninguna herramienta terminal.")

    def _validar_propuesta_determinista(
        self,
        propuesta: ResultadoTerminalPropuesta,
        zona: ZonaCultivo,
        ahora: datetime,
        humedad_actual: Optional[float] = None,
        min_desde_riego: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Ejecuta el Guardrail Determinista Cuádruple delegando en las invariantes del motor."""
        return self.agente_fallback._validar_propuesta_determinista(
            propuesta=propuesta,
            zona=zona,
            ahora=ahora,
            humedad_actual=humedad_actual,
            min_desde_riego=min_desde_riego,
        )

    def _obtener_zona_activa(self) -> ZonaCultivo:
        """Recupera la zona configurada o genera una por defecto."""
        zonas = self.repositorio.listar_zonas()
        if zonas:
            return zonas[0]
        zona_default = ZonaCultivo(
            zona_id="ZONA-DEFAULT",
            nombre_zona="Zona Invernadero UTB",
            especie="Capsicum spp.",
            humedad_critica_hc=40.0,
            banda_optima_hmin=60.0,
            banda_optima_hmax=75.0,
            duracion_min_tmin=5,
            duracion_max_tmax=30,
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
        """Almacena la trazabilidad de la decisión en operativa.db (Sección 10.2)."""
        try:
            self.repositorio.guardar_decision_auditoria({
                "zona_id": zona_id,
                "requiere_riego": requiere_riego,
                "duracion_segundos": duracion,
                "volumen_ml": volumen,
                "estrategia": estrategia,
                "motivo": motivo,
                "fragmentos_citados": fragmentos,
                "confianza": 0.95 if requiere_riego else 0.5,
            })
        except Exception as e:
            logger.error(f"[AgenteGemini] Fallo al registrar auditoría de decisión: {e}")
