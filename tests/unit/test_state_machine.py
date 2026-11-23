"""Pruebas unitarias para la Máquina de Estados Finita (FSM) del Controlador."""
import pytest
from core.models import Actuador, EventoRiego, ZonaCultivo
from core.state_machine import (
    ControladorRiego,
    EmergencyStopActiveError,
    EstadoSistema,
    IrrigationDomainError,
    SubestadoAutomatico,
    SubestadoManual,
)
from core.strategies import EstrategiaUmbralFija


@pytest.fixture
def controlador_setup():
    """Crea una instancia configurada de ControladorRiego."""
    zona = ZonaCultivo(
        nombre_zona="Zona Test",
        especie="Albahaca",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=25,
        intervalo_min_delta_minutos=0.0,  # 0 para pruebas inmediatas
        caudal_bomba_q_ml_s=25.0
    )
    actuador = Actuador(limite_seguridad_segundos=15)
    estrategia = EstrategiaUmbralFija(umbral_minimo=40.0, duracion_segundos=5)

    eventos_registrados = []

    def captura_evento(ev: EventoRiego):
        eventos_registrados.append(ev)

    controlador = ControladorRiego(
        zona_cultivo=zona,
        estrategia_inicial=estrategia,
        actuador=actuador,
        on_evento_riego=captura_evento
    )
    controlador.iniciar_sistema()
    return controlador, eventos_registrados


def test_controlador_inicio_y_modos(controlador_setup):
    """Verifica la alternancia correcta entre Modo Automático y Modo Manual."""
    controlador, _ = controlador_setup
    assert controlador.estado == EstadoSistema.MODO_AUTOMATICO
    assert controlador.subestado_auto == SubestadoAutomatico.MONITOREANDO

    # Cambiar a modo manual
    controlador.alternar_modo(modo_manual=True)
    assert controlador.estado == EstadoSistema.MODO_MANUAL
    assert controlador.subestado_manual == SubestadoManual.ESPERANDO_COMANDO

    # Retornar a modo automático
    controlador.alternar_modo(modo_manual=False)
    assert controlador.estado == EstadoSistema.MODO_AUTOMATICO


def test_controlador_riego_automatico_por_telemetria(controlador_setup):
    """Verifica que la telemetría baja dispare el ciclo de riego automático."""
    controlador, eventos = controlador_setup

    # Telemetría con humedad adecuada (60%) -> No riega
    decision_ok = controlador.recibir_telemetria({"humedad_suelo": 60.0})
    assert decision_ok.requiere_riego is False
    assert len(eventos) == 0

    # Telemetría con suelo seco (35%) -> Ejecuta ciclo y genera EventoRiego
    decision_seco = controlador.recibir_telemetria({"humedad_suelo": 35.0})
    assert decision_seco.requiere_riego is True
    assert len(eventos) == 1
    assert eventos[0].duracion_segundos == 5
    assert "AUTO_UMBRAL_FIJO" in eventos[0].origen


def test_controlador_riego_manual(controlador_setup):
    """Verifica las reglas del ciclo de riego manual."""
    controlador, eventos = controlador_setup

    # Intentar regar manualmente en modo automático debe lanzar error de dominio
    with pytest.raises(IrrigationDomainError):
        controlador.ejecutar_ciclo_riego_manual(duracion_segundos=5)

    # Conmutar a manual y ejecutar
    controlador.alternar_modo(modo_manual=True)
    exito = controlador.ejecutar_ciclo_riego_manual(duracion_segundos=5)
    assert exito is True
    assert controlador.actuador.estado_actual is True
    assert controlador.subestado_manual == SubestadoManual.RIEGO_MANUAL_ACTIVO
    assert len(eventos) == 1
    assert eventos[0].origen == "MANUAL"

    # Detener riego manual
    controlador.detener_riego_manual()
    assert controlador.actuador.estado_actual is False
    assert controlador.subestado_manual == SubestadoManual.ESPERANDO_COMANDO


