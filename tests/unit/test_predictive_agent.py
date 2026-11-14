"""Pruebas unitarias para el Arnés de Herramientas, Guardrails Deterministas y Agente Predictivo RAG (Fase 6)."""
import os
import tempfile
from datetime import datetime, timezone, timedelta
import pytest

from core.models import ZonaCultivo
from core.services import AnalisisHistorico
from core.strategies import ContextoEvaluacion, EstrategiaPredictiva
from infrastructure.persistence import RepositorioConocimiento, RepositorioOperativo
from intelligence import (
    AgentePredictivoRAG,
    ArnesHerramientasAgente,
    ModeloTasaSecado,
    OpenMeteoClient,
    RAGEngine,
    ResultadoTerminalPropuesta,
)


from unittest.mock import MagicMock


@pytest.fixture(scope="module")
def rag_corpus_compartido(tmp_path_factory):
    """Indexa el corpus agronómico una única vez por módulo para evitar re-indexar en cada test."""
    base_dir = tmp_path_factory.mktemp("rag_predictive_module")
    con_path = str(base_dir / "test_conocimiento_agente.db")
    repo_con = RepositorioConocimiento(con_path, enable_wal=False)
    rag = RAGEngine(repo_con)
    rag.cargar_corpus_predeterminado(incluir_pdfs=False)
    return rag


@pytest.fixture
def entorno_agente(rag_corpus_compartido):
    """Configura el entorno completo del agente con base operativa temporal y RAG compartido."""
    temp_dir = tempfile.mkdtemp()
    op_path = os.path.join(temp_dir, "test_operativa_agente.db")

    repo_op = RepositorioOperativo(op_path, enable_wal=False)

    # 1. Configurar zona de cultivo
    zona = ZonaCultivo(
        zona_id="ZONA-TOMATE-RAG",
        nombre_zona="Invernadero Tomate",
        especie="Tomate",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=25,
        intervalo_min_delta_minutos=10.0,
        caudal_bomba_q_ml_s=25.0
    )
    repo_op.guardar_o_actualizar_zona(zona)

    # 2. Componentes analíticos y meteorológicos (mock offline rápido para unit test)
    analisis = AnalisisHistorico(repo_op)
    modelo_secado = ModeloTasaSecado(model_file_path=None)
    weather = MagicMock(spec=OpenMeteoClient)
    weather.consultar_pronostico_en_vivo.return_value = {
        "origen": "FALLBACK_CLIMATOLOGICO_LOCAL",
        "temperatura_ext_c": 29.5,
        "humedad_ext_pct": 72.0,
        "et0_dia_mm": 4.5,
        "et0_proximas_6h_mm": 1.35,
        "probabilidad_lluvia_max_pct": 10.0,
        "precipitacion_acumulada_mm": 0.0,
    }

    # 3. Arnés y Agente
    arnes = ArnesHerramientasAgente(
        rag_engine=rag_corpus_compartido,
        analisis_historico=analisis,
        modelo_tasa_secado=modelo_secado,
        weather_client=weather
    )
    agente = AgentePredictivoRAG(
        arnes_herramientas=arnes,
        repositorio_operativo=repo_op,
        max_pasos_razonamiento=6
    )

    yield agente, arnes, repo_op, zona
    # Limpieza
    for p in (op_path,):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass


