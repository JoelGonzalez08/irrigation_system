"""Cliente de Pronóstico Meteorológico en Vivo con Open-Meteo.
Conforme a la Sección 12 y Tabla 9: consulta en tiempo real de lluvia y evapotranspiración de referencia (et0_fao_evapotranspiration).
"""
import logging
from typing import Any, Dict, Optional

import requests

from config import settings

logger = logging.getLogger("OpenMeteoClient")


class OpenMeteoClient:
    """Cliente para consulta en vivo de variables meteorológicas externas sin requerir API key."""

    def __init__(
        self,
        latitude: float = settings.GEO_LATITUDE,
        longitude: float = settings.GEO_LONGITUDE,
        timeout_seconds: float = 4.0
    ):
        self.latitude = latitude
        self.longitude = longitude
        self.timeout = timeout_seconds
        self.api_url = "https://api.open-meteo.com/v1/forecast"

    def consultar_pronostico_en_vivo(
        self,
        lat: Optional[float] = None,
        lon: Optional[float] = None
    ) -> Dict[str, Any]:
        """Consulta en tiempo real la probabilidad de precipitación y la evapotranspiración FAO ET0.
        
        Si no hay conectividad a internet o excede el timeout, recurre a un perfil climatológico seguro.
        """
        latitud = lat or self.latitude
        longitud = lon or self.longitude

        params = {
            "latitude": latitud,
            "longitude": longitud,
            "current": "temperature_2m,relative_humidity_2m",
            "hourly": "precipitation_probability,precipitation,et0_fao_evapotranspiration",
            "timezone": "auto",
            "forecast_days": 1
        }

        try:
            resp = requests.get(self.api_url, params=params, timeout=self.timeout)
            if resp.status_code == 200:
                data = resp.json()
                current = data.get("current", {})
                hourly = data.get("hourly", {})

                # Calcular suma o promedio de ET0 en las próximas 6 horas
                et0_series = hourly.get("et0_fao_evapotranspiration", [])
                et0_proximas_6h = float(sum(et0_series[:6])) if et0_series else 1.2
                et0_dia_total = float(sum(et0_series)) if et0_series else 4.5

                prob_lluvia_series = hourly.get("precipitation_probability", [])
                prob_lluvia_max = float(max(prob_lluvia_series[:6])) if prob_lluvia_series else 0.0

                precip_series = hourly.get("precipitation", [])
                precip_total = float(sum(precip_series[:6])) if precip_series else 0.0

                resultado = {
                    "origen": "OPEN_METEO_API",
                    "temperatura_ext_c": current.get("temperature_2m", 28.0),
                    "humedad_ext_pct": current.get("relative_humidity_2m", 70.0),
                    "et0_dia_mm": round(et0_dia_total, 2),
                    "et0_proximas_6h_mm": round(et0_proximas_6h, 2),
                    "probabilidad_lluvia_max_pct": prob_lluvia_max,
                    "precipitacion_acumulada_mm": round(precip_total, 2)
                }
                logger.info(f"Pronóstico Open-Meteo obtenido exitosamente para ({latitud}, {longitud}): ET0={resultado['et0_dia_mm']}mm")
                return resultado

        except Exception as e:
            logger.warning(f"No se pudo consultar Open-Meteo ({e}). Empleando perfil climatológico de contingencia.")

        # Fallback climatológico seguro (Cartagena de Indias: clima cálido tropical)
        return {
            "origen": "FALLBACK_CLIMATOLOGICO_LOCAL",
            "temperatura_ext_c": 29.5,
            "humedad_ext_pct": 72.0,
            "et0_dia_mm": 4.5,
            "et0_proximas_6h_mm": 1.35,
            "probabilidad_lluvia_max_pct": 10.0,
            "precipitacion_acumulada_mm": 0.0
        }
