"""Exportación de todas las entidades del dominio POO."""
from .actuador import Actuador
from .evento_riego import EventoRiego
from .lectura import LecturaSensor
from .sensor import Sensor, SensorHumedadSuelo, SensorLuz, SensorTemperatura
from .zona_cultivo import AJI, ALBAHACA, PIMENTON, ZonaCultivo, normalizar_especie

__all__ = [
    "LecturaSensor",
    "Sensor",
    "SensorHumedadSuelo",
    "SensorTemperatura",
    "SensorLuz",
    "Actuador",
    "ZonaCultivo",
    "AJI",
    "PIMENTON",
    "ALBAHACA",
    "normalizar_especie",
    "EventoRiego",
]
