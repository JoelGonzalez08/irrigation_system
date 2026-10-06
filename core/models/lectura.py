"""Modelo de datos inmutable para las lecturas de los sensores con validación determinista.
Conforme a las especificaciones de la Tabla 5 y Sección 8.1 del informe de ingeniería.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Tuple
from uuid import UUID, uuid4


@dataclass(frozen=True)
class LecturaSensor:
    """Representa una medición puntual capturada por un sensor físico o virtual."""
    sensor_id: str
    valor: float
    unidad_medida: str
    tipo_variable: str = "humedad_suelo"  # 'humedad_suelo', 'temperatura', 'humedad_ambiente', 'luminosidad'
    id: UUID = field(default_factory=uuid4)
    fecha_hora: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def es_valida(self, validar_tiempo_real: bool = False, tolerancia_tiempo_segundos: float = 300.0) -> Tuple[bool, str]:
        """Comprueba esquema, rango físico de la variable y opcionalmente desfase en tiempo real (Tabla 5).
        
        Retorna (True, "") si es válida, o (False, "motivo") si debe descartarse.
        """
        # 1. Validación opcional de marca de tiempo en ingestión en vivo
        if validar_tiempo_real:
            ahora = datetime.now(timezone.utc)
            delta = abs((ahora - self.fecha_hora).total_seconds())
            if delta > tolerancia_tiempo_segundos:
                return False, f"Marca temporal desfasada ({delta:.1f}s de diferencia con el servidor)."

        # 2. Validación de rangos físicos de operación (Tabla 5)
        tipo = self.tipo_variable.lower()

        if "humedad_suelo" in tipo:
            if not (0.0 <= self.valor <= 100.0):
                return False, f"Humedad de suelo ({self.valor}%) fuera de rango válido [0, 100]."

        elif "temperatura" in tipo:
            if not (-40.0 <= self.valor <= 80.0):
                return False, f"Temperatura ({self.valor}°C) fuera de rango operativo DHT22 [-40, 80]."

        elif "humedad_ambiente" in tipo or "humedad_aire" in tipo:
            if not (0.0 <= self.valor <= 100.0):
                return False, f"Humedad relativa del aire ({self.valor}%) fuera de rango válido [0, 100]."

        elif "luminosidad" in tipo or "luz" in tipo:
            # Rango relativo normalizado [0, 1] o lecturas analógicas crudas [0, 4095]
            if not (0.0 <= self.valor <= 4095.0):
                return False, f"Luminosidad ({self.valor}) no puede ser negativa ni superar rango ADC."

        return True, ""

    def to_dict(self) -> dict:
        """Serializa la lectura a formato diccionario."""
        return {
            "id": str(self.id),
            "sensor_id": self.sensor_id,
            "tipo_variable": self.tipo_variable,
            "valor": self.valor,
            "unidad_medida": self.unidad_medida,
            "fecha_hora": self.fecha_hora.isoformat()
        }
