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

    def evaluar(self, contexto: ContextoEvaluacion, mutar_estado: bool = True) -> DecisionRiego:
        """Verifica si la hora actual cae en alguna de las ventanas configuradas y no se ha regado hoy."""
        ahora = contexto.hora_actual or datetime.now(timezone.utc)
        hora_actual = ahora.time()
        fecha_actual = ahora.date()

        for idx, (h_ini, h_fin) in enumerate(self.ventanas):
            if h_ini <= hora_actual <= h_fin:
                # Si el contexto provee min_desde_riego y es menor a la duración de la ventana, ya regó en esta ventana
                duracion_ventana_min = max(
                    1.0,
                    ((h_fin.hour * 60 + h_fin.minute) - (h_ini.hour * 60 + h_ini.minute)) + 1.0,
                )
                if contexto.min_desde_riego is not None and contexto.min_desde_riego <= duracion_ventana_min:
                    return DecisionRiego(
                        requiere_riego=False,
                        motivo=f"Riego ya ejecutado recientemente (hace {contexto.min_desde_riego:.1f} min) en la ventana {h_ini}-{h_fin}.",
                        estrategia=self.tipo,
                    )

                if self._ultimos_riegos_por_ventana.get(idx) == fecha_actual:
                    return DecisionRiego(
                        requiere_riego=False,
                        motivo=f"Riego ya ejecutado hoy ({fecha_actual}) para la ventana {h_ini}-{h_fin}.",
                        estrategia=self.tipo
                    )

                # Registrar ejecución para esta ventana cuando mutar_estado está activo
                if mutar_estado:
                    self._ultimos_riegos_por_ventana[idx] = fecha_actual
                    self.ultimo_riego_fecha = fecha_actual
                    self._ultima_ventana_marcada = idx
                return DecisionRiego(
                    requiere_riego=True,
                    duracion_segundos=self.duracion_segundos,
                    volumen_ml=self.volumen_ml_estimado,
                    motivo=f"Hora actual ({hora_actual.strftime('%H:%M')}) dentro de la ventana programada ({h_ini.strftime('%H:%M')}-{h_fin.strftime('%H:%M')}).",
                    estrategia=self.tipo,
                    codigo_decision="REGAR",
                    pulsos_fraccionados_s=(float(self.duracion_segundos),),
                    volumen_total_reposicion_ml=self.volumen_ml_estimado,
                )

        return DecisionRiego(
            requiere_riego=False,
            motivo=f"Fuera de las ventanas programadas (hora actual {hora_actual.strftime('%H:%M')}).",
            estrategia=self.tipo
        )

    def revertir_ultima_ejecucion(self, fecha: Optional[date] = None) -> None:
        """Revierte la marca de ventana ejecutada cuando un guardrail aguas abajo rechaza el pulso."""
        idx = getattr(self, "_ultima_ventana_marcada", None)
        if idx is not None and idx in self._ultimos_riegos_por_ventana:
            if fecha is None or self._ultimos_riegos_por_ventana[idx] == fecha:
                del self._ultimos_riegos_por_ventana[idx]
                if not self._ultimos_riegos_por_ventana:
                    self.ultimo_riego_fecha = None

