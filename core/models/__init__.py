"""Exportación de todas las entidades del dominio POO."""
from .lectura import LecturaSensor
from .sensor import Sensor, SensorHumedadSuelo, SensorTemperatura, SensorLuz
from .actuador import Actuador
from .zona_cultivo import ZonaCultivo
from .evento_riego import EventoRiego

__all__ = [
    "LecturaSensor",
    "Sensor",
    "SensorHumedadSuelo",
    "SensorTemperatura",
    "SensorLuz",
    "Actuador",
    "ZonaCultivo",
    "EventoRiego",
]