def test_arnes_herramientas_ejecucion(entorno_agente):
    """Verifica que las 6 herramientas del arnés (Tabla 8) respondan estructuradamente."""
    _, arnes, _, zona = entorno_agente
    arnes.reset_sesion()

    # Herramienta 1: buscar_conocimiento
    frags = arnes.buscar_conocimiento("humedad critica para cultivo de tomate")
    assert len(frags) > 0
    assert len(arnes.fragmentos_recuperados_en_sesion) > 0

    # Herramienta 2: consultar_tendencia
    tend = arnes.consultar_tendencia(zona.zona_id)
    assert "zona_id" in tend
    assert "tasa_desecacion_actual_pct_hora" in tend

    # Herramienta 3: predecir_tiempo_a_umbral
    res_umbral = arnes.predecir_tiempo_a_umbral(
        humedad_actual=48.0,
        humedad_critica_hc=40.0,
        temperatura=27.0,
        luminosidad=0.8,
        hora_del_dia=14.0,
        minutos_desde_ultimo_riego=60.0
    )
    assert "tiempo_hasta_umbral_minutos" in res_umbral
    assert "tasa_secado_proyectada_r_hat" in res_umbral

    # Herramienta 4: consultar_pronostico
    pron = arnes.consultar_pronostico()
    assert "et0_dia_mm" in pron

    # Herramienta 5: proponer_riego (Terminal 1)
    prop = arnes.proponer_riego(zona, duracion_segundos=12, justificacion="Prueba", fragmentos_citados=["f1"])
    assert prop.activar is True
    assert prop.duracion_segundos == 12

    # Herramienta 6: declarar_sin_evidencia (Terminal 2)
    sin_ev = arnes.declarar_sin_evidencia("Datos insuficientes")
    assert sin_ev.motivo == "Datos insuficientes"


def test_guardrails_deterministas_rechazo_anti_alucinacion(entorno_agente):
    """Verifica el rechazo determinista si el agente intenta citar un fragmento no recuperado (Regla 1)."""
    agente, arnes, _, zona = entorno_agente
    arnes.reset_sesion()
    ahora = datetime.now(timezone.utc)

    # 1. Recuperar legítimamente fragmentos
    arnes.buscar_conocimiento("tomate requerimientos hidricos")

    # 2. Propuesta que intenta citar un ID inventado / alucinado
    propuesta_alucinada = ResultadoTerminalPropuesta(
        activar=True,
        duracion_segundos=15,
        volumen_ml=375.0,
        justificacion="Inventando evidencia que no existe",
        fragmentos_citados=["ID_INVENTADO_NO_EXISTENTE"]
    )

    valida, motivo = agente._validar_propuesta_determinista(propuesta_alucinada, zona, ahora)
    assert valida is False
    assert "Política anti-alucinación violada" in motivo


def test_guardrails_deterministas_limites_y_descanso(entorno_agente):
    """Verifica el rechazo determinista si se violan los límites [t_min, t_max] o delta_min (Reglas 2 y 3)."""
    agente, arnes, _, zona = entorno_agente
    arnes.reset_sesion()
    ahora = datetime.now(timezone.utc)

    # Recuperar fragmento legítimo
    frags = arnes.buscar_conocimiento("humedad critica para cultivo de tomate")
    assert len(frags) > 0
    frag_id_real = frags[0]["fragmento_id"]

    # 1. Violación Regla 2: Duración fuera de rango (t_max es 25s, propone 50s)
    propuesta_excesiva = ResultadoTerminalPropuesta(
        activar=True,
        duracion_segundos=50,
        volumen_ml=1250.0,
        justificacion="Riego excesivo",
        fragmentos_citados=[frag_id_real]
    )
    valida_dur, motivo_dur = agente._validar_propuesta_determinista(propuesta_excesiva, zona, ahora)
    assert valida_dur is False
    assert "fuera de los límites permitidos" in motivo_dur

    # 2. Violación Regla 3: Intervalo mínimo delta_min (10 min)
    zona.registrar_riego(ahora)
    dos_minutos_despues = ahora + timedelta(minutes=2)

    propuesta_inmediata = ResultadoTerminalPropuesta(
        activar=True,
        duracion_segundos=15,
        volumen_ml=375.0,
        justificacion="Riego antes de delta_min",
        fragmentos_citados=[frag_id_real]
    )
    valida_delta, motivo_delta = agente._validar_propuesta_determinista(propuesta_inmediata, zona, dos_minutos_despues)
    assert valida_delta is False
    assert "Intervalo mínimo no cumplido" in motivo_delta


