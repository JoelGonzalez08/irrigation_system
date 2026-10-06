"""Estrategia de Riego por Umbral Fijo (Nivel 1 - Línea Base Reactiva)."""
from .base import EstrategiaRiego, ContextoEvaluacion, DecisionRiego


class EstrategiaUmbralFija(EstrategiaRiego):
    """Activa el riego de forma reactiva cuando la humedad cae por debajo del umbral mínimo."""

    def __init__(
        self,
        umbral_minimo: float = 40.0,
        duracion_segundos: int = 10,
        volumen_ml_estimado: float = 250.0
    ):
        super().__init__(tipo="UMBRAL_FIJO")
        self.umbral_minimo = umbral_minimo
        self.duracion_segundos = duracion_segundos
        self.volumen_ml_estimado = volumen_ml_estimado

    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Evalúa si la humedad actual está por debajo del umbral mínimo estático."""
        if contexto.humedad_suelo < self.umbral_minimo:
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=self.duracion_segundos,
                volumen_ml=self.volumen_ml_estimado,
                motivo=(
                    f"Humedad del suelo ({contexto.humedad_suelo:.1f}%) inferior "
                    f"al umbral crítico configurado ({self.umbral_minimo:.1f}%)."
                ),
                estrategia=self.tipo
            )

        return DecisionRiego(
            requiere_riego=False,
            duracion_segundos=0,
            volumen_ml=0.0,
            motivo=f"Humedad adecuada ({contexto.humedad_suelo:.1f}% >= {self.umbral_minimo:.1f}%).",
            estrategia=self.tipo
        )
