"""Configuración global de la aplicación utilizando Pydantic BaseSettings.
Permite cargar parámetros desde variables de entorno y archivos .env.
"""
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Configuración principal del sistema de riego."""

    # Entorno
    APP_NAME: str = "IrrigationSystem-IoT"
    ENV: str = Field(default="development", description="development | testing | production")
    DEBUG: bool = True

    # Persistencia (SQLite)
    DATABASE_PATH: str = Field(default="data/irrigation.db", description="Ruta de la base de datos SQLite")
    DB_TIMEOUT: float = 10.0

    # Comunicación M2M - MQTT
    MQTT_BROKER_HOST: str = Field(default="localhost", description="IP o hostname del broker MQTT")
    MQTT_BROKER_PORT: int = 1883
    MQTT_KEEPALIVE: int = 60
    MQTT_TOPIC_TELEMETRY: str = "v1/irrigation/+/telemetry"
    MQTT_TOPIC_COMMAND: str = "v1/irrigation/{nodo_id}/command"
    MQTT_TOPIC_STATUS: str = "v1/irrigation/{nodo_id}/status"
    MQTT_TELEMETRY_TIMEOUT_SECONDS: float = Field(
        default=30.0,
        description="Tiempo máximo sin telemetría antes de disparar FalloTelemetria"
    )

    # Comunicación M2M - Serial (Fallback de contingencia)
    SERIAL_PORT: str = "COM3"
    SERIAL_BAUDRATE: int = 115200
    SERIAL_TIMEOUT: float = 1.0

    # API REST
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000

    # Parámetros Agronómicos y Umbrales de Seguridad
    UMBRAL_HUMEDAD_MINIMO: float = Field(
        default=40.0,
        description="Umbral inferior de humedad del suelo (%) para activación reactiva"
    )
    UMBRAL_HUMEDAD_OPTIMO: float = Field(
        default=65.0,
        description="Nivel óptimo deseado de humedad en el suelo (%)"
    )
    MAX_TIEMPO_RIEGO_SEGUNDOS: int = Field(
        default=60,
        description="Límite máximo de seguridad para encendido de bomba por ciclo"
    )
    CAUDAL_BOMBA_ML_POR_SEGUNDO: float = Field(
        default=25.0,
        description="Caudal nominal de la mini bomba en mililitros por segundo"
    )

    # Agente RAG e Inteligencia
    RAG_TIMEOUT_SECONDS: float = Field(
        default=4.0,
        description="Tiempo máximo de espera para respuesta del agente predictivo antes del fallback seguro"
    )
    LLM_API_KEY: Optional[str] = None
    LLM_MODEL: str = "gemini-1.5-flash"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


# Instancia singleton de configuración
settings = AppSettings()
