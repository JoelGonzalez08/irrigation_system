"""Modelo de Dominio para registrar los Eventos de Riego ejecutados."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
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
    exitoso: bool = True
    motivo: str = ""

    def to_dict(self) -> dict:
        """Serializa el evento a un diccionario compatible con persistencia."""
        return {
            "id": str(self.id),
            "zona_id": self.zona_id,
            "duracion_segundos": self.duracion_segundos,
            "volumen_ml": self.volumen_ml,
            "origen": self.origen,
            "hora_inicio": self.hora_inicio.isoformat(),
            "exitoso": self.exitoso,
            "motivo": self.motivo
        }
