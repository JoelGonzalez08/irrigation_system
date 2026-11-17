"""Configuración global de la aplicación utilizando Pydantic BaseSettings.
Permite cargar parámetros desde variables de entorno y archivos .env.
Actualizado conforme al Informe de Actualización del Proyecto (Octubre 2026).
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

    # Persistencia Dual (SQLite con modo WAL - Tabla 7)
    DB_OPERATIVA_PATH: str = Field(
        default="data/operativa.db",
        description="Base de datos operativa (zonas, lecturas, eventos, auditoría de decisiones)"
    )
    DB_CONOCIMIENTO_PATH: str = Field(
        default="data/conocimiento.db",
        description="Base de conocimiento agronómico (documentos, fragmentos y embeddings)"
    )
    SQLITE_ENABLE_WAL: bool = True
    DB_TIMEOUT: float = 10.0

    # Comunicación M2M - MQTT
    MQTT_BROKER_HOST: str = Field(default="localhost", description="IP o hostname del broker MQTT")
    MQTT_BROKER_PORT: int = 1883
    MQTT_KEEPALIVE: int = 60
    MQTT_TOPIC_TELEMETRY: str = "sensores/#"
    MQTT_TOPIC_COMMAND: str = "v1/irrigation/{nodo_id}/command"
    MQTT_TELEMETRY_TIMEOUT_SECONDS: float = Field(
        default=30.0,
        description="Tiempo máximo sin telemetría antes de disparar FalloTelemetria"
    )

    # Comunicación M2M - Serial (Fallback de contingencia)
    SERIAL_PORT: str = "COM3"
    SERIAL_BAUDRATE: int = 115200
    SERIAL_TIMEOUT: float = 1.0

    # API REST (Solo consulta - Sección 7.2) y Seguridad Operativa
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    CORS_ORIGINS: str = Field(
        default="http://localhost:8000,http://127.0.0.1:8000",
        description="Orígenes permitidos para CORS en la API REST separados por coma"
    )
    HMI_OPERATOR_USER: str = Field(default="admin", description="Usuario operador de la estación HMI")
    HMI_OPERATOR_PASSWORD: str = Field(default="riego2026", description="Clave de autorización de la estación HMI")

    # Coordenadas geográficas para Open-Meteo (Cartagena de Indias, UTB)
    GEO_LATITUDE: float = 10.3997
    GEO_LONGITUDE: float = -75.5144

    # Parámetros agronómicos predeterminados (Tabla 6)
    DEFAULT_HC: float = Field(default=40.0, description="Humedad crítica predeterminada (%)")
    DEFAULT_H_MIN: float = Field(default=60.0, description="Límite inferior banda óptima (%)")
    DEFAULT_H_MAX: float = Field(default=75.0, description="Límite superior banda óptima (%)")
    DEFAULT_T_MIN: int = Field(default=5, description="Duración mínima de riego (s)")
    DEFAULT_T_MAX: int = Field(default=30, description="Duración máxima de riego (s)")
    DEFAULT_DELTA_MIN: float = Field(default=15.0, description="Intervalo mínimo entre riegos (min)")
    DEFAULT_CAUDAL_Q: float = Field(default=25.0, description="Caudal de la bomba (ml/s)")

    # Calibración del sensor capacitivo analógico (Ecuación 1)
    CALIB_R_SECO_RS: float = Field(default=3200.0, description="Lectura ADC cruda en aire seco (Rs)")
    CALIB_R_AGUA_RH: float = Field(default=1350.0, description="Lectura ADC cruda en agua/saturación (Rh)")

    # Mitigaciones físicas de hardware real (core/services/hardware.py)
    HARDWARE_OFFSET_T: float = Field(default=2.0, description="Offset de autocalentamiento AHT21 frente a ENS160 (°C)")
    HARDWARE_T0_CEBADO_S: float = Field(default=1.5, description="Tiempo muerto de cebado/arranque bomba R385 (s)")
    HARDWARE_ADC_GUARD_SECONDS: float = Field(default=10.0, description="Guarda post-bombeo sin lecturas ADC (s)")

    # Agente Predictivo RAG, Gobernanza (FinOps / HITL) y Almacenamiento Desacoplado
    RAG_TIMEOUT_SECONDS: float = Field(
        default=4.0,
        description="Tiempo máximo de espera del agente predictivo antes del fallback seguro"
    )
    RAG_SIMILARITY_THRESHOLD: float = Field(
        default=0.35,
        description="Umbral mínimo de similitud coseno para aceptar fragmentos"
    )
    RAG_TOP_K: int = 4
    LLM_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    LLM_MODEL: str = "gemini-2.0-flash"
    NIVEL3_COOLDOWN_MINUTES: float = Field(
        default=30.0,
        description="Tiempo mínimo de enfriamiento (FinOps) entre invocaciones autónomas del Nivel 3"
    )
    HITL_EXPIRATION_MINUTES: float = Field(
        default=10.0,
        description="Tiempo de expiración de tickets Human-In-The-Loop en la interfaz HMI"
    )

    # Adaptadores de Almacenamiento Vectorial y de Objetos (Local SQLite/FS vs Cloud Supabase/MinIO)
    STORAGE_MODE: str = Field(default="local", description="local | cloud")
    PDF_MANUALS_DIR: str = Field(
        default="data/manuales_pdf",
        description="Directorio local para ingesta automática de manuales PDF (FAO-56, USDA, fichas)"
    )
    SUPABASE_URL: Optional[str] = None
    SUPABASE_KEY: Optional[str] = None
    SUPABASE_VECTOR_TABLE: str = "rag_embeddings"
    MINIO_ENDPOINT: Optional[str] = None
    MINIO_ACCESS_KEY: Optional[str] = None
    MINIO_SECRET_KEY: Optional[str] = None
    MINIO_BUCKET_NAME: str = "irrigation-knowledge"
    MINIO_SECURE: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


# Instancia singleton de configuración
settings = AppSettings()
