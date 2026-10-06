"""Gestión de conexiones SQLite con modo WAL y DDL de las bases duales (operativa.db y conocimiento.db).
Conforme a las Secciones 10.2 y Tabla 7 del informe de ingeniería.
"""
import os
import sqlite3
import logging
from typing import Optional

logger = logging.getLogger("DatabaseManager")

# DDL para la Base Operativa (operativa.db)
DDL_OPERATIVA = """
-- Tabla de Zonas de Cultivo y Parámetros Configurables (Tabla 6)
CREATE TABLE IF NOT EXISTS zonas_cultivo (
    zona_id TEXT PRIMARY KEY,
    nombre_zona TEXT NOT NULL,
    especie TEXT NOT NULL,
    hc REAL NOT NULL,
    h_min REAL NOT NULL,
    h_max REAL NOT NULL,
    t_min INTEGER NOT NULL,
    t_max INTEGER NOT NULL,
    delta_min_minutos REAL NOT NULL,
    q_ml_s REAL NOT NULL,
    kc REAL NOT NULL DEFAULT 1.0,
    etapa_fenologica TEXT DEFAULT 'Vegetativa',
    area_m2 REAL DEFAULT 1.0,
    ultimo_riego_timestamp TEXT
);

-- Tabla de Lecturas de Sensores (Telemetría en tiempo real)
CREATE TABLE IF NOT EXISTS lecturas_sensor (
    id TEXT PRIMARY KEY,
    sensor_id TEXT NOT NULL,
    zona_id TEXT,
    tipo_variable TEXT NOT NULL,
    valor REAL NOT NULL,
    unidad_medida TEXT NOT NULL,
    fecha_hora TEXT NOT NULL
);

-- Índices sobre sensor y marca de tiempo para acelerar consultas de series temporales (Sección 10.2)
CREATE INDEX IF NOT EXISTS idx_lecturas_sensor_fecha ON lecturas_sensor(sensor_id, fecha_hora);
CREATE INDEX IF NOT EXISTS idx_lecturas_zona_fecha ON lecturas_sensor(zona_id, tipo_variable, fecha_hora);

-- Tabla de Eventos de Riego Ejecutados
CREATE TABLE IF NOT EXISTS eventos_riego (
    id TEXT PRIMARY KEY,
    zona_id TEXT NOT NULL,
    duracion_segundos INTEGER NOT NULL,
    volumen_ml REAL NOT NULL,
    origen TEXT NOT NULL,
    fecha_hora TEXT NOT NULL,
    exitoso INTEGER NOT NULL DEFAULT 1,
    motivo TEXT
);
CREATE INDEX IF NOT EXISTS idx_eventos_zona_fecha ON eventos_riego(zona_id, fecha_hora);

-- Tabla de Auditoría de Decisiones del Agente de Decisión (Sección 10.2)
CREATE TABLE IF NOT EXISTS decisiones_auditoria (
    id TEXT PRIMARY KEY,
    zona_id TEXT NOT NULL,
    fecha_hora TEXT NOT NULL,
    requiere_riego INTEGER NOT NULL,
    duracion_segundos INTEGER NOT NULL,
    volumen_ml REAL NOT NULL,
    estrategia TEXT NOT NULL,
    motivo TEXT,
    fragmentos_citados TEXT,
    confianza REAL
);
"""

# DDL para la Base de Conocimiento Agronómico (conocimiento.db)
DDL_CONOCIMIENTO = """
-- Documentos fuente agronómicos (FAO-56, guías)
CREATE TABLE IF NOT EXISTS documento_fuente (
    id TEXT PRIMARY KEY,
    titulo TEXT NOT NULL,
    url_o_fuente TEXT NOT NULL UNIQUE,
    hash_contenido TEXT NOT NULL,
    fecha_ingesta TEXT NOT NULL
);

-- Fragmentos de texto con solape (Chunking hasta 1200 chars)
CREATE TABLE IF NOT EXISTS fragmento (
    id TEXT PRIMARY KEY,
    documento_id TEXT NOT NULL,
    contenido TEXT NOT NULL,
    orden INTEGER NOT NULL,
    meta_json TEXT,
    FOREIGN KEY(documento_id) REFERENCES documento_fuente(id) ON DELETE CASCADE
);

-- Representaciones vectoriales de cada fragmento
CREATE TABLE IF NOT EXISTS embedding (
    id TEXT PRIMARY KEY,
    fragmento_id TEXT NOT NULL,
    modelo TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
    FOREIGN KEY(fragmento_id) REFERENCES fragmento(id) ON DELETE CASCADE
);
"""


class DatabaseManager:
    """Administrador de conexiones SQLite optimizadas con soporte WAL."""

    @staticmethod
    def get_connection(db_path: str, enable_wal: bool = True, timeout: float = 10.0) -> sqlite3.Connection:
        """Abre y configura una conexión SQLite con modo WAL y llaves foráneas."""
        # Asegurar directorio padre
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)

        conn = sqlite3.connect(db_path, timeout=timeout, check_same_thread=False)
        conn.row_factory = sqlite3.Row

        # Configuración de rendimiento y concurrencia (Sección 10.2)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        if enable_wal:
            cursor.execute("PRAGMA journal_mode = WAL;")
            cursor.execute("PRAGMA synchronous = NORMAL;")
        cursor.close()

        return conn

    @staticmethod
    def init_operativa_db(db_path: str, enable_wal: bool = True):
        """Inicializa las tablas e índices de la base de datos operativa."""
        conn = DatabaseManager.get_connection(db_path, enable_wal=enable_wal)
        try:
            with conn:
                conn.executescript(DDL_OPERATIVA)
            logger.info(f"Base de datos operativa inicializada correctamente en: {db_path}")
        finally:
            conn.close()

    @staticmethod
    def init_conocimiento_db(db_path: str, enable_wal: bool = True):
        """Inicializa las tablas de la base de datos de conocimiento agronómico."""
        conn = DatabaseManager.get_connection(db_path, enable_wal=enable_wal)
        try:
            with conn:
                conn.executescript(DDL_CONOCIMIENTO)
            logger.info(f"Base de conocimiento agronómico inicializada correctamente en: {db_path}")
        finally:
            conn.close()
