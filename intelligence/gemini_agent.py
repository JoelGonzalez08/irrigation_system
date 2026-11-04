"""Agente de Decisión Predictivo basado en Google Gemini con Function Calling Nativo y Guardrails Deterministas.
Conforme a las especificaciones de la Sección 11 del informe de ingeniería y la Fase C.
Integra:
1. Google GenAI SDK (gemini-1.5-flash) con arnés cerrado de 6 herramientas.
2. Validación determinista triple: Anti-alucinación de citas FAO-56, límites físicos [t_min, t_max], descanso delta_min.
3. Fallback de contingencia transparente a inferencia local heurística y umbral fijo si no hay conexión o falla la API.
"""
from datetime import datetime, timezone
import logging
import os
from typing import Any, Dict, List, Optional, Tuple, Union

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
from .predictive_agent import AgentePredictivoRAG

logger = logging.getLogger("AgenteGeminiPredictivo")

SYSTEM_INSTRUCTION_AGRONOMO = """
Eres el Agente Inteligente Agronómico del Sistema IoT de Riego Predictivo de la Universidad Tecnológica de Bolívar (UTB, Cartagena de Indias).
Tu misión es monitorear los cultivos bajo cubierta y decidir de forma fundamentada y proactiva la activación de pulsos de riego.

ESPECIES BAJO SUPERVISIÓN:
1. Cultivo principal: Capsicum spp. (Ají picante) - Seleccionado por su adaptabilidad nativa a las condiciones heliofánicas y térmicas de Cartagena, prescindiendo de enfriamiento artificial.
2. Cultivo bioindicador: Ocimum basilicum (Albahaca) - Bioindicador de respuesta rápida ante estrés hídrico por marchitamiento precoz.

PRINCIPIO DETERMINISTA SUPREMO:
"El LLM propone, pero el código dispone". Toda propuesta de riego que emitas pasará de forma estricta por tres guardrails de validación determinista en código antes de que cualquier bomba se encienda.

POLÍTICA ESTRICTA ANTI-ALUCINACIÓN (GUARDRAIL DE CITAS):
- Queda terminantemente prohibido inventar o citar de memoria coeficientes o datos agronómicos.
- Debes consultar la base de conocimiento usando la herramienta `buscar_conocimiento`.
- Solo puedes citar identificadores ('fragmento_id') que hayan sido devueltos por `buscar_conocimiento` en esta misma sesión de razonamiento.
- Cualquier propuesta que cite fragmentos no recuperados en la sesión será rechazada automáticamente por el guardrail de seguridad.

FLUJO DE HERRAMIENTAS:
1. Llama a `consultar_tendencia` para conocer la tasa empírica reciente de desecación del sustrato.
2. Llama a `predecir_tiempo_a_umbral` para proyectar el tiempo restante antes de alcanzar la humedad crítica Hc mediante el modelo Gradient Boosting.
3. Llama a `consultar_pronostico` para evaluar lluvia esperada y demanda evaporativa ET0.
4. Llama a `buscar_conocimiento` para fundamentar la recomendación agronómica con las tablas de FAO-56.
5. Termina OBLIGATORIAMENTE con una de las dos salidas terminales:
   - `proponer_riego`: si hay necesidad o inminencia técnica de riego, detallando duración (segundos), justificación y la lista de fragmentos citados.
   - `declarar_sin_evidencia`: si la humedad del suelo es óptima o no existe justificación agronómica suficiente para regar.
"""


