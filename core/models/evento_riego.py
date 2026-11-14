"""Modelo de Dominio para registrar los Eventos de Riego ejecutados."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4


@dataclass(frozen=True)
class EventoRiego:
    """Registra de forma inmutable la ejecución de un ciclo de riego."""
    zona_id: str
    duracion_segundos: int
    volumen_ml: float
    origen: str  # 'MANUAL', 'AUTOMATICO_UMBRAL', 'AUTOMATICO_PREDICTIVO'
    id: UUID = field(default_factory=uuid4)
    hora_inicio: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    hora_fin: Optional[datetime] = None
    exitoso: bool = True
    motivo: str = ""

    def __post_init__(self):
        if self.hora_fin is None and self.hora_inicio is not None:
            object.__setattr__(
                self,
                "hora_fin",
                self.hora_inicio + timedelta(seconds=max(0, int(self.duracion_segundos))),
            )

    def calcular_duracion(self) -> int:
        """Calcula la duración efectiva del evento en segundos conforme al Diagrama de Clases UML."""
        if self.hora_fin is not None and self.hora_inicio is not None:
            delta = int(round((self.hora_fin - self.hora_inicio).total_seconds()))
            if delta > 0:
                return delta
        return int(self.duracion_segundos)

    def calcularDuracion(self) -> int:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.calcular_duracion()

    def to_dict(self) -> dict:
        """Serializa el evento a un diccionario compatible con persistencia y HMI."""
        ts_inicio = self.hora_inicio.isoformat()
        ts_fin = self.hora_fin.isoformat() if self.hora_fin else ts_inicio
        return {
            "id": str(self.id),
            "evento_id": str(self.id),
            "zona_id": self.zona_id,
            "duracion_segundos": self.duracion_segundos,
            "volumen_ml": self.volumen_ml,
            "origen": self.origen,
            "hora_inicio": ts_inicio,
            "hora_fin": ts_fin,
            "fecha_hora": ts_inicio,
            "exitoso": self.exitoso,
            "motivo": self.motivo,
        }
