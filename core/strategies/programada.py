"""Estrategia de Riego Programada por Horario Fijo (Convencional)."""
from datetime import date, datetime, time, timezone
from typing import Optional
from .base import EstrategiaRiego, ContextoEvaluacion, DecisionRiego


class EstrategiaProgramadaHorario(EstrategiaRiego):
    """Activa el riego dentro de ventanas horarias diarias predefinidas."""

    def __init__(
        self,
        hora_inicio: time = time(hour=6, minute=0),
        hora_fin: time = time(hour=6, minute=15),
        duracion_segundos: int = 15,
        volumen_ml_estimado: float = 350.0
    ):
        super().__init__(tipo="PROGRAMADA_HORARIO")
        self.hora_inicio = hora_inicio
        self.hora_fin = hora_fin
        self.duracion_segundos = duracion_segundos
        self.volumen_ml_estimado = volumen_ml_estimado
        self.ultimo_riego_fecha: Optional[date] = None

    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Verifica si la hora actual cae en la ventana configurada y no se ha regado hoy."""
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        hora_actual = ahora.time()
        fecha_actual = ahora.date()

        # Comprobar si está dentro de la ventana horaria
        dentro_de_ventana = self.hora_inicio <= hora_actual <= self.hora_fin

        if dentro_de_ventana:
            if self.ultimo_riego_fecha == fecha_actual:
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"Riego ya ejecutado hoy ({fecha_actual}) para la ventana {self.hora_inicio}-{self.hora_fin}.",
                    estrategia=self.tipo
                )

            # Marcar fecha de riego
            self.ultimo_riego_fecha = fecha_actual
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=self.duracion_segundos,
                volumen_ml=self.volumen_ml_estimado,
                motivo=f"Hora actual ({hora_actual.strftime('%H:%M')}) dentro de la ventana programada.",
                estrategia=self.tipo
            )

        return DecisionRiego(
            requiere_riego=False,
            motivo=f"Fuera de la ventana programada ({self.hora_inicio.strftime('%H:%M')} a {self.hora_fin.strftime('%H:%M')}).",
            estrategia=self.tipo
        )
