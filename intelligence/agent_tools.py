"""Arnés cerrado de herramientas para el Agente de Decisión Predictivo (Nivel 3 Cognitivo).

Soporta:
- Las 6 herramientas base de decisión (Tabla 8 y Sección 11.4).
- Herramienta 7 (`consultar_balance_fao56`): Balance hídrico FAO-56 en vivo (TAW, RAW, Dr, VPD, ETc, pulsos fraccionados) y Contrato Diagnóstico Determinista (`diagnosticar`).
- Herramienta 8 (`diagnosticar_operacion`): Diagnóstico operativo en lenguaje natural cruzando telemetría con reglas de negocio (Capa 2) y agronomía (Capa 1).
- Herramienta 9 (`auditar_calculo_riego`): Auditoría matemática explicable de las ecuaciones F03, F04, F05, F07, F28 y F29 con citas a Saxton & Rawls (2006) y FAO-56.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.models import ZonaCultivo
from core.services import AnalisisHistorico
from core.services.agro_formulas import (
    LAT_CARTAGENA,
    calcular_tiempo_al_umbral_h,
    et0_hargreaves,
    etc_cultivo,
    ra_mm,
    tasa_secado_media_pct_h,
    vpd_kpa,
)
from core.services.etapas import diagnosticar, obtener_etapa
from core.services.hardware import estado_temp_pimenton, pulsos_con_arranque
from core.services.monitoreo import estado_hr, estado_temperatura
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
    pulsos_fraccionados_s: List[float] = field(default_factory=list)
    modo_ejecucion: str = "AUTONOMO"  # "AUTONOMO" | "REQUIERE_APROBACION_HUMANA"
    motivo_hitl: Optional[str] = None


@dataclass
class ResultadoTerminalSinEvidencia:
    """Salida terminal formal cuando no hay certeza agronómica o faltan datos."""
    motivo: str


class ArnesHerramientasAgente:
    """Conjunto cerrado de herramientas deterministas y de consulta vectorial para el Agente Nivel 3."""

    def __init__(
        self,
        rag_engine: RAGEngine,
        analisis_historico: AnalisisHistorico,
        modelo_tasa_secado: ModeloTasaSecado,
        weather_client: OpenMeteoClient,
    ):
        self.rag = rag_engine
        self.analisis = analisis_historico
        self.modelo_secado = modelo_tasa_secado
        self.weather = weather_client
        self.fragmentos_recuperados_en_sesion: Dict[str, str] = {}
        self.fragmentos_detalle_en_sesion: Dict[str, Dict[str, Any]] = {}

    def reset_sesion(self):
        """Limpia los fragmentos cacheados al iniciar una nueva consulta del agente."""
        self.fragmentos_recuperados_en_sesion.clear()
        self.fragmentos_detalle_en_sesion.clear()

    # --- HERRAMIENTA 1: buscar_conocimiento (Tabla 8) ---
    def buscar_conocimiento(
        self,
        query: str,
        categoria: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Recupera fragmentos de la base de conocimiento agronómico (Capa 1) y reglas del sistema (Capa 2)."""
        resultados = self.rag.buscar_conocimiento(
            query,
            top_k=4,
            umbral_similitud=0.20,
            categoria=categoria,
        )
        for r in resultados:
            self.fragmentos_recuperados_en_sesion[r["fragmento_id"]] = r["contenido"]
            self.fragmentos_detalle_en_sesion[r["fragmento_id"]] = dict(r)
        return resultados

    # --- HERRAMIENTA 2: consultar_tendencia (Tabla 8) ---
    def consultar_tendencia(self, zona_id: str) -> Dict[str, Any]:
        """Consulta el histórico propio de la zona para obtener la tasa de desecación observada dH/dt (%/h)."""
        tasa = self.analisis.calcular_tasa_desecacion_actual(zona_id, ventana_horas=2.0)
        return {
            "zona_id": zona_id,
            "tasa_desecacion_actual_pct_hora": tasa,
            "interpretacion": (
                "Secado rápido"
                if (tasa and tasa > 1.2)
                else ("Secado moderado" if tasa else "Sin datos suficientes")
            ),
        }

    # --- HERRAMIENTA 3: predecir_tiempo_a_umbral (Tabla 8) ---
    def predecir_tiempo_a_umbral(
        self,
        humedad_actual: float,
        humedad_critica_hc: float,
        temperatura: float,
        luminosidad: float,
        hora_del_dia: float,
        minutos_desde_ultimo_riego: float,
    ) -> Dict[str, Any]:
        """Proyecta mediante el modelo numérico el tiempo restante tumbral hasta alcanzar Hc (Ecuación 3)."""
        tumbral = self.modelo_secado.predecir_tiempo_al_umbral(
            humedad_actual=humedad_actual,
            humedad_critica_hc=humedad_critica_hc,
            temperatura=temperatura,
            luminosidad=luminosidad,
            hora_del_dia=hora_del_dia,
            minutos_desde_ultimo_riego=minutos_desde_ultimo_riego,
        )
        tasa_r = self.modelo_secado.predecir_tasa(
            humedad_suelo=humedad_actual,
            temperatura=temperatura,
            luminosidad=luminosidad,
            hora_del_dia=hora_del_dia,
            minutos_desde_ultimo_riego=minutos_desde_ultimo_riego,
        )
        return {
            "tiempo_hasta_umbral_minutos": tumbral,
            "tasa_secado_proyectada_r_hat": tasa_r,
            "alerta_inminente": (tumbral is not None and tumbral <= 90.0),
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
        humedad_actual: Optional[float] = None,
        hallazgos_diagnostico: Optional[List[str]] = None,
        t0_cebado_s: float = 1.5,
    ) -> ResultadoTerminalPropuesta:
        """Salida terminal 1: Propuesta formal de activación de riego hacia el ControladorRiego.

        Calcula la dosificación volumétrica óptima basada en el déficit hídrico FAO-56,
        genera el tren de pulsos fraccionados respetando la velocidad de infiltración básica
        del Suelo Franco-Arenoso (Ib = 25 mm/h) y clasifica si requiere aprobación humana (HITL).
        """
        fragmentos = fragmentos_citados or []
        if (duracion_segundos is None or duracion_segundos <= 0) and humedad_actual is not None:
            duracion, volumen = zona.calcular_dosis_optima(humedad_actual)
        else:
            duracion = int(duracion_segundos) if duracion_segundos is not None else zona.t_min
            volumen = zona.calcular_volumen(duracion)

        pulsos_s = pulsos_con_arranque(
            zona,
            volumen,
            zona.q_ml_s,
            t0_cebado_s,
        )

        modo_ejecucion = "AUTONOMO"
        motivo_hitl = None
        hallazgos = hallazgos_diagnostico or []
        if "SONDA_SOSPECHOSA" in hallazgos:
            modo_ejecucion = "REQUIERE_APROBACION_HUMANA"
            motivo_hitl = (
                "Anomalía detectada en sonda única (SONDA_SOSPECHOSA): posible desacople sonda-suelo o "
                "falta de incremento post-riego. Se solicita confirmación humana para prevenir inundación."
            )
        elif "TEMPERATURA_CRITICA" in hallazgos:
            modo_ejecucion = "REQUIERE_APROBACION_HUMANA"
            motivo_hitl = (
                "Alerta térmica extrema (TEMPERATURA_CRITICA > 35 °C): se recomienda validar el riego "
                "preventivo fraccionado con el operador."
            )

        return ResultadoTerminalPropuesta(
            activar=True,
            duracion_segundos=duracion,
            volumen_ml=volumen,
            justificacion=justificacion,
            fragmentos_citados=fragmentos,
            pulsos_fraccionados_s=pulsos_s,
            modo_ejecucion=modo_ejecucion,
            motivo_hitl=motivo_hitl,
        )

    # --- HERRAMIENTA 6: declarar_sin_evidencia (Salida terminal, Tabla 8) ---
    def declarar_sin_evidencia(self, motivo: str) -> ResultadoTerminalSinEvidencia:
        """Salida terminal 2: Declara incertidumbre, cediendo el control al respaldo de umbral fijo."""
        return ResultadoTerminalSinEvidencia(motivo=motivo)

    # --- HERRAMIENTA 7: consultar_balance_fao56 (Capa 3 Dinámica) ---
    def consultar_balance_fao56(
        self,
        zona: ZonaCultivo,
        humedad_actual: float,
        temperatura: float = 28.0,
        humedad_ambiente: float = 65.0,
        luminosidad: float = 15000.0,
        min_desde_riego: float = 120.0,
        calidad_sonda: str = "OK",
    ) -> Dict[str, Any]:
        """Calcula en vivo las métricas físicas FAO-56 (TAW, RAW, Dr, IA, VPD, ET0, ETc) y el Contrato Diagnóstico."""
        lux_real = luminosidad * 25000.0 if luminosidad <= 1.5 else luminosidad
        etapa_obj = obtener_etapa(zona.especie, zona.etapa_fenologica)
        kc_val = etapa_obj.kc(0.5)
        dr = zona.dr_mm(humedad_actual)
        taw = zona.taw_mm
        raw = zona.raw_mm
        ia = min(1.0, max(0.0, dr / taw)) if taw > 0 else 0.0
        vpd = vpd_kpa(temperatura, humedad_ambiente)

        j = datetime.now().timetuple().tm_yday
        ra = ra_mm(LAT_CARTAGENA, j)
        et0 = et0_hargreaves(max(temperatura, 30.0), min(temperatura - 6.0, 24.0), ra, 1.0)
        etc = etc_cultivo(kc_val, et0)
        tasa_media = tasa_secado_media_pct_h(etc, zona.zr_m)
        t_umbral_h = calcular_tiempo_al_umbral_h(humedad_actual, zona.theta_umbral_pct, tasa_media)

        v_bruto = zona.volumen_ml(dr)
        pulsos = pulsos_con_arranque(zona, v_bruto, zona.q_ml_s, 1.5) if v_bruto > 0 else []

        res_ciclo: Dict[str, Any] = {
            "valida_suelo": True,
            "valida_aire": True,
            "valida_luz": True,
            "luz_saturada": lux_real >= 120000.0,
            "calidad": calidad_sonda,
            "theta": float(humedad_actual),
            "min_desde_riego": float(min_desde_riego),
            "dr_mm": round(dr, 3),
            "ia": round(ia, 3),
            "theta_umbral": round(zona.theta_umbral_pct, 2),
            "taw_mm": round(taw, 2),
            "raw_mm": round(raw, 2),
            "estado_suelo": zona.estado_suelo(humedad_actual),
            "temp": float(temperatura),
            "hr": float(humedad_ambiente),
            "lux": float(lux_real),
            "vpd": round(vpd, 3),
            "estado_temp": (
                estado_temp_pimenton(temperatura, lux_real)
                if zona.especie == "Capsicum"
                else estado_temperatura(temperatura, zona.especie)
            ),
            "estado_hr": estado_hr(humedad_ambiente),
            "et0": round(et0, 3),
            "kc": round(kc_val, 3),
            "etc": round(etc, 3),
            "tasa_media": round(tasa_media, 4),
            "t_umbral_h": round(t_umbral_h, 2) if t_umbral_h is not None else None,
            "volumen_bruto_ml": round(v_bruto, 1),
            "pulsos_s": pulsos,
        }
        contrato_diagnostico = diagnosticar(zona, etapa_obj, 0.5, res_ciclo)
        res_ciclo["diagnostico"] = contrato_diagnostico
        return res_ciclo

    # --- HERRAMIENTA 8: diagnosticar_operacion (Función 1 del Agente: Diagnóstico Operativo) ---
    def diagnosticar_operacion(
        self,
        pregunta_agricultor: str,
        zona: ZonaCultivo,
        humedad_actual: float,
        temperatura: float = 28.0,
        humedad_ambiente: float = 65.0,
        luminosidad: float = 15000.0,
        min_desde_riego: float = 120.0,
        calidad_sonda: str = "OK",
        diagnostico_previo: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Cruza la telemetría actual y el contrato diagnóstico con las reglas Markdown (Capa 2) y agronomía (Capa 1)
        para explicar en lenguaje natural por qué se activó, bloqueó o pospuso el riego.
        """
        balance = self.consultar_balance_fao56(
            zona=zona,
            humedad_actual=humedad_actual,
            temperatura=temperatura,
            humedad_ambiente=humedad_ambiente,
            luminosidad=luminosidad,
            min_desde_riego=min_desde_riego,
            calidad_sonda=calidad_sonda,
        )
        diag = diagnostico_previo or balance["diagnostico"]
        decision_n2 = diag.get("decision_nivel2", "NO_REGAR")
        hallazgos = diag.get("hallazgos", [])

        # Buscar evidencia directa sobre la pregunta del usuario + reglas del sistema (Capa 2) + agronomía (Capa 1)
        frags_directos = self.buscar_conocimiento(
            f"{pregunta_agricultor} {zona.especie} FAO-56 Saxton Rawls",
            categoria=None,
        )
        query_sistema = (
            f"{pregunta_agricultor} reglas bloqueo activacion rele bomba {decision_n2} "
            f"{' '.join(hallazgos)} infiltracion Delta_min sonda unica"
        )
        frags_sistema = self.buscar_conocimiento(query_sistema, categoria="SISTEMA_REGLAS")
        frags_agro = self.buscar_conocimiento(
            f"{pregunta_agricultor} {zona.especie} suelo franco arenoso umbral humedad VPD temperatura infiltracion",
            categoria="ESTATICA_AGRONOMIA",
        )
        frags_seleccionados: List[Dict[str, Any]] = []
        vistos_ids = set()
        for f in (frags_directos[:2] + frags_sistema[:2] + frags_agro[:2]):
            fid = f.get("fragmento_id")
            if fid and fid not in vistos_ids:
                vistos_ids.add(fid)
                frags_seleccionados.append(f)
            if len(frags_seleccionados) >= 4:
                break
        ids_citados = [f["fragmento_id"] for f in frags_seleccionados]

        # Construir explicación determinista fundamentada en telemetría + reglas + respuesta directa a la consulta
        razones: List[str] = []
        p_low = pregunta_agricultor.lower()

        if any(k in p_low for k in ("arquitectura", "patron", "patrón", "patrones", "estructura", "proyecto", "capas", "diseño", "solid", "completo", "calidad")):
            razones.append(
                "Arquitectura Ciberfísica Hexagonal de 4 Capas (core, infrastructure, intelligence, presentation) bajo principios SOLID: "
                "(1) Patrón Strategy (EstrategiaRiego: UmbralFijo, ProgramadaHorario, PredictivaRAG intercambiables en caliente); "
                "(2) Patrón State / FSM (ControladorRiego con 10 estados formales y parada de emergencia E-Stop); "
                "(3) Patrón Repository & Adapter (RepositorioOperativo y RepositorioConocimiento en SQLite WAL + VectorStoreAdapter); "
                "(4) Patrón Observer / Bridge Asíncrono (TelemetriaSignalBridge Qt sin bloqueo de GUI); "
                "(5) Guardrail Determinista Cuádruple + Gobernanza HITL + Circuit-Breaker FinOps."
            )

        if any(k in p_low for k in ("cada cuanto", "cada cuánto", "cuando", "cuándo", "cuanta agua", "cuánta agua", "dosis", "frecuencia", "volumen")):
            t_umb = balance.get("t_umbral_h")
            freq_str = (
                f"Riego inmediato requerido (θ={humedad_actual:.1f}% <= Hc={zona.theta_umbral_pct:.1f}%)"
                if humedad_actual <= zona.theta_umbral_pct
                else f"Próximo riego estimado en {t_umb:.1f} h ({t_umb*60:.0f} min) según la tasa de secado actual ({balance['tasa_media']:.2f} %/h)"
                if t_umb is not None
                else f"Suelo en banda óptima (+{humedad_actual - zona.theta_umbral_pct:.1f}% sobre Hc)"
            )
            razones.append(
                f"Prescripción de Riego Certificada: {freq_str}. "
                f"Lámina de reposición Dr = {balance['dr_mm']:.2f} mm equivalente a un volumen bruto de {balance['volumen_bruto_ml']:.1f} mL, "
                f"aplicado en {len(balance['pulsos_s'])} pulso(s) fraccionados de {balance['pulsos_s']} s con pausa Δmin = {zona.delta_min_min:.0f} min "
                f"para no superar la infiltración básica Ib = {zona.ib_mm_h:.0f} mm/h."
            )

        if min_desde_riego < zona.delta_min_min:
            razones.append(
                f"La bomba se encuentra en bloqueo temporal por Espera de Infiltración (ESPERAR_INFILTRACION): "
                f"han transcurrido {min_desde_riego:.1f} min desde el último riego, menos que el intervalo mínimo "
                f"de seguridad Δmin = {zona.delta_min_min:.1f} min exigido por la velocidad de "
                f"infiltración básica del suelo franco-arenoso (Ib = {zona.ib_mm_h:.1f} mm/h)."
            )
        if "SONDA_SOSPECHOSA" in hallazgos or calidad_sonda == "ADVERTENCIA":
            razones.append(
                "El detector de confiabilidad instrumental (calidad_sonda_unica, Ecuación F30) marcó "
                "SONDA_SOSPECHOSA (salto abrupto o falta de respuesta post-riego), por lo que el riego autónomo "
                "directo se bloquea y pasa a modo Human-In-The-Loop (HITL) para evitar inundación."
            )
        if humedad_actual >= zona.lim_muy_bueno_pct:
            razones.append(
                f"La humedad volumétrica actual (θ = {humedad_actual:.1f}%) se encuentra en estado "
                f"{balance['estado_suelo']} (por encima del límite óptimo superior {zona.lim_muy_bueno_pct:.1f}%), "
                f"por lo que el Guardrail Determinista #4 bloquea cualquier pulso adicional."
            )
        if "VPD_ALTO" in hallazgos or "TEMPERATURA_ALERTA" in hallazgos or "TEMPERATURA_CRITICA" in hallazgos:
            razones.append(
                f"Se detecta estrés microclimático activo ({', '.join(hallazgos)}) con VPD = {balance['vpd']:.2f} kPa "
                f"y T = {temperatura:.1f} °C. "
                + (
                    "Como el suelo está en la banda preventiva BUENO, la compuerta invoca_nivel3=True habilita "
                    "evaluar un pulso preventivo fraccionado."
                    if diag.get("invoca_nivel3")
                    else ""
                )
            )
        if not razones:
            if decision_n2 == "REGAR":
                razones.append(
                    f"La humedad actual (θ = {humedad_actual:.1f}%) cayó al umbral crítico o por debajo de él "
                    f"(θ_umbral = {zona.theta_umbral_pct:.1f}%, agotamiento Dr = {balance['dr_mm']:.2f} mm >= RAW = {zona.raw_mm:.2f} mm) "
                    f"y se cumplió el descanso hidráulico Δmin, habilitando el riego por déficit."
                )
            else:
                razones.append(
                    f"El cultivo {zona.especie} opera en régimen nominal (estado_suelo={balance['estado_suelo']}, "
                    f"θ={humedad_actual:.1f}%, T={temperatura:.1f}°C, HR={humedad_ambiente:.0f}%, VPD={balance['vpd']:.2f} kPa, "
                    f"decision_nivel2={decision_n2})."
                )

        # Incorporar síntesis del fragmento más relevante recuperado del corpus RAG para responder directamente la consulta
        sintesis_rag = ""
        if frags_seleccionados:
            top_f = frags_seleccionados[0]
            extracto = str(top_f.get("contenido", "")).replace("\n", " ").replace("#", "").replace("*", "").replace("`", "").strip()
            if len(extracto) > 220:
                extracto = extracto[:217].rsplit(" ", 1)[0] + "..."
            sintesis_rag = f" | Fundamento RAG ({top_f.get('titulo', 'Corpus FAO-56')}): «{extracto}»"

        explicacion = (
            f"Diagnóstico Operativo ({zona.zona_id} - {zona.especie}, Etapa {diag.get('etapa')}): "
            + " ".join(razones)
            + f" | Balance Hídrico Actual: TAW = {balance['taw_mm']:.1f} mm, "
            f"RAW = {balance['raw_mm']:.1f} mm, Dr = {balance['dr_mm']:.2f} mm, "
            f"ETc = {balance['etc']:.2f} mm/día"
            + sintesis_rag
        )
        return {
            "pregunta": pregunta_agricultor,
            "explicacion": explicacion,
            "decision_nivel2": decision_n2,
            "invoca_nivel3": diag.get("invoca_nivel3", False),
            "hallazgos": hallazgos,
            "balance_fao56": balance,
            "fragmentos_citados": ids_citados,
            "fragmentos_detalle": frags_seleccionados,
        }

    # --- HERRAMIENTA 9: auditar_calculo_riego (Función 2 del Agente: Auditoría de Fórmulas) ---
    def auditar_calculo_riego(
        self,
        zona: ZonaCultivo,
        humedad_actual: float,
        duracion_segundos: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Audita paso a paso los cálculos matemáticos (TAW, RAW, Dr, Volumen y Fraccionamiento por Ib)
        recuperando y citando la evidencia de Saxton & Rawls (2006) y FAO-56.
        """
        frags_agro = self.buscar_conocimiento(
            "Saxton Rawls 2006 suelo franco arenoso TAW RAW capacidad de campo infiltracion basica FAO-56",
            categoria="ESTATICA_AGRONOMIA",
        )
        frags_reglas = self.buscar_conocimiento(
            "ecuaciones F03 F04 F05 F07 F28 F29 volumen bruto fraccionamiento pulsos cebado t0",
            categoria="SISTEMA_REGLAS",
        )
        frags_seleccionados = frags_agro[:2] + frags_reglas[:2]
        ids_citados = [f["fragmento_id"] for f in frags_seleccionados]

        taw_mm = zona.taw_mm
        raw_mm = zona.raw_mm
        umbral_pct = zona.theta_umbral_pct
        dr_mm = zona.dr_mm(humedad_actual)
        vol_neto_ml = zona.volumen_neto_ml(dr_mm)
        vol_bruto_ml = zona.volumen_ml(dr_mm)
        duracion_calc, vol_dosis_opt = zona.calcular_dosis_optima(humedad_actual)
        dur_final = duracion_segundos if (duracion_segundos is not None and duracion_segundos > 0) else duracion_calc
        pulsos_s = pulsos_con_arranque(zona, vol_bruto_ml if vol_bruto_ml > 0 else vol_dosis_opt, zona.q_ml_s, 1.5)

        desglose = {
            "F03_TAW_mm": {
                "formula": "1000 * (theta_fc - theta_wp) * Zr",
                "sustitucion": f"1000 * ({zona.theta_fc:.2f} - {zona.theta_wp:.2f}) * {zona.zr_m:.2f} m",
                "resultado_mm": round(taw_mm, 2),
                "referencia": "FAO-56 Ec. 82 / Saxton & Rawls (2006) Suelo Franco-Arenoso",
            },
            "F04_RAW_mm": {
                "formula": "p * TAW",
                "sustitucion": f"{zona.p:.2f} * {taw_mm:.2f} mm",
                "resultado_mm": round(raw_mm, 2),
                "referencia": "FAO-56 Ec. 83",
            },
            "F05_theta_umbral_pct": {
                "formula": "(theta_fc - p * (theta_fc - theta_wp)) * 100",
                "sustitucion": f"({zona.theta_fc:.2f} - {zona.p:.2f} * ({zona.theta_fc:.2f} - {zona.theta_wp:.2f})) * 100",
                "resultado_pct": round(umbral_pct, 2),
                "referencia": "Balance Volumétrico Zona Radicular",
            },
            "F07_agotamiento_Dr_mm": {
                "formula": "max(0, 1000 * (theta_fc - theta_actual) * Zr)",
                "sustitucion": f"1000 * ({zona.theta_fc:.2f} - {humedad_actual / 100.0:.4f}) * {zona.zr_m:.2f} m",
                "resultado_mm": round(dr_mm, 3),
            },
            "F28_volumen_bruto_ml": {
                "formula": "(Dr_mm * Area_m2 * 1000) / eta",
                "sustitucion": f"({dr_mm:.2f} mm * {zona.area_m2:.2f} m² * 1000) / {zona.eta:.2f}",
                "volumen_neto_ml": round(vol_neto_ml, 1),
                "volumen_bruto_ml": round(vol_bruto_ml, 1),
                "volumen_dosis_acotada_ml": round(vol_dosis_opt, 1),
            },
            "F29_fraccionamiento_infiltracion": {
                "velocidad_infiltracion_basica_ib_mm_h": zona.ib_mm_h,
                "intervalo_descanso_delta_min": zona.delta_min_min,
                "duracion_primer_pulso_s": dur_final,
                "tren_pulsos_con_cebado_s": pulsos_s,
            },
        }

        resumen_markdown = (
            f"Auditoría Matemática de Riego ({zona.zona_id} — {zona.especie})\n"
            f"1. Agua Total Disponible (F03): TAW = {taw_mm:.1f} mm [1000 · ({zona.theta_fc:.2f} - {zona.theta_wp:.2f}) · {zona.zr_m:.2f} m].\n"
            f"2. Agua Fácilmente Aprovechable (F04): RAW = {raw_mm:.1f} mm [{zona.p:.2f} · {taw_mm:.1f} mm] (θ_umbral = {umbral_pct:.1f}%, F05).\n"
            f"3. Agotamiento Actual (F07): Con θ = {humedad_actual:.1f}%, Dr = {dr_mm:.2f} mm.\n"
            f"4. Dosificación y Fraccionamiento (F28/F32): Volumen bruto = {vol_bruto_ml:.1f} mL "
            f"(dosis acotada {vol_dosis_opt:.1f} mL, {dur_final} s), fraccionado en {len(pulsos_s)} pulso(s) {pulsos_s} "
            f"respetando Ib = {zona.ib_mm_h:.1f} mm/h (Saxton & Rawls, 2006)."
        )

        return {
            "zona_id": zona.zona_id,
            "humedad_evaluada_pct": humedad_actual,
            "desglose_formulas": desglose,
            "resumen_markdown": resumen_markdown,
            "fragmentos_citados": ids_citados,
            "fragmentos_detalle": frags_seleccionados,
        }
