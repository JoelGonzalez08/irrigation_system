"""Estrategia de Riego por Umbral Fijo (Nivel 2 - Determinista y Autónoma con Fraccionamiento Hidráulico)."""
from typing import Optional
from core.models.zona_cultivo import ZonaCultivo
from .base import ContextoEvaluacion, DecisionRiego, EstrategiaRiego


class EstrategiaUmbralFija(EstrategiaRiego):
    """Activa el riego de forma determinista cuando la humedad alcanza el umbral fijo (F05),
    respetando bloqueo por saturación (> 40%), intervalo de infiltración Delta_min y fraccionamiento F28-F29.
    """

    def __init__(
        self,
        umbral_minimo: Optional[float] = None,
        duracion_segundos: int = 10,
        volumen_ml_estimado: float = 250.0,
        zona: Optional[ZonaCultivo] = None,
        theta_sat_pct: float = 40.0
    ):
        super().__init__(tipo="UMBRAL_FIJO")
        self.zona = zona
        if self.zona is not None:
            self.umbral_minimo = (
                float(umbral_minimo) if umbral_minimo is not None else self.zona.theta_umbral_pct
            )
            self.theta_sat_pct = self.zona.theta_sat_pct
            self.duracion_segundos = min(self.zona.t_max, max(self.zona.t_min, int(duracion_segundos)))
            self.volumen_ml_estimado = self.zona.calcular_volumen(self.duracion_segundos)
        else:
            self.umbral_minimo = float(umbral_minimo) if umbral_minimo is not None else 40.0
            self.theta_sat_pct = float(theta_sat_pct)
            self.duracion_segundos = int(duracion_segundos)
            self.volumen_ml_estimado = float(volumen_ml_estimado)

    def evaluar(self, contexto: ContextoEvaluacion) -> DecisionRiego:
        """Evalúa las reglas deterministas del Nivel 2 (Sección 6 y Tarea 5)."""
        theta = float(contexto.humedad_suelo)

        # 1. Regla: Calidad de lectura inválida -> SIN_DATO_VALIDO
        if contexto.calidad_lectura == "INVALIDA":
            return DecisionRiego(
                requiere_riego=False,
                duracion_segundos=0,
                volumen_ml=0.0,
                motivo="SIN_DATO_VALIDO: lectura descartada por fallo de integridad o divergencia de sondas.",
                estrategia=self.tipo,
                codigo_decision="SIN_DATO_VALIDO",
            )

        # 2. Regla: Bloqueo determinista por saturación (theta > 40.0%)
        if theta > self.theta_sat_pct:
            return DecisionRiego(
                requiere_riego=False,
                duracion_segundos=0,
                volumen_ml=0.0,
                motivo=(
                    f"BLOQUEO_SATURACION: humedad actual ({theta:.1f}%) supera el límite de "
                    f"saturación ({self.theta_sat_pct:.1f}%). Riego bloqueado para evitar asfixia radicular."
                ),
                estrategia=self.tipo,
                codigo_decision="BLOQUEO_SATURACION",
            )

        # 3. Evaluación del umbral (theta <= theta_umbral cuando hay ZonaCultivo; theta < umbral en modo legado)
        en_umbral = (theta <= self.umbral_minimo) if self.zona is not None else (theta < self.umbral_minimo)

        if en_umbral:
            # 3a. Verificar tiempo de espera por infiltración Delta_min
            if self.zona is not None:
                if contexto.min_desde_riego is not None:
                    cumple_delta = contexto.min_desde_riego >= self.zona.delta_min_min
                    min_trans = contexto.min_desde_riego
                else:
                    cumple_delta, min_trans = self.zona.ha_pasado_intervalo_minimo(contexto.hora_actual)

                if not cumple_delta:
                    return DecisionRiego(
                        requiere_riego=False,
                        duracion_segundos=0,
                        volumen_ml=0.0,
                        motivo=(
                            f"ESPERAR_INFILTRACION: han transcurrido {min_trans:.1f} min desde el último pulso "
                            f"(requiere Delta_min = {self.zona.delta_min_min:.1f} min)."
                        ),
                        estrategia=self.tipo,
                        codigo_decision="ESPERAR_INFILTRACION",
                    )

                # 3b. Calcular dosificación y fraccionamiento hidráulico (F07, F28, F29)
                dr = self.zona.dr_mm(theta)
                v_bruto = self.zona.volumen_ml(dr)
                pulsos = self.zona.pulsos_s(v_bruto)
                if pulsos:
                    duracion_pulso = int(round(pulsos[0]))
                    duracion_pulso = min(self.zona.t_max, max(self.zona.t_min, duracion_pulso))
                else:
                    duracion_pulso = self.zona.t_min
                vol_pulso = round(self.zona.calcular_volumen(duracion_pulso), 2)

                return DecisionRiego(
                    requiere_riego=True,
                    duracion_segundos=duracion_pulso,
                    volumen_ml=vol_pulso,
                    motivo=(
                        f"Humedad del suelo ({theta:.1f}%) inferior o igual al umbral crítico configurado "
                        f"({self.umbral_minimo:.1f}%). Dr={dr:.2f}mm, V_bruto={v_bruto:.1f}mL "
                        f"fraccionado en {len(pulsos)} pulso(s) de {pulsos[0] if pulsos else duracion_pulso:.1f}s."
                    ),
                    estrategia=self.tipo,
                    codigo_decision="REGAR",
                    pulsos_fraccionados_s=tuple(pulsos),
                    volumen_total_reposicion_ml=v_bruto,
                )

            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=self.duracion_segundos,
                volumen_ml=self.volumen_ml_estimado,
                motivo=(
                    f"Humedad del suelo ({theta:.1f}%) inferior "
                    f"al umbral crítico configurado ({self.umbral_minimo:.1f}%)."
                ),
                estrategia=self.tipo,
                codigo_decision="REGAR",
                pulsos_fraccionados_s=(float(self.duracion_segundos),),
                volumen_total_reposicion_ml=self.volumen_ml_estimado,
            )

        return DecisionRiego(
            requiere_riego=False,
            duracion_segundos=0,
            volumen_ml=0.0,
            motivo=f"Humedad adecuada ({theta:.1f}% >= {self.umbral_minimo:.1f}%).",
            estrategia=self.tipo,
            codigo_decision="NO_REGAR",
        )


# Alias exacto con el nombre citado en el documento de especificación (Tarea 5 / Sección 6)
EstrategiaUmbralFijo = EstrategiaUmbralFija