def test_agente_predictivo_end_to_end_y_auditoria(entorno_agente):
    """Verifica la ejecución del ciclo completo del agente y la persistencia de auditoría."""
    agente, _, repo_op, zona = entorno_agente

    # Contexto 1: Suelo en condición de riesgo (42% de humedad, cerca de Hc=40%)
    ctx_riesgo = ContextoEvaluacion(
        humedad_suelo=42.0,
        temperatura=30.0,
        luminosidad=0.85,
        hora_actual=datetime.now(timezone.utc)
    )
    decision = agente.predecir_demanda(ctx_riesgo)

    assert decision.requiere_riego is True
    assert decision.estrategia == "PREDICTIVA_RAG"
    assert zona.t_min <= decision.duracion_segundos <= zona.t_max

    # Contexto 2: Suelo en condición óptima (70% humedad) -> Debe declarar sin evidencia y no regar
    ctx_optimo = ContextoEvaluacion(
        humedad_suelo=70.0,
        temperatura=25.0,
        luminosidad=0.4,
        hora_actual=datetime.now(timezone.utc)
    )
    decision_optima = agente.predecir_demanda(ctx_optimo)
    assert decision_optima.requiere_riego is False

    # Verificar que las decisiones quedaron registradas en la tabla decisiones_auditoria (Sección 10.2)
    conn = repo_op._get_connection()
    try:
        filas = conn.execute("SELECT * FROM decisiones_auditoria;").fetchall()
        assert len(filas) >= 2
    finally:
        conn.close()


def test_integracion_agente_con_estrategia_predictiva(entorno_agente):
    """Verifica que EstrategiaPredictiva delegue limpiamente en AgentePredictivoRAG."""
    agente, _, _, _ = entorno_agente
    estrategia = EstrategiaPredictiva(agente_predictivo=agente)

    ctx = ContextoEvaluacion(
        humedad_suelo=41.5,
        temperatura=29.0,
        luminosidad=0.75
    )
    decision = estrategia.evaluar(ctx)

    assert decision.requiere_riego is True
    assert decision.estrategia == "PREDICTIVA_RAG"


def test_rag_tres_capas_suelo_franco_arenoso_y_reglas_sistema(entorno_agente):
    """Verifica la indexación y búsqueda diferenciada en Capa 1 (Agronomía) y Capa 2 (Reglas del Sistema)."""
    _, arnes, _, _ = entorno_agente
    arnes.reset_sesion()

    # Capa 1 (Agronomía): Suelo Franco-Arenoso Saxton & Rawls (2006)
    frags_suelo = arnes.buscar_conocimiento(
        "suelo franco arenoso Saxton Rawls capacidad de campo infiltracion basica",
        categoria="ESTATICA_AGRONOMIA",
    )
    assert len(frags_suelo) > 0
    assert any("18.0" in f["contenido"] or "Franco-Arenoso" in f["contenido"] for f in frags_suelo)

    # Capa 2 (Sistema): Reglas de bloqueo de relés y fórmulas F01-F34
    frags_reglas = arnes.buscar_conocimiento(
        "reglas bloqueo rele bomba ESPERAR_INFILTRACION SONDA_SOSPECHOSA F03 TAW",
        categoria="SISTEMA_REGLAS",
    )
    assert len(frags_reglas) > 0
    assert all(f["categoria"] == "SISTEMA_REGLAS" for f in frags_reglas)


