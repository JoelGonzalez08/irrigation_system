"""Configuración global de fixtures para pytest."""
import pytest


@pytest.fixture
def sample_telemetry_dict():
    """Retorna un diccionario de telemetría de prueba."""
    return {
        "nodo_id": "ESP32-DEV-TEST",
        "timestamp": "2026-10-05T22:30:00Z",
        "temperatura": 27.5,
        "humedad_ambiente": 62.0,
        "humedad_suelo": 38.5,
        "luminosidad": 750.0
    }
