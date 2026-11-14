"""Buffer local de contingencia para mitigar el estado FalloPersistencia de la FSM.
Implementa el patrón Outbox en memoria para evitar pérdida de telemetría ante bloqueos de SQLite.
"""
import collections
import logging
import threading
from typing import Deque, List, Optional, Tuple
from core.models import EventoRiego, LecturaSensor

logger = logging.getLogger("LocalBuffer")


class LocalBuffer:
    """Cola thread-safe en memoria para amortiguar fallos transitorios de persistencia."""

    def __init__(self, capacidad_maxima: int = 5000):
        self.capacidad_maxima = capacidad_maxima
        self._cola_lecturas: Deque[Tuple[LecturaSensor, Optional[str]]] = collections.deque(maxlen=capacidad_maxima)
        self._cola_eventos: Deque[EventoRiego] = collections.deque(maxlen=capacidad_maxima)
        self._lock = threading.Lock()

    def encolar_lectura(self, lectura: LecturaSensor, zona_id: Optional[str] = None):
        """Encola una lectura rechazada por SQLite."""
        with self._lock:
            self._cola_lecturas.append((lectura, zona_id))
            logger.warning(
                f"[LocalBuffer] Lectura {lectura.sensor_id}={lectura.valor} encolada en buffer local. "
                f"Total encoladas: {len(self._cola_lecturas)}"
            )

    def encolar_evento(self, evento: EventoRiego):
        """Encola un evento de riego no persistido."""
        with self._lock:
            self._cola_eventos.append(evento)
            logger.warning(
                f"[LocalBuffer] Evento de riego encolado en buffer local. Total eventos: {len(self._cola_eventos)}"
            )

    @property
    def total_elementos(self) -> int:
        """Retorna el número total de registros pendientes en el buffer."""
        with self._lock:
            return len(self._cola_lecturas) + len(self._cola_eventos)

    def contar_pendientes(self) -> int:
        """Alias compatible con M2MBridge para consultar la cantidad de registros pendientes."""
        return self.total_elementos

    def sincronizar_con_repositorio(self, repositorio_operativo) -> Tuple[int, int]:
        """Alias compatible con M2MBridge para vaciar el buffer local hacia el repositorio operativo."""
        return self.flush(repositorio_operativo)

    def flush(self, repositorio_operativo) -> Tuple[int, int]:
        """Intenta vaciar las lecturas y eventos acumulados hacia la base de datos operativa.
        
        Retorna (lecturas_persistidas, eventos_persistidos).
        """
        if self.total_elementos == 0:
            return 0, 0

        lecturas_guardadas = 0
        eventos_guardados = 0

        with self._lock:
            # 1. Vaciar lecturas
            while self._cola_lecturas:
                lectura, zona_id = self._cola_lecturas[0]
                try:
                    repositorio_operativo.guardar_lectura(lectura, zona_id=zona_id)
                    self._cola_lecturas.popleft()
                    lecturas_guardadas += 1
                except Exception as e:
                    logger.error(f"[LocalBuffer] Fallo persistiendo lectura encolada: {e}. Abortando flush.")
                    break

            # 2. Vaciar eventos
            while self._cola_eventos:
                evento = self._cola_eventos[0]
                try:
                    repositorio_operativo.guardar_evento(evento)
                    self._cola_eventos.popleft()
                    eventos_guardados += 1
                except Exception as e:
                    logger.error(f"[LocalBuffer] Fallo persistiendo evento encolado: {e}. Abortando flush.")
                    break

        if lecturas_guardadas > 0 or eventos_guardados > 0:
            logger.info(
                f"[LocalBuffer] Flush exitoso: {lecturas_guardadas} lecturas y {eventos_guardados} eventos recuperados."
            )

        return lecturas_guardadas, eventos_guardados