class AgenteGeminiPredictivo:
    """Motor de decisión predictivo potenciado por la API de Google Gemini con Function Calling."""

    def __init__(
        self,
        arnes_herramientas: ArnesHerramientasAgente,
        repositorio_operativo: RepositorioOperativo,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        client: Optional[Any] = None,
        agente_fallback: Optional[Any] = None,
        max_pasos_razonamiento: int = 6
    ):
        self.arnes = arnes_herramientas
        self.repositorio = repositorio_operativo
        self.api_key = (
            api_key
            or settings.GEMINI_API_KEY
            or settings.LLM_API_KEY
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("LLM_API_KEY")
        )
        self.model_name = model_name or settings.LLM_MODEL or "gemini-1.5-flash"
        self.timeout_seconds = timeout_seconds or settings.RAG_TIMEOUT_SECONDS
        self.max_pasos = max_pasos_razonamiento

        # Inyección o instanciación de cliente Gemini
        self.client = client
        if self.client is None and self.api_key and GENAI_AVAILABLE:
            try:
                self.client = genai.Client(api_key=self.api_key)
                logger.info(f"[AgenteGemini] Cliente Gemini inicializado con modelo '{self.model_name}'.")
            except Exception as e:
                logger.warning(f"[AgenteGemini] No se pudo inicializar cliente Gemini ({e}). Modo fallback activo.")
                self.client = None

        # Agente determinista local de respaldo (Fase 6 / Heurístico RAG)
        self.agente_fallback = agente_fallback or AgentePredictivoRAG(
            arnes_herramientas=self.arnes,
            repositorio_operativo=self.repositorio,
            max_pasos_razonamiento=self.max_pasos
        )

    def esta_disponible() -> bool:
        """Indica si el cliente de Gemini y la API Key están configurados y disponibles."""
        return self.client is not None

    def esta_disponible(self) -> bool:
        """Indica si el cliente de Gemini y la API Key están configurados y disponibles."""
        return self.client is not None

    def predecir_demanda(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Punto de entrada compatible con el protocolo IAgentePredictivo del patrón Strategy."""
        zona = self._obtener_zona_activa()
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        self.arnes.reset_sesion()

        # 1. Fallback inmediato si no hay cliente Gemini configurado (Modo offline / desarrollo sin API key)
        if not self.esta_disponible():
            logger.info(
                "[AgenteGemini] API Key no configurada o modo offline. "
                "Delegando inferencia en AgentePredictivoRAG local determinista."
            )
            return self.agente_fallback.predecir_demanda(contexto)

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
                estrategia="GEMINI_SIN_EVIDENCIA"
            )
            return DecisionRiego(
                requiere_riego=False,
                motivo=f"[Gemini: Sin evidencia] {salida_terminal.motivo}",
                estrategia="GEMINI_SIN_EVIDENCIA"
            )

        # 4. Procesar salida terminal: Propuesta de riego -> Someter a Guardrails Deterministas
        if isinstance(salida_terminal, ResultadoTerminalPropuesta):
            valida, motivo_error = self._validar_propuesta_determinista(salida_terminal, zona, ahora)
            if not valida:
                logger.warning(f"[AgenteGemini] Propuesta RECHAZADA por guardrail de código: {motivo_error}")
                self._auditar_decision(
                    zona_id=zona.zona_id,
                    requiere_riego=False,
                    duracion=salida_terminal.duracion_segundos,
                    volumen=salida_terminal.volumen_ml,
                    motivo=f"Rechazado por guardrail: {motivo_error}",
                    fragmentos=salida_terminal.fragmentos_citados,
                    estrategia="GEMINI_RECHAZO_DETERMINISTA"
                )
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"[Rechazo Guardrail Determinista] {motivo_error}",
                    estrategia="GEMINI_RECHAZO_DETERMINISTA"
                )

            # Propuesta verificada y aceptada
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
                estrategia="GEMINI_PREDICTIVA_RAG"
            )
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=salida_terminal.duracion_segundos,
                volumen_ml=salida_terminal.volumen_ml,
                motivo=salida_terminal.justificacion,
                estrategia="GEMINI_PREDICTIVA_RAG"
            )

        # 5. Si no hubo propuesta explícita válida, fallback seguro
        logger.info("[AgenteGemini] Salida ambigua del modelo. Ejecutando fallback a AgentePredictivoRAG.")
        return self.agente_fallback.predecir_demanda(contexto)

    def _ejecutar_gemini_function_calling(
        self,
        contexto: ContextoEvaluacion,
        zona: ZonaCultivo,
        ahora: datetime
    ) -> Union[ResultadoTerminalPropuesta, ResultadoTerminalSinEvidencia]:
        """Coordina la sesión con Gemini Function Calling y captura la herramienta terminal."""
        salida_capturada: Dict[str, Any] = {"propuesta": None, "sin_evidencia": None}

        # Construir funciones locales asociadas al arnés de 6 herramientas
        def buscar_conocimiento(consulta: str) -> list:
            """Busca información agronómica y coeficientes de cultivo en la base de datos FAO-56."""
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
            minutos_desde_ultimo_riego: float
        ) -> dict:
            """Proyecta mediante el modelo Gradient Boosting cuántos minutos restan antes de alcanzar el umbral crítico Hc."""
            return self.arnes.predecir_tiempo_a_umbral(
                humedad_actual=humedad_actual,
                humedad_critica_hc=humedad_critica_hc,
                temperatura=temperatura,
                luminosidad=luminosidad,
                hora_del_dia=hora_del_dia,
                minutos_desde_ultimo_riego=minutos_desde_ultimo_riego
            )

        def consultar_pronostico() -> dict:
            """Consulta en vivo el pronóstico meteorológico externo de lluvia y evapotranspiración FAO (ET0)."""
            return self.arnes.consultar_pronostico()

        def proponer_riego(
            duracion_segundos: int,
            justificacion: str,
            fragmentos_citados: list[str]
        ) -> str:
            """Salida terminal 1: Propone formalmente la activación del riego con su debida justificación y citas."""
            salida_capturada["propuesta"] = self.arnes.proponer_riego(
                zona=zona,
                duracion_segundos=duracion_segundos,
                justificacion=justificacion,
                fragmentos_citados=fragmentos_citados,
                humedad_actual=contexto.humedad_suelo
            )
            return "Propuesta de riego registrada formalmente para validación determinista."

        def declarar_sin_evidencia(motivo: str) -> str:
            """Salida terminal 2: Declara que no hay evidencia suficiente o que el suelo no requiere riego."""
            salida_capturada["sin_evidencia"] = self.arnes.declarar_sin_evidencia(motivo)
            return "Declaración sin evidencia registrada."

        herramientas = [
            buscar_conocimiento,
            consultar_tendencia,
            predecir_tiempo_a_umbral,
            consultar_pronostico,
            proponer_riego,
            declarar_sin_evidencia
        ]

        hora_float = ahora.hour + (ahora.minute / 60.0)
        minutos_ultimo = self.repositorio.minutos_desde_ultimo_riego(zona.zona_id)

        prompt_usuario = (
            f"Telemetría actual para la zona '{zona.zona_id}' ({zona.especie}):\n"
            f"- Humedad actual del suelo: {contexto.humedad_suelo:.2f}%\n"
            f"- Temperatura ambiental: {contexto.temperatura:.1f}°C\n"
            f"- Luminosidad: {contexto.luminosidad:.1f} lux\n"
            f"- Humedad ambiente: {contexto.humedad_ambiente:.1f}%\n"
            f"- Humedad crítica Hc: {zona.hc:.1f}%\n"
            f"- Rango óptimo [Hmin, Hmax]: [{zona.h_min:.1f}%, {zona.h_max:.1f}%]\n"
            f"- Límites de pulso [tmin, tmax]: [{zona.t_min}s, {zona.t_max}s]\n"
            f"- Minutos desde el último riego: {minutos_ultimo:.1f} min\n"
            f"- Hora del día: {hora_float:.2f}h\n\n"
            f"Evalúa las herramientas pertinentes y emite una salida terminal obligatoria."
        )

        # Iniciar chat con configuración de herramientas y automatic function calling
        chat = self.client.chats.create(
            model=self.model_name,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION_AGRONOMO,
                tools=herramientas,
                temperature=0.1
            )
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
        ahora: datetime
    ) -> Tuple[bool, str]:
        """Ejecuta los tres guardrails deterministas obligatorios de la Sección 11.5."""
        # 1. Guardrail de Citas Anti-Alucinación
        if not propuesta.fragmentos_citados:
            return False, "Política anti-alucinación: La propuesta no incluyó citas agronómicas justificativas."

        fragmentos_validos = set(self.arnes.fragmentos_recuperados_en_sesion.keys())
        for frag_id in propuesta.fragmentos_citados:
            if frag_id not in fragmentos_validos:
                return (
                    False,
                    f"Política anti-alucinación violada: Fragmento citado '{frag_id}' no fue recuperado en esta consulta."
                )

        # 2. Guardrails de duración física [t_min, t_max] y descanso mínimo delta_min
        valida_zona, motivo_zona = zona.validar_propuesta_riego(propuesta.duracion_segundos, ahora)
        if not valida_zona:
            return False, motivo_zona

        return True, ""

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
                "confianza": 0.95 if requiere_riego else 0.5
            })
        except Exception as e:
            logger.error(f"[AgenteGemini] Fallo al registrar auditoría de decisión: {e}")
