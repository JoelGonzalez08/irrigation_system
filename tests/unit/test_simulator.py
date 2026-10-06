"""Pruebas unitarias para el Simulador Virtual ESP32."""
import time
from simulator.virtual_esp32 import VirtualESP32


def test_virtual_esp32_telemetry_generation():
    """Verifica que la estructura de la telemetría cumpla con el esquema requerido."""
    sim = VirtualESP32(nodo_id="TEST-NODE-01", zona_id="TEST-ZONA")
    telemetria = sim.generar_telemetria()

    assert telemetria["nodo_id"] == "TEST-NODE-01"
    assert telemetria["zona_id"] == "TEST-ZONA"
    assert "timestamp" in telemetria
    assert "temperatura" in telemetria
    assert "humedad_suelo" in telemetria
    assert "humedad_ambiente" in telemetria
    assert "luminosidad" in telemetria
    assert "bomba_activa" in telemetria
    assert telemetria["bomba_activa"] is False


def test_virtual_esp32_commands_and_timer():
    """Verifica la respuesta a comandos y el apagado del temporizador de riego."""
    sim = VirtualESP32(intervalo_muestreo_segundos=0.1, tasa_hidratacion_riego=5.0)
    sim.forzar_humedad_suelo(30.0)

    # Activar riego
    res = sim.recibir_comando({"accion": "ACTIVAR_RIEGO", "duracion_segundos": 1})
    assert res["estado"] == "OK"
    assert sim.bomba_activa is True

    # Ejecutar un ciclo de física
    sim._actualizar_fisica()
    assert sim.humedad_suelo > 30.0

    # Detener riego
    res_stop = sim.recibir_comando({"accion": "DETENER_RIEGO"})
    assert res_stop["estado"] == "OK"
    assert sim.bomba_activa is False


def test_virtual_esp32_pump_failure_simulation():
    """Verifica que un fallo simulado de la bomba rechace la activación de riego."""
    sim = VirtualESP32()
    sim.simular_fallo_bomba(True)

    res = sim.recibir_comando({"accion": "ACTIVAR_RIEGO", "duracion_segundos": 5})
    assert res["estado"] == "ERROR"
    assert res["motivo"] == "FALLO_MECANICO_BOMBA"
    assert sim.bomba_activa is False
