"""Pruebas unitarias de las entidades de dominio (POO)."""
from core.models import (
    Actuador,
    EventoRiego,
    LecturaSensor,
    SensorHumedadSuelo,
    SensorLuz,
    SensorTemperatura,
    ZonaCultivo,
)


def test_sensor_calibracion_and_reading():
    """Verifica que los sensores procesen correctamente calibraciones y lecturas."""
    # Sensor de humedad con límite [0, 100]
    sensor_hum = SensorHumedadSuelo(calibracion_offset=-5.0)
    lectura_hum = sensor_hum.registrar_lectura(50.0)
    assert lectura_hum.valor == 45.0
    assert lectura_hum.unidad_medida == "%"
    assert sensor_hum.obtener_ultima_lectura() == 45.0

    # Sensor de temperatura con offset
    sensor_temp = SensorTemperatura(calibracion_offset=1.5)
    lectura_temp = sensor_temp.registrar_lectura(25.0)
    assert lectura_temp.valor == 26.5
    assert lectura_temp.unidad_medida == "°C"

    # Sensor de luz (positivo)
    sensor_luz = SensorLuz()
    lectura_luz = sensor_luz.registrar_lectura(650.0)
    assert lectura_luz.valor == 650.0
    assert lectura_luz.unidad_medida == "lux"


def test_actuador_safety_limit():
    """Verifica que el actuador respete el límite de seguridad de encendido."""
    comandos_enviados = []

    def mock_comando(cmd: str, duracion: int):
        comandos_enviados.append((cmd, duracion))
        return True

    actuador = Actuador(limite_seguridad_segundos=30, comando_callback=mock_comando)

    # Intento de activación con duración excesiva (100 segundos)
    exito = actuador.activar(duracion_segundos=100)
    assert exito is True
    assert actuador.estado_actual is True
    assert actuador.duracion_programada == 30  # Acotado al límite
    assert comandos_enviados[-1] == ("ACTIVAR_RIEGO", 30)

    # Desactivación inmediata
    actuador.desactivar()
    assert actuador.estado_actual is False
    assert comandos_enviados[-1] == ("DETENER_RIEGO", 0)


def test_zona_cultivo_and_evento_riego():
    """Verifica la lógica de la zona de cultivo y serialización de eventos."""
    zona = ZonaCultivo(
        nombre_zona="Invernadero 1",
        especie="Tomate Cherry",
        humedad_optima=70.0,
        umbral_critico_minimo=45.0
    )

    assert zona.esta_en_estres_hidrico(40.0) is True
    assert zona.esta_en_estres_hidrico(55.0) is False
    assert zona.calcular_deficit_humedad(50.0) == 20.0

    evento = EventoRiego(
        zona_id=zona.zona_id,
        duracion_segundos=15,
        volumen_ml=375.0,
        origen="AUTO_PREDICTIVO"
    )
    d = evento.to_dict()
    assert d["zona_id"] == zona.zona_id
    assert d["duracion_segundos"] == 15
    assert d["volumen_ml"] == 375.0
    assert d["exitoso"] is True
