"""Modelo de datos inmutable para las lecturas de los sensores."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID, uuid4


@dataclass(frozen=True)
class LecturaSensor:
    """Representa una medición puntual capturada por un sensor físico o virtual."""
    sensor_id: str
    valor: float
    unidad_medida: str
    id: UUID = field(default_factory=uuid4)
    fecha_hora: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        """Serializa la lectura a formato diccionario."""
        return {
            "id": str(self.id),
            "sensor_id": self.sensor_id,
            "valor": self.valor,
            "unidad_medida": self.unidad_medida,
            "fecha_hora": self.fecha_hora.isoformat()
        }
