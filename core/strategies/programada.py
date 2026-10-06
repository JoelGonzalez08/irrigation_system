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
        volumen_ml_estimado: float = 350.0,
        ventanas: Optional[list] = None
    ):
        super().__init__(tipo="PROGRAMADA_HORARIO")
        self.hora_inicio = hora_inicio
        self.hora_fin = hora_fin
        self.duracion_segundos = duracion_segundos
        self.volumen_ml_estimado = volumen_ml_estimado
        self.ultimo_riego_fecha: Optional[date] = None

        if ventanas:
            self.ventanas = list(ventanas)
        else:
            self.ventanas = [(self.hora_inicio, self.hora_fin)]
        self._ultimos_riegos_por_ventana: dict = {}

    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Verifica si la hora actual cae en alguna de las ventanas configuradas y no se ha regado hoy."""
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        hora_actual = ahora.time()
        fecha_actual = ahora.date()

        for idx, (h_ini, h_fin) in enumerate(self.ventanas):
            if h_ini <= hora_actual <= h_fin:
                if self._ultimos_riegos_por_ventana.get(idx) == fecha_actual:
                    return DecisionRiego(
                        requiere_riego=False,
                        motivo=f"Riego ya ejecutado hoy ({fecha_actual}) para la ventana {h_ini}-{h_fin}.",
                        estrategia=self.tipo
                    )

                # Registrar ejecución para esta ventana y actualizar compatibilidad
                self._ultimos_riegos_por_ventana[idx] = fecha_actual
                self.ultimo_riego_fecha = fecha_actual
                return DecisionRiego(
                    requiere_riego=True,
                    duracion_segundos=self.duracion_segundos,
                    volumen_ml=self.volumen_ml_estimado,
                    motivo=f"Hora actual ({hora_actual.strftime('%H:%M')}) dentro de la ventana programada ({h_ini.strftime('%H:%M')}-{h_fin.strftime('%H:%M')}).",
                    estrategia=self.tipo
                )

        return DecisionRiego(
            requiere_riego=False,
            motivo=f"Fuera de las ventanas programadas (hora actual {hora_actual.strftime('%H:%M')}).",
            estrategia=self.tipo
        )