def test_riego_manual_termina_solo_al_cumplir_su_duracion(controlador_setup):
    """El riego manual deja de figurar como activo cuando pasa su duración (el nodo corta la bomba solo)."""
    from datetime import datetime, timedelta, timezone

    controlador, _ = controlador_setup
    controlador.alternar_modo(modo_manual=True)
    assert controlador.ejecutar_ciclo_riego_manual(duracion_segundos=5) is True

    # Recién iniciado: sigue activo
    estado = controlador.obtener_estado_completo()
    assert estado["estado_riego"] is True and estado["bomba_activa"] is True

    # Simular que ya pasaron 6 s desde el inicio del pulso de 5 s
    controlador.actuador.inicio_ultimo_riego = datetime.now(timezone.utc) - timedelta(seconds=6)
    estado = controlador.obtener_estado_completo()
    assert estado["estado_riego"] is False
    assert estado["bomba_activa"] is False
    assert controlador.subestado_manual == SubestadoManual.ESPERANDO_COMANDO


def test_parada_de_emergencia(controlador_setup):
    """Verifica el bloqueo absoluto ante una Parada de Emergencia."""
    controlador, _ = controlador_setup
    controlador.alternar_modo(modo_manual=True)
    controlador.ejecutar_ciclo_riego_manual(duracion_segundos=5)

    # Activar parada de emergencia
    controlador.activar_parada_emergencia("Fuga detectada en tubería")
    assert controlador.estado == EstadoSistema.PARADA_EMERGENCIA
    assert controlador.actuador.estado_actual is False  # Bomba cortada inmediatamente

    # Debe rechazar operaciones durante la emergencia
    with pytest.raises(EmergencyStopActiveError):
        controlador.ejecutar_ciclo_riego_manual(duracion_segundos=5)

    with pytest.raises(EmergencyStopActiveError):
        controlador.alternar_modo(modo_manual=False)

    # Restaurar emergencia
    controlador.resetear_parada_emergencia()
    assert controlador.estado == EstadoSistema.MODO_MANUAL


def test_manejo_de_fallo_telemetria(controlador_setup):
    """Verifica la degradación paulatina ante pérdida consecutiva de telemetría."""
    controlador, _ = controlador_setup

    # Primeros 2 fallos -> Estado FALLO_TELEMETRIA
    controlador.registrar_fallo_telemetria()
    assert controlador.estado == EstadoSistema.FALLO_TELEMETRIA

    controlador.registrar_fallo_telemetria()
    assert controlador.estado == EstadoSistema.FALLO_TELEMETRIA

    # Tercer fallo consecutivo -> Conmuta a MODO_DEGRADADO
    controlador.registrar_fallo_telemetria()
    assert controlador.estado == EstadoSistema.MODO_DEGRADADO

    # Restablecimiento al recibir una nueva lectura
    controlador.recibir_telemetria({"humedad_suelo": 52.0})
    assert controlador.estado == EstadoSistema.MODO_AUTOMATICO


def test_controlador_gobernanza_hitl_callback():
    """Verifica que el ControladorRiego propague tickets HITL a través de on_solicitud_hitl sin encender la bomba."""
    zona = ZonaCultivo(
        nombre_zona="Zona Pimenton HITL",
        especie="Capsicum",
        humedad_critica_hc=15.0,
        duracion_min_tmin=5,
        duracion_max_tmax=15,
        caudal_bomba_q_ml_s=20.0,
    )
    bomba = Actuador(limite_seguridad_segundos=15)

    tickets_capturados = []

    def on_ticket(payload: dict):
        tickets_capturados.append(payload)

    class EstrategiaMockHITL:
        tipo = "PREDICTIVA_MOCK_HITL"
        def evaluar(self, ctx):
            from core.strategies.base import DecisionRiego
            return DecisionRiego(
                requiere_riego=False,
                duracion_segundos=12,
                volumen_ml=240.0,
                motivo="Alerta térmica extrema y sonda con sospecha de desacople",
                estrategia="PREDICTIVA_RAG_HITL",
                codigo_decision="NO_REGAR",
                modo_ejecucion="REQUIERE_APROBACION_HUMANA",
                ticket_hitl_id="HITL-TEST-99",
                pulsos_fraccionados_s=(12.0,),
                fragmentos_citados=("frag-1", "frag-2"),
            )

    controlador = ControladorRiego(
        zona_cultivo=zona,
        actuador=bomba,
        estrategia_inicial=EstrategiaMockHITL(),
        on_solicitud_hitl=on_ticket,
    )
    controlador.iniciar_sistema()

    decision = controlador.recibir_telemetria({
        "humedad_suelo": 15.5,
        "calidad": "ADVERTENCIA",
        "temperatura": 34.0,
    })

    assert decision.requiere_riego is False
    assert decision.modo_ejecucion == "REQUIERE_APROBACION_HUMANA"
    assert bomba.estado_actual is False  # La bomba NO se activa autónomamente
    assert len(tickets_capturados) == 1
    assert tickets_capturados[0]["ticket_id"] == "HITL-TEST-99"
    assert tickets_capturados[0]["duracion_segundos"] == 12