def test_diagnostico_operativo_y_auditoria_formulas(entorno_agente):
    """Verifica las Funciones 1 y 2 del Agente: Diagnóstico Operativo en lenguaje natural y Auditoría Matemática."""
    agente, _, _, _ = entorno_agente
    from core.models.zona_cultivo import PIMENTON

    # Función 1: Agricultor pregunta por qué no encendió la bomba tras un riego hace 5 min (< Delta_min=20 min)
    ctx_bloqueado = ContextoEvaluacion(
        humedad_suelo=14.5,
        temperatura=31.0,
        luminosidad=22000.0,
        humedad_ambiente=55.0,
        min_desde_riego=5.0,
        calidad_lectura="ADVERTENCIA",
    )
    resp_op = agente.responder_consulta_operativa(
        "¿Por qué la bomba no encendió si la humedad bajó a 14.5%?",
        contexto=ctx_bloqueado,
        zona=PIMENTON,
    )
    assert "ESPERAR_INFILTRACION" in resp_op["explicacion"]
    assert "SONDA_SOSPECHOSA" in resp_op["explicacion"]
    assert len(resp_op["fragmentos_citados"]) > 0

    # Función 2: Auditoría de las ecuaciones F03 (TAW=20 mm), F04 (RAW=6 mm), F05 (umbral=15%)
    auditoria = agente.auditar_decision_y_formulas(humedad_actual=14.0, zona=PIMENTON)
    desglose = auditoria["desglose_formulas"]
    assert desglose["F03_TAW_mm"]["resultado_mm"] == pytest.approx(20.0, abs=0.1)
    assert desglose["F04_RAW_mm"]["resultado_mm"] == pytest.approx(6.0, abs=0.1)
    assert desglose["F05_theta_umbral_pct"]["resultado_pct"] == pytest.approx(15.0, abs=0.1)
    assert len(auditoria["fragmentos_citados"]) > 0


def test_gobernanza_hitl_sonda_sospechosa_y_resolucion(entorno_agente):
    """Verifica que ante SONDA_SOSPECHOSA el agente retenga el riego en un Ticket HITL hasta aprobación humana."""
    agente, _, _, _ = entorno_agente

    ctx_hitl = ContextoEvaluacion(
        humedad_suelo=41.0,
        temperatura=31.0,
        luminosidad=0.85,
        calidad_lectura="ADVERTENCIA",
        diagnostico={
            "invoca_nivel3": True,
            "hallazgos": ["SONDA_SOSPECHOSA", "VPD_ALTO"],
            "decision_nivel2": "NO_REGAR",
        },
    )
    decision_retenida = agente.predecir_demanda(ctx_hitl)
    assert decision_retenida.requiere_riego is False
    assert decision_retenida.modo_ejecucion == "REQUIERE_APROBACION_HUMANA"
    assert decision_retenida.ticket_hitl_id is not None

    # El operador aprueba el ticket desde la interfaz HMI
    decision_aprobada = agente.resolver_ticket_hitl(
        decision_retenida.ticket_hitl_id,
        aprobado=True,
        comentario_operador="Sonda verificada visualmente en cama 1",
    )
    assert decision_aprobada is not None
    assert decision_aprobada.requiere_riego is True
    assert decision_aprobada.modo_ejecucion == "AUTONOMO"


def test_pdf_ingestion_pipeline_y_adaptadores():
    """Verifica la extracción de tablas a Markdown y el pipeline de ingesta PDF sin dependencias externas."""
    from intelligence.ingestion.pdf_loader import PDFIngestionPipeline

    pipeline = PDFIngestionPipeline()
    md_tabla = pipeline._tabla_a_markdown([
        ["Textura USDA", "theta_FC (%)", "theta_WP (%)", "Ib (mm/h)"],
        ["Franco-Arenoso", "18.0", "8.0", "25.0"],
    ])
    assert "| Textura USDA | theta_FC (%) | theta_WP (%) | Ib (mm/h) |" in md_tabla
    assert "| Franco-Arenoso | 18.0 | 8.0 | 25.0 |" in md_tabla

    # Simular un flujo PDF mínimo con operador Tj
    fake_pdf = b"%PDF-1.4\nstream\n(Suelo Franco Arenoso Saxton Rawls TAW 20 mm) Tj\nendstream\n%%EOF"
    doc = pipeline.extraer_desde_bytes(fake_pdf, nombre_archivo="test_saxton.pdf")
    assert "Suelo Franco Arenoso" in doc.texto_completo_integrado
    frags = pipeline.fragmentar_documento_pdf(doc)
    assert len(frags) == 1
    assert frags[0]["meta"]["categoria"] == "ESTATICA_AGRONOMIA"

