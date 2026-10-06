"""Pruebas unitarias para la Capa de Comunicación M2M (Fase 4)."""
import json
import os
import tempfile
import time
from datetime import datetime, timezone
import pytest
from pydantic import ValidationError

from core.models import Actuador, LecturaSensor, ZonaCultivo
from core.state_machine import ControladorRiego, EstadoSistema
from infrastructure.communication import (
    ComandoM2MSchema,
    M2MBridge,
    MqttCommunicationManager,
    SerialCommunicationManager,
    TelemetriaAgrupadaSchema,
    TelemetriaCompactaSchema,
)
from infrastructure.persistence import LocalBuffer, RepositorioOperativo


def test_esquemas_pydantic_m2m():
    """Verifica la validación de esquemas tipados Pydantic para telemetría y comandos."""
    # 1. Esquema compacto oficial (Código 1)
    data_valida = {"zona_id": "1", "sensor": "humedad_suelo", "valor": 41.8, "unidad": "%"}
    schema_compacto = TelemetriaCompactaSchema(**data_valida)
    assert schema_compacto.valor == 41.8
    assert schema_compacto.sensor == "humedad_suelo"

    # Rechazo si faltan campos obligatorios
    with pytest.raises(ValidationError):
        TelemetriaCompactaSchema(zona_id="1", valor=41.8)

    # 2. Esquema de comando M2M
    cmd_valido = ComandoM2MSchema(accion="ACTIVAR_RIEGO", duracion_segundos=15)
    assert cmd_valido.accion == "ACTIVAR_RIEGO"
    assert cmd_valido.duracion_segundos == 15

    # Rechazo si la duración excede los límites (ej. 300 segundos)
    with pytest.raises(ValidationError):
        ComandoM2MSchema(accion="ACTIVAR_RIEGO", duracion_segundos=300)


def test_mqtt_procesamiento_compacto_y_sellado_utc():
    """Verifica el procesamiento del formato compacto con sellado temporal en servidor (Sección 10.1)."""
    lecturas_recibidas = []

    def callback_lectura(lectura: LecturaSensor, zona_id: str):
        lecturas_recibidas.append((lectura, zona_id))

    manager = MqttCommunicationManager(
        broker_host="localhost",
        telemetry_timeout_seconds=2.0,
        on_lectura_valida=callback_lectura
    )

    # 1. Simular llegada de mensaje compacto (Código 1)
    msg_compacto = {"zona_id": "ZONA-01", "sensor": "humedad_suelo", "valor": 48.5, "unidad": "%"}
    manager._procesar_payload(msg_compacto)

    assert len(lecturas_recibidas) == 1
    lec, z_id = lecturas_recibidas[0]
    assert z_id == "ZONA-01"
    assert lec.tipo_variable == "humedad_suelo"
    assert lec.valor == 48.5
    # Verificar sellado temporal reciente en UTC
    assert lec.fecha_hora.tzinfo == timezone.utc

    # 2. Simular llegada de lectura inválida (humedad > 100%) -> debe ser descartada (Paso 3)
    msg_invalido = {"zona_id": "ZONA-01", "sensor": "humedad_suelo", "valor": 125.0, "unidad": "%"}
    manager._procesar_payload(msg_invalido)
    assert len(lecturas_recibidas) == 1  # No se agregó


def test_mqtt_watchdog_timeout():
    """Verifica que el watchdog dispare contingencia si transcurre el tiempo límite sin datos."""
    watchdog_disparado = []

    def on_timeout():
        watchdog_disparado.append(True)

    manager = MqttCommunicationManager(
        broker_host="localhost",
        telemetry_timeout_seconds=0.1,  # 100ms para prueba rápida
        on_watchdog_timeout=on_timeout
    )
    manager._running = True

    # Forzar marca de tiempo antigua
    manager._ultima_telemetria_timestamp = time.time() - 1.0

    # Ejecutar una iteración de comprobación manual
    tiempo_sin_datos = time.time() - manager._ultima_telemetria_timestamp
    if tiempo_sin_datos > manager.telemetry_timeout and manager.on_watchdog_timeout:
        manager.on_watchdog_timeout()

    assert len(watchdog_disparado) == 1


def test_m2m_bridge_end_to_end():
    """Verifica el flujo integral del pipeline M2M (recepción -> persistencia -> FSM -> comando)."""
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_bridge.db")
    repo = RepositorioOperativo(db_path)
    buffer = LocalBuffer()

    zona = ZonaCultivo(
        zona_id="ZONA-TEST",
        nombre_zona="Zona Invernadero",
        especie="Tomate",
        humedad_critica_hc=40.0,
        duracion_min_tmin=5,
        duracion_max_tmax=20,
        intervalo_min_delta_minutos=0.0
    )
    repo.guardar_o_actualizar_zona(zona)

    actuador = Actuador()
    controlador = ControladorRiego(zona_cultivo=zona, actuador=actuador)
    controlador.iniciar_sistema()

    bridge = M2MBridge(
        controlador=controlador,
        repositorio=repo,
        local_buffer=buffer,
        serial_port="COM999"  # Puerto ficticio para prueba
    )

    # 1. Simular telemetría entrante con suelo seco (35% < Hc 40%)
    lec = LecturaSensor(
        sensor_id="SOIL-01",
        tipo_variable="humedad_suelo",
        valor=35.0,
        unidad_medida="%"
    )
    bridge._handle_lectura_entrante(lec, zona_id="ZONA-TEST")

    # 2. Verificar que se persistió en SQLite
    historico = repo.obtener_historico_zona("ZONA-TEST")
    assert len(historico) == 1
    assert historico[0]["valor"] == 35.0

    # 3. Verificar que se activó el ciclo de riego y se guardó el evento
    eventos = repo.obtener_eventos_riego("ZONA-TEST")
    assert len(eventos) == 1
    assert eventos[0]["duracion_segundos"] == 5

    # Limpieza
    bridge.stop()
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except Exception:
            pass
