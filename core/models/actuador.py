"""Modelo de Actuador (Relé y Bomba de Riego) con interlock de seguridad."""
import logging
from datetime import datetime, timezone
from typing import Callable, Optional
from uuid import UUID, uuid4

logger = logging.getLogger("Actuador")


class Actuador:
    """Modela el actuador electromecánico (relé conectado a mini-bomba)."""

    def __init__(
        self,
        tipo: str = "Bomba_Agua",
        limite_seguridad_segundos: int = 60,
        comando_callback: Optional[Callable[[str, int], bool]] = None,
        actuador_id: Optional[str] = None,
        pin_hardware: Optional[int] = None
    ):
        self.id: UUID = uuid4()
        self.actuador_id: str = actuador_id or f"{tipo}-{str(self.id)[:8]}"
        self.tipo: str = tipo
        self.pin_hardware: Optional[int] = pin_hardware
        self.estado_actual: bool = False
        self.limite_seguridad_segundos: int = limite_seguridad_segundos
        self.comando_callback = comando_callback

        self.inicio_ultimo_riego: Optional[datetime] = None
        self.duracion_programada: int = 0

    def activar(self, duracion_segundos: int) -> bool:
        """Activa el actuador durante un lapso acotado por el límite de seguridad."""
        if duracion_segundos <= 0:
            logger.warning(f"Duración de activación inválida: {duracion_segundos}s.")
            return False

        duracion_efectiva = min(duracion_segundos, self.limite_seguridad_segundos)
        if duracion_efectiva < duracion_segundos:
            logger.warning(
                f"Duración solicitada ({duracion_segundos}s) superó límite de seguridad. "
                f"Limitada a {duracion_efectiva}s."
            )

        # Si hay un callback de comunicación M2M conectado, despacha el comando físico
        if self.comando_callback:
            exito = self.comando_callback("ACTIVAR_RIEGO", duracion_efectiva)
            if not exito:
                logger.error(f"Fallo al despachar activación hacia el actuador {self.actuador_id}.")
                return False

        self.estado_actual = True
        self.duracion_programada = duracion_efectiva
        self.inicio_ultimo_riego = datetime.now(timezone.utc)
        logger.info(f"Actuador {self.actuador_id} encendido por {duracion_efectiva}s.")
        return True

    def desactivar(self) -> bool:
        """Desactiva inmediatamente el actuador (corte de energía de bomba)."""
        if self.comando_callback:
            self.comando_callback("DETENER_RIEGO", 0)

        self.estado_actual = False
        self.duracion_programada = 0
        logger.info(f"Actuador {self.actuador_id} apagado.")
        return True

    def expirar_si_corresponde(self) -> bool:
        """Marca el actuador como apagado cuando ya pasó la duración programada.

        El nodo de campo corta la bomba por su cuenta al terminar el pulso; aquí solo se
        refleja ese corte en el estado (no se envía ningún comando). Retorna True si expiró.
        """
        if not self.estado_actual or self.inicio_ultimo_riego is None or self.duracion_programada <= 0:
            return False
        transcurrido = (datetime.now(timezone.utc) - self.inicio_ultimo_riego).total_seconds()
        if transcurrido < self.duracion_programada:
            return False
        self.estado_actual = False
        self.duracion_programada = 0
        logger.info(f"Actuador {self.actuador_id}: pulso finalizado por tiempo.")
        return True

    def obtener_estado(self) -> bool:
        """Retorna el estado operativo actual del actuador (True=Activo, False=Inactivo)."""
        return self.estado_actual

    def obtenerEstado(self) -> bool:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.obtener_estado()
