"""Pruebas unitarias para el Agente Predictivo basado en Google Gemini (Fase C).
Valida:
1. Operación en modo offline / sin API Key (fallback inmediato a heurística local).
2. Guardrail 1: Rechazo determinista por anti-alucinación de citas agronómicas.
3. Guardrail 2: Rechazo determinista por violación de límites físicos de pulso [t_min, t_max].
4. Guardrail 3: Rechazo determinista por no cumplir el intervalo mínimo delta_min.
5. Aceptación formal de propuesta verificada con Function Calling y citas de FAO-56.
6. Manejo de declaración terminal 'sin evidencia'.
7. Resiliencia y fallback automático ante excepciones de red o timeout de la API.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
import pytest

from core.models import ZonaCultivo
from core.services import AnalisisHistorico
from core.strategies.base import ContextoEvaluacion, DecisionRiego
from infrastructure.persistence import RepositorioConocimiento, RepositorioOperativo
from intelligence.agent_tools import ArnesHerramientasAgente
from intelligence.drying_rate_model import ModeloTasaSecado
from intelligence.gemini_agent import AgenteGeminiPredictivo
from intelligence.rag_engine import RAGEngine
from intelligence.weather_client import OpenMeteoClient


@pytest.fixture
def gemini_env_setup(tmp_path):
    """Configura el entorno de prueba con SQLite, arnés de herramientas y zona activa."""
    db_file = str(tmp_path / "operativa_gemini_test.db")
    db_con = str(tmp_path / "conocimiento_gemini_test.db")
    repo = RepositorioOperativo(db_file)
    repo_con = RepositorioConocimiento(db_con)

    zona = ZonaCultivo(
        zona_id="ZONA-TEST-GEMINI",
        nombre_zona="Invernadero Ají y Albahaca",
        especie="Capsicum spp.",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=30,
        intervalo_min_delta_minutos=15.0,
        caudal_bomba_q_ml_s=25.0,
    )
    repo.guardar_o_actualizar_zona(zona)

    rag = RAGEngine(repo_con)
    rag.cargar_corpus_predeterminado()
    analisis = AnalisisHistorico(repo)
    modelo = ModeloTasaSecado(model_file_path=None)
    weather = OpenMeteoClient()

    arnes = ArnesHerramientasAgente(
        rag_engine=rag,
        analisis_historico=analisis,
        modelo_tasa_secado=modelo,
        weather_client=weather,
    )
    return repo, zona, arnes


def test_gemini_agente_modo_offline_sin_api_key(gemini_env_setup):
    """Valida que ante ausencia de API Key el sistema opere transparentemente con el fallback local."""
    repo, zona, arnes = gemini_env_setup

    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key=None,
        client=None,
    )
    assert agente.esta_disponible() is False

    contexto = ContextoEvaluacion(
        humedad_suelo=65.0,
        temperatura=27.0,
        luminosidad=500.0,
        humedad_ambiente=60.0,
    )
    decision = agente.predecir_demanda(contexto)
    assert isinstance(decision, DecisionRiego)
    # Suelo con humedad óptima (65%) -> no debe requerir riego
    assert decision.requiere_riego is False


def test_gemini_agente_guardrail_anti_alucinacion_rechazo(gemini_env_setup):
    """Valida el Guardrail 1: Rechazo inmediato si el LLM cita un fragmento que no recuperó."""
    repo, zona, arnes = gemini_env_setup

    mock_client = MagicMock()
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key="fake-key-for-test",
        client=mock_client,
    )

    # Simular que el chat ejecuta proponer_riego con cita inventada
    def fake_send_message(prompt):
        # El LLM intenta proponer riego citando un fragmento alucinado
        arnes.proponer_riego(
            zona=zona,
            duracion_segundos=15,
            justificacion="Riego necesario según mis conocimientos generales",
            fragmentos_citados=["FAO56-ALUCINADO-999"],
            humedad_actual=38.0,
        )

    mock_chat = MagicMock()
    mock_chat.send_message.side_effect = fake_send_message
    mock_client.chats.create.return_value = mock_chat

    # Forzar simulación de proponer_riego capturada
    def simular_function_calling(contexto, zona, ahora):
        return arnes.proponer_riego(
            zona=zona,
            duracion_segundos=15,
            justificacion="Riego con cita alucinada",
            fragmentos_citados=["FAO56-ALUCINADO-999"],
        )

    agente._ejecutar_gemini_function_calling = simular_function_calling

    contexto = ContextoEvaluacion(humedad_suelo=38.0, temperatura=28.0)
    decision = agente.predecir_demanda(contexto)

    # Debe ser rechazado deterministamente
    assert decision.requiere_riego is False
    assert decision.estrategia == "GEMINI_RECHAZO_DETERMINISTA"
    assert "Política anti-alucinación violada" in decision.motivo


def test_gemini_agente_guardrail_limites_fisicos(gemini_env_setup):
    """Valida el Guardrail 2: Rechazo si el LLM propone una duración fuera de [t_min, t_max]."""
    repo, zona, arnes = gemini_env_setup

    mock_client = MagicMock()
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key="fake-key",
        client=mock_client,
    )

    # El LLM recupera fragmento legítimo durante la sesión pero propone 120 segundos (máximo t_max es 30s)
    def simular_propuesta_excesiva(contexto, zona, ahora):
        arnes.fragmentos_recuperados_en_sesion["FAO56-KC-TEST"] = {"titulo": "Tabla 12"}
        return arnes.proponer_riego(
            zona=zona,
            duracion_segundos=120,
            justificacion="Dosis masiva",
            fragmentos_citados=["FAO56-KC-TEST"],
        )

    agente._ejecutar_gemini_function_calling = simular_propuesta_excesiva

    contexto = ContextoEvaluacion(humedad_suelo=35.0, temperatura=30.0)
    decision = agente.predecir_demanda(contexto)

    assert decision.requiere_riego is False
    assert decision.estrategia == "GEMINI_RECHAZO_DETERMINISTA"
    assert "fuera de los límites permitidos" in decision.motivo


def test_gemini_agente_guardrail_descanso_minimo(gemini_env_setup):
    """Valida el Guardrail 3: Rechazo si se intenta regar antes de transcurrir delta_min."""
    repo, zona, arnes = gemini_env_setup

    mock_client = MagicMock()
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key="fake-key",
        client=mock_client,
    )

    # Registrar un riego hace solo 3 minutos (delta_min es 15 minutos)
    ahora = datetime.now(timezone.utc)
    zona.registrar_riego(ahora - timedelta(minutes=3))
    repo.guardar_o_actualizar_zona(zona)

    def simular_propuesta(contexto, z, ts):
        arnes.fragmentos_recuperados_en_sesion["FAO56-VALIDO-01"] = {"titulo": "KC Albahaca"}
        return arnes.proponer_riego(
            zona=z,
            duracion_segundos=15,
            justificacion="Riego prematuro",
            fragmentos_citados=["FAO56-VALIDO-01"],
        )

    agente._ejecutar_gemini_function_calling = simular_propuesta

    contexto = ContextoEvaluacion(humedad_suelo=38.0, temperatura=28.0, hora_actual=ahora)
    decision = agente.predecir_demanda(contexto)

    assert decision.requiere_riego is False
    assert decision.estrategia == "GEMINI_RECHAZO_DETERMINISTA"
    assert "Intervalo mínimo no cumplido" in decision.motivo


def test_gemini_agente_propuesta_aceptada_con_citas_fao56(gemini_env_setup):
    """Valida la aceptación completa cuando el LLM cita evidencia legítima y cumple los guardrails."""
    repo, zona, arnes = gemini_env_setup

    mock_client = MagicMock()
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key="fake-key",
        client=mock_client,
    )

    # Asegurar que no haya riego reciente
    zona.ultimo_riego_timestamp = None
    repo.guardar_o_actualizar_zona(zona)

    frag_id = "FAO56-P-AJI-01"

    def simular_propuesta_valida(contexto, z, ts):
        arnes.fragmentos_recuperados_en_sesion[frag_id] = {
            "titulo": "Agotamiento hídrico Capsicum spp.",
            "contenido": "Fracción de agotamiento p = 0.30",
        }
        return arnes.proponer_riego(
            zona=z,
            duracion_segundos=18,
            justificacion="Humedad en 38% por debajo de Hc (40%). Citando tabla FAO-56 p=0.30.",
            fragmentos_citados=[frag_id],
        )

    agente._ejecutar_gemini_function_calling = simular_propuesta_valida

    contexto = ContextoEvaluacion(humedad_suelo=38.0, temperatura=29.0)
    decision = agente.predecir_demanda(contexto)

    assert decision.requiere_riego is True
    assert decision.duracion_segundos == 18
    assert decision.volumen_ml == 18 * 25.0
    assert decision.estrategia == "GEMINI_PREDICTIVA_RAG"


def test_gemini_agente_declarar_sin_evidencia(gemini_env_setup):
    """Valida el manejo de la salida terminal 'declarar_sin_evidencia'."""
    repo, zona, arnes = gemini_env_setup

    mock_client = MagicMock()
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key="fake-key",
        client=mock_client,
    )

    def simular_sin_evidencia(contexto, z, ts):
        return arnes.declarar_sin_evidencia(
            "Humedad actual en 68.5% dentro de la banda óptima. No se requiere riego."
        )

    agente._ejecutar_gemini_function_calling = simular_sin_evidencia

    contexto = ContextoEvaluacion(humedad_suelo=68.5, temperatura=26.0)
    decision = agente.predecir_demanda(contexto)

    assert decision.requiere_riego is False
    assert decision.estrategia == "GEMINI_SIN_EVIDENCIA"


def test_gemini_agente_contingencia_ante_excepcion_o_timeout(gemini_env_setup):
    """Valida que ante errores de red o cuota de la API se active el fallback sin interrumpir el control."""
    repo, zona, arnes = gemini_env_setup

    mock_client = MagicMock()
    agente = AgenteGeminiPredictivo(
        arnes_herramientas=arnes,
        repositorio_operativo=repo,
        api_key="fake-key",
        client=mock_client,
    )

    # Simular falla de cuota o desconexión en la API de Gemini
    def simular_error_api(contexto, z, ts):
        raise ConnectionError("503 Service Unavailable: Rate limit exceeded on Google GenAI endpoint.")

    agente._ejecutar_gemini_function_calling = simular_error_api

    contexto = ContextoEvaluacion(humedad_suelo=55.0, temperatura=27.0)
    decision = agente.predecir_demanda(contexto)

    # El fallback debe ejecutarse limpiamente retornando un DecisionRiego válido
    assert isinstance(decision, DecisionRiego)
