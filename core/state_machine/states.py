"""Definición de estados y excepciones para la Máquina de Estados Finita (FSM).
Basado directamente en el Diagrama de Estados UML del proyecto.
"""
from enum import Enum, auto


class EstadoSistema(Enum):
    """Estados principales del sistema según el Diagrama de Estados UML."""
    INICIALIZANDO = auto()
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


class SubestadoManual(Enum):
    """Subestados de la macrofase MODO_MANUAL."""
    ESPERANDO_COMANDO = auto()
    RIEGO_MANUAL_ACTIVO = auto()


class IrrigationDomainError(Exception):
    """Excepción base de dominio."""
    pass


class EmergencyStopActiveError(IrrigationDomainError):
    """Lanzada cuando se intenta operar mientras el sistema está en parada de emergencia."""
    pass


class InvalidStateTransitionError(IrrigationDomainError):
    """Lanzada cuando se intenta una transición prohibida en la FSM."""
    pass