def test_verificacion_post_riego_f30_alerta_sensor():
    """Verifica que la evaluación post-riego (E13/F30) no falle por firma y active F2_ALERTA_SENSOR si no sube humedad."""
    from core.state_machine import SubestadoFallo

    zona = ZonaCultivo(
        nombre_zona="Zona Post Riego",
        especie="Capsicum",
        humedad_critica_hc=15.0,
        duracion_min_tmin=5,
        duracion_max_tmax=15,
        caudal_bomba_q_ml_s=20.0,
    )
    bomba = Actuador(limite_seguridad_segundos=15)
    controlador = ControladorRiego(
        zona_cultivo=zona,
        actuador=bomba,
        estrategia_inicial=EstrategiaUmbralFija(umbral_minimo=15.0, duracion_segundos=10),
        habilitar_filtro=False,
    )
    controlador.iniciar_sistema()

    # 1. Primer paquete bajo umbral ejecuta riego y guarda humedad_pre_riego
    dec1 = controlador.recibir_telemetria({"humedad_suelo": 14.0, "temperatura": 26.0, "humedad_ambiente": 60.0})
    assert dec1 is not None and dec1.requiere_riego is True
    assert controlador.humedad_pre_riego == 14.0
    assert controlador.ultimo_volumen_riego_ml > 0

    # 2. Siguiente paquete sin subida física de humedad activa F2_ALERTA_SENSOR sin TypeError
    controlador.recibir_telemetria({"humedad_suelo": 13.9, "temperatura": 26.0, "humedad_ambiente": 60.0})
    assert controlador.ultima_verificacion_post_riego is not None
    assert controlador.ultima_verificacion_post_riego["estado_respuesta"] == "CANALIZACION_O_SONDA_AISLADA"
    assert controlador.subestado_fallo == SubestadoFallo.F2_ALERTA_SENSOR


def test_transicion_fallback_motor_predictivo_desde_inicializando():
    """Verifica que un fallback predictivo desde INICIALIZANDO no dispare InvalidStateTransitionError."""
    zona = ZonaCultivo(nombre_zona="Zona Fallback", especie="Capsicum", humedad_critica_hc=15.0)
    bomba = Actuador(limite_seguridad_segundos=15)

    class EstrategiaMockFallback:
        tipo = "PREDICTIVA_RAG"
        def evaluar(self, ctx):
            from core.strategies.base import DecisionRiego
            return DecisionRiego(
                requiere_riego=False,
                motivo="Fallback convencional Nivel 2",
                estrategia="FALLBACK_UMBRAL_CONVENCIONAL",
            )

    controlador = ControladorRiego(
        zona_cultivo=zona,
        actuador=bomba,
        estrategia_inicial=EstrategiaMockFallback(),
        habilitar_filtro=False,
    )
    dec = controlador.recibir_telemetria({"humedad_suelo": 18.0})
    assert dec is not None
    assert controlador.estado == EstadoSistema.MODO_AUTOMATICO


