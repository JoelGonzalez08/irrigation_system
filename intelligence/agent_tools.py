"""Arnés cerrado de herramientas para el Agente de Decisión Predictivo.
Conforme a la Tabla 8 y Sección 11.4 del informe de ingeniería.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from core.models import ZonaCultivo
from core.services import AnalisisHistorico
from intelligence.drying_rate_model import ModeloTasaSecado
from intelligence.rag_engine import RAGEngine
from intelligence.weather_client import OpenMeteoClient


@dataclass
class ResultadoTerminalPropuesta:
    """Salida terminal formal cuando el agente propone activar un ciclo de riego."""
    activar: bool
    duracion_segundos: int
    volumen_ml: float
    justificacion: str
    fragmentos_citados: List[str]  # IDs de fragmentos recuperados en esta sesión


@dataclass
class ResultadoTerminalSinEvidencia:
    """Salida terminal formal cuando no hay certeza agronómica o faltan datos."""
    motivo: str


class ArnesHerramientasAgente:
    """Conjunto cerrado de las 6 herramientas disponibles para el modelo de decisión."""

    def __init__(
        self,
        rag_engine: RAGEngine,
        analisis_historico: AnalisisHistorico,
        modelo_tasa_secado: ModeloTasaSecado,
        weather_client: OpenMeteoClient
    ):
        self.rag = rag_engine
        self.analisis = analisis_historico
        self.modelo_secado = modelo_tasa_secado
        self.weather = weather_client
        self.fragmentos_recuperados_en_sesion: Dict[str, str] = {}

    def reset_sesion(self):
        """Limpia los fragmentos cacheados al iniciar una nueva consulta del agente."""
        self.fragmentos_recuperados_en_sesion.clear()

    # --- HERRAMIENTA 1: buscar_conocimiento (Tabla 8) ---
    def buscar_conocimiento(self, query: str) -> List[Dict[str, Any]]:
        """Recupera fragmentos de la base de conocimiento agronómico (FAO-56 y guías)."""
        resultados = self.rag.buscar_conocimiento(query, top_k=4, umbral_similitud=0.20)
        for r in resultados:
            self.fragmentos_recuperados_en_sesion[r["fragmento_id"]] = r["contenido"]
        return resultados


    # --- HERRAMIENTA 2: consultar_tendencia (Tabla 8) ---
    def consultar_tendencia(self, zona_id: str) -> Dict[str, Any]:
        """Consulta el histórico propio de la zona para obtener la tasa de desecación observada dH/dt (%/h)."""
        tasa = self.analisis.calcular_tasa_desecacion_actual(zona_id, ventana_horas=2.0)
        return {
            "zona_id": zona_id,
            "tasa_desecacion_actual_pct_hora": tasa,
            "interpretacion": "Secado rápido" if (tasa and tasa > 1.2) else ("Secado moderado" if tasa else "Sin datos suficientes")
        }

    # --- HERRAMIENTA 3: predecir_tiempo_a_umbral (Tabla 8) ---
    def predecir_tiempo_a_umbral(
        self,
        humedad_actual: float,
        humedad_critica_hc: float,
        temperatura: float,
        luminosidad: float,
        hora_del_dia: float,
        minutos_desde_ultimo_riego: float
    ) -> Dict[str, Any]:
        """Proyecta mediante el modelo numérico el tiempo restante tumbral hasta alcanzar Hc (Ecuación 3)."""
        tumbral = self.modelo_secado.predecir_tiempo_al_umbral(
            humedad_actual=humedad_actual,
            humedad_critica_hc=humedad_critica_hc,
            temperatura=temperatura,
            luminosidad=luminosidad,
            hora_del_dia=hora_del_dia,
            minutos_desde_ultimo_riego=minutos_desde_ultimo_riego
        )
        tasa_r = self.modelo_secado.predecir_tasa(
            humedad_suelo=humedad_actual,
            temperatura=temperatura,
            luminosidad=luminosidad,
            hora_del_dia=hora_del_dia,
            minutos_desde_ultimo_riego=minutos_desde_ultimo_riego
        )
        return {
            "tiempo_hasta_umbral_minutos": tumbral,
            "tasa_secado_proyectada_r_hat": tasa_r,
            "alerta_inminente": (tumbral is not None and tumbral <= 90.0)
        }

    # --- HERRAMIENTA 4: consultar_pronostico (Tabla 8) ---
    def consultar_pronostico(self) -> Dict[str, Any]:
        """Consulta en vivo el pronóstico externo de lluvia y evapotranspiración FAO (ET0)."""
        return self.weather.consultar_pronostico_en_vivo()

    # --- HERRAMIENTA 5: proponer_riego (Salida terminal, Tabla 8) ---
    def proponer_riego(
        self,
        zona: ZonaCultivo,
        duracion_segundos: Optional[int] = None,
        justificacion: str = "",
        fragmentos_citados: Optional[List[str]] = None,
        humedad_actual: Optional[float] = None
    ) -> ResultadoTerminalPropuesta:
        """Salida terminal 1: Propuesta formal de activación de riego hacia el ControladorRiego.
        Si duracion_segundos no se especifica o es 0 y se proporciona humedad_actual,
        calcula la dosificación volumétrica óptima basada en el déficit hídrico de FAO-56 (Fase B).
        """
        fragmentos = fragmentos_citados or []
        if (duracion_segundos is None or duracion_segundos <= 0) and humedad_actual is not None:
            duracion, volumen = zona.calcular_dosis_optima(humedad_actual)
        else:
            duracion = int(duracion_segundos) if duracion_segundos is not None else zona.t_min
            volumen = zona.calcular_volumen(duracion)

        return ResultadoTerminalPropuesta(
            activar=True,
            duracion_segundos=duracion,
            volumen_ml=volumen,
            justificacion=justificacion,
            fragmentos_citados=fragmentos
        )

    # --- HERRAMIENTA 6: declarar_sin_evidencia (Salida terminal, Tabla 8) ---
    def declarar_sin_evidencia(self, motivo: str) -> ResultadoTerminalSinEvidencia:
        """Salida terminal 2: Declara incertidumbre, cediendo el control al respaldo de umbral fijo."""
        return ResultadoTerminalSinEvidencia(motivo=motivo)
