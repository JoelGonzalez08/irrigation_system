"""Definición de estados y excepciones para la Máquina de Estados Finita (FSM).
Basado directamente en el Diagrama de Estados UML del proyecto.
"""
from enum import Enum, auto
from typing import Dict, Set


class EstadoSistema(Enum):
    """Estados principales del sistema según el Diagrama de Estados UML."""
    INICIALIZANDO = auto()
    FALLO_INICIALIZACION = auto()
    MODO_AUTOMATICO = auto()
    MODO_MANUAL = auto()
    MODO_DEGRADADO = auto()
    FALLO_TELEMETRIA = auto()
    FALLO_ACTUADOR = auto()
    PARADA_EMERGENCIA = auto()
    FALLO_PERSISTENCIA = auto()
    FALLO_MOTOR_PREDICTIVO = auto()
    APAGADO = auto()


class SubestadoAutomatico(Enum):
    """Subestados de la macrofase MODO_AUTOMATICO."""
    MONITOREANDO = auto()
    EVALUANDO_ESTRATEGIA = auto()
    RIEGO_PREDICTIVO = auto()
    RIEGO_CONVENCIONAL = auto()
    EJECUTANDO_RIEGO = auto()
    REGISTRANDO_EVENTO = auto()
    F1_REINTENTO_CONEXION = auto()
    F2_ALERTA_SENSOR = auto()
    F4_ROLLBACK_ESTADO = auto()


class SubestadoManual(Enum):
    """Subestados de la macrofase MODO_MANUAL."""
    ESPERANDO_COMANDO = auto()
    RIEGO_MANUAL_ACTIVO = auto()


class SubestadoFallo(Enum):
    """Subestados internos de contingencia y recuperación del Diagrama de Estados UML."""
    F1_REINTENTO_CONEXION = auto()
    F2_ALERTA_SENSOR = auto()
    F4_ROLLBACK_ESTADO = auto()


# Matriz formal de transiciones permitidas del Diagrama de Estados UML
_TODOS_LOS_ESTADOS: Set[EstadoSistema] = set(EstadoSistema)

TRANSICIONES_VALIDAS: Dict[EstadoSistema, Set[EstadoSistema]] = {
    EstadoSistema.INICIALIZANDO: {
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.MODO_DEGRADADO,
        EstadoSistema.FALLO_INICIALIZACION,
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.FALLO_ACTUADOR,
        EstadoSistema.FALLO_PERSISTENCIA,
        EstadoSistema.FALLO_MOTOR_PREDICTIVO,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.FALLO_INICIALIZACION: {
        EstadoSistema.INICIALIZANDO,
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.MODO_AUTOMATICO: {
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.MODO_DEGRADADO,
        EstadoSistema.FALLO_ACTUADOR,
        EstadoSistema.FALLO_PERSISTENCIA,
        EstadoSistema.FALLO_MOTOR_PREDICTIVO,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.MODO_MANUAL: {
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.MODO_DEGRADADO,
        EstadoSistema.FALLO_ACTUADOR,
        EstadoSistema.FALLO_PERSISTENCIA,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.FALLO_TELEMETRIA: {
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.MODO_DEGRADADO,
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.MODO_DEGRADADO: {
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.FALLO_ACTUADOR,
        EstadoSistema.FALLO_PERSISTENCIA,
        EstadoSistema.FALLO_MOTOR_PREDICTIVO,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.FALLO_ACTUADOR: {
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.INICIALIZANDO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.FALLO_PERSISTENCIA: {
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.MODO_DEGRADADO,
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.FALLO_ACTUADOR,
        EstadoSistema.FALLO_MOTOR_PREDICTIVO,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.FALLO_MOTOR_PREDICTIVO: {
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.MODO_DEGRADADO,
        EstadoSistema.FALLO_TELEMETRIA,
        EstadoSistema.FALLO_ACTUADOR,
        EstadoSistema.FALLO_PERSISTENCIA,
        EstadoSistema.PARADA_EMERGENCIA,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.PARADA_EMERGENCIA: {
        EstadoSistema.INICIALIZANDO,
        EstadoSistema.MODO_AUTOMATICO,
        EstadoSistema.MODO_MANUAL,
        EstadoSistema.APAGADO,
    },
    EstadoSistema.APAGADO: {
        EstadoSistema.INICIALIZANDO,
    },
}


def es_transicion_valida(origen: EstadoSistema, destino: EstadoSistema) -> bool:
    """Verifica si la transición entre dos estados principales de la FSM está permitida."""
    if origen == destino:
        return True
    permitidos = TRANSICIONES_VALIDAS.get(origen, _TODOS_LOS_ESTADOS)
    return destino in permitidos


class IrrigationDomainError(Exception):
    """Excepción base de dominio."""
    pass


class EmergencyStopActiveError(IrrigationDomainError):
    """Lanzada cuando se intenta operar mientras el sistema está en parada de emergencia."""
    pass


class InvalidStateTransitionError(IrrigationDomainError):
    """Lanzada cuando se intenta una transición prohibida en la FSM."""
    pass
