"""Pruebas unitarias para el Patrón Strategy (Algoritmos de Riego)."""
from datetime import datetime, time, timezone
from core.strategies import (
    ContextoEvaluacion,
    DecisionRiego,
    EstrategiaPredictiva,
    EstrategiaProgramadaHorario,
    EstrategiaUmbralFija,
)


def test_estrategia_umbral_fijo():
    """Verifica que la estrategia de umbral fijo solo active riego por debajo del umbral."""
    estrategia = EstrategiaUmbralFija(umbral_minimo=40.0, duracion_segundos=10)

    # Caso 1: Humedad por debajo del umbral (35%) -> Debe regar
    ctx_seco = ContextoEvaluacion(humedad_suelo=35.0)
    decision = estrategia.evaluar(ctx_seco)
    assert decision.requiere_riego is True
    assert decision.duracion_segundos == 10
    assert "inferior al umbral crítico" in decision.motivo

    # Caso 2: Humedad suficiente (45%) -> No debe regar
    ctx_humedo = ContextoEvaluacion(humedad_suelo=45.0)
    decision_humedo = estrategia.evaluar(ctx_humedo)
    assert decision_humedo.requiere_riego is False
    assert decision_humedo.duracion_segundos == 0


def test_estrategia_programada_horario():
    """Verifica que la estrategia por horario respete las ventanas y evite riegos duplicados."""
    estrategia = EstrategiaProgramadaHorario(
        hora_inicio=time(6, 0),
        hora_fin=time(6, 30),
        duracion_segundos=20
    )

    # 1. Fuera de ventana (a las 10:00)
    fecha_fuera = datetime(2026, 10, 5, 10, 0, tzinfo=timezone.utc)
    ctx_fuera = ContextoEvaluacion(humedad_suelo=30.0, hora_actual=fecha_fuera)
    dec_fuera = estrategia.evaluar(ctx_fuera)
    assert dec_fuera.requiere_riego is False

    # 2. Dentro de ventana (a las 06:15)
    fecha_dentro = datetime(2026, 10, 5, 6, 15, tzinfo=timezone.utc)
    ctx_dentro = ContextoEvaluacion(humedad_suelo=30.0, hora_actual=fecha_dentro)
    dec_dentro = estrategia.evaluar(ctx_dentro)
    assert dec_dentro.requiere_riego is True
    assert dec_dentro.duracion_segundos == 20

    # 3. Mismo día, aún dentro de la ventana (a las 06:20) -> No debe repetir
    fecha_repetida = datetime(2026, 10, 5, 6, 20, tzinfo=timezone.utc)
    ctx_repetido = ContextoEvaluacion(humedad_suelo=30.0, hora_actual=fecha_repetida)
    dec_repetido = estrategia.evaluar(ctx_repetido)
    assert dec_repetido.requiere_riego is False
    assert "ya ejecutado hoy" in dec_repetido.motivo


def test_estrategia_predictiva_anticipacion_y_fallback():
    """Verifica la anticipación por desecación acelerada y el fallback seguro."""
    estrategia = EstrategiaPredictiva(
        umbral_anticipacion_humedad=45.0,
        tasa_desecacion_alerta=2.0
    )

    # Anticipación: Humedad en 43% (> umbral fijo 40%), pero tasa de pérdida es 2.5%/h
    ctx_anticipado = ContextoEvaluacion(
        humedad_suelo=43.0,
        tasa_desecacion_estimada=2.5
    )
    dec_anticipada = estrategia.evaluar(ctx_anticipado)
    assert dec_anticipada.requiere_riego is True
    assert "Anticipación predictiva" in dec_anticipada.motivo

    # Fallback: Fallo de agente simulado (lanza excepción)
    class AgenteConFallo:
        def predecir_demanda(self, ctx):
            raise ConnectionError("Timeout al contactar modelo LLM")

    estrategia_con_fallo = EstrategiaPredictiva(agente_predictivo=AgenteConFallo())
    # Con humedad en 35%, a pesar del fallo de IA, debe conmutar al fallback convencional y regar
    dec_fallback = estrategia_con_fallo.evaluar(ContextoEvaluacion(humedad_suelo=35.0))
    assert dec_fallback.requiere_riego is True
    assert dec_fallback.estrategia == "FALLBACK_UMBRAL_CONVENCIONAL"


def test_estrategia_predictiva_contrato_diagnostico_y_factory():
    """Verifica el enrutamiento según invoca_nivel3 del contrato diagnóstico y la fábrica integrada."""
    from core.models import ZonaCultivo
    from core.strategies import construir_estrategia_predictiva_integrada

    zona = ZonaCultivo(
        nombre_zona="Zona Pimenton N3",
        especie="Capsicum",
        humedad_critica_hc=15.0,
        theta_fc=0.18,
        theta_wp=0.08,
        duracion_min_tmin=5,
        duracion_max_tmax=15,
        caudal_bomba_q_ml_s=20.0,
    )

    class AgenteMockN3:
        def predecir_demanda(self, ctx):
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=10,
                volumen_ml=200.0,
                motivo="Inferencia Nivel 3 por alta demanda evaporativa",
                estrategia="PREDICTIVA_RAG",
                codigo_decision="REGAR",
                pulsos_fraccionados_s=(10.0,),
            )

    estrategia = EstrategiaPredictiva(agente_predictivo=AgenteMockN3(), zona=zona)

    # Caso 1: invoca_nivel3 == False -> Se resuelve por Nivel 2 (estrategia_fallback)
    ctx_n2 = ContextoEvaluacion(
        humedad_suelo=17.0,  # En rango BUENO/MUY_BUENO
        diagnostico={"invoca_nivel3": False, "decision_nivel2": "NO_REGAR"},
    )
    dec_n2 = estrategia.evaluar(ctx_n2)
    assert dec_n2.requiere_riego is False
    assert "Nivel 2 Determinista" in dec_n2.motivo

    # Caso 2: invoca_nivel3 == True -> Se enruta al Agente N3
    ctx_n3 = ContextoEvaluacion(
        humedad_suelo=15.5,
        temperatura=33.0,
        diagnostico={"invoca_nivel3": True, "hallazgos": ["VPD_ALTO", "TEMPERATURA_ALERTA"]},
    )
    dec_n3 = estrategia.evaluar(ctx_n3)
    assert dec_n3.requiere_riego is True
    assert dec_n3.duracion_segundos == 10
    assert "Inferencia Nivel 3" in dec_n3.motivo

    # Caso 3: Verificar que la factory construir_estrategia_predictiva_integrada instancie correctamente
    estrategia_integrada = construir_estrategia_predictiva_integrada(zona=zona)
    assert isinstance(estrategia_integrada, EstrategiaPredictiva)
    assert estrategia_integrada.agente_predictivo is not None

