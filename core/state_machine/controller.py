"""Controlador de Riego y Orquestador de la Máquina de Estados Finita (FSM).
Implementa las transiciones completas del Diagrama de Estados UML, el pipeline agrometeorológico
(D1..D20 / F01..F34), el bloqueo determinista por saturación y el contrato de datos para el LLM.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional, Sequence, Tuple
from uuid import UUID

from core.models import Actuador, EventoRiego, LecturaSensor, SensorHumedadSuelo, SensorLuz, SensorTemperatura, ZonaCultivo
from core.services.etapas import diagnosticar, obtener_etapa, tasa_esperada_pct_h
from core.services.hardware import (
    calidad_sonda_unica,
    corregir_aht21,
    lectura_suelo_permitida,
    pulsos_con_arranque,
)
from core.services.monitoreo import procesar_ciclo
from core.strategies import ContextoEvaluacion, DecisionRiego, EstrategiaRiego, EstrategiaUmbralFija
from .states import (
    EmergencyStopActiveError,
    EstadoSistema,
    IrrigationDomainError,
    SubestadoAutomatico,
    SubestadoManual,
)

logger = logging.getLogger("ControladorRiego")


class ControladorRiego:
    """Núcleo de control ciberfísico para la gestión del riego bajo cubierta."""

    def __init__(
        self,
        zona_cultivo: Optional[ZonaCultivo] = None,
        estrategia_inicial: Optional[EstrategiaRiego] = None,
        actuador: Optional[Actuador] = None,
        on_estado_changed: Optional[Callable[[EstadoSistema, str], None]] = None,
        on_evento_riego: Optional[Callable[[EventoRiego], None]] = None,
        zona: Optional[ZonaCultivo] = None,
        estrategia: Optional[EstrategiaRiego] = None,
        repositorio: Optional[Any] = None,
        filtro_edafolico: Optional[Any] = None,
        habilitar_filtro: bool = False,
        on_solicitud_hitl: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.zona = zona_cultivo or zona
        if not self.zona:
            raise ValueError("Debe especificarse una ZonaCultivo para el ControladorRiego.")
        self.actuador = actuador or Actuador(limite_seguridad_segundos=self.zona.t_max)
        self.estrategia_activa: EstrategiaRiego = (
            estrategia_inicial or estrategia or EstrategiaUmbralFija(
                umbral_minimo=self.zona.hc,
                duracion_segundos=self.zona.t_min,
                volumen_ml_estimado=self.zona.calcular_volumen(self.zona.t_min)
            )
        )
        self.on_estado_changed = on_estado_changed
        self.on_evento_riego = on_evento_riego
        self.on_solicitud_hitl = on_solicitud_hitl
        self.repositorio = repositorio
        self.habilitar_filtro = habilitar_filtro or (filtro_edafolico is not None)
        self.filtro_edafolico = filtro_edafolico
        self.ultimo_temp: float = 25.0
        self.ultimo_hum_suelo_raw: Optional[float] = None
        self.ultimo_hum_suelo_filtrada: Optional[float] = None

        # Estados de la FSM
        self.estado: EstadoSistema = EstadoSistema.INICIALIZANDO
        self.subestado_auto: SubestadoAutomatico = SubestadoAutomatico.MONITOREANDO
        self.subestado_manual: SubestadoManual = SubestadoManual.ESPERANDO_COMANDO

        self.modo_manual: bool = False
        self.estado_riego: bool = False
        self.motivo_emergencia: str = ""

        # Gestión de resiliencia y último paquete de diagnóstico
        self.reintentos_telemetria: int = 0
        self.max_reintentos_telemetria: int = 3
        self.tasa_desecacion_actual: Optional[float] = None
        self.ultimo_resultado_ciclo: Optional[Dict[str, Any]] = None
        self.ultimo_diagnostico: Optional[Dict[str, Any]] = None

    def _cambiar_estado(self, nuevo_estado: EstadoSistema, detalle: str = ""):
        """Efectúa una transición de estado y notifica a los observadores (HMI/Logs)."""
        if self.estado != nuevo_estado:
            logger.info(f"FSM Transición: {self.estado.name} -> {nuevo_estado.name} ({detalle})")
            self.estado = nuevo_estado
            if self.on_estado_changed:
                try:
                    self.on_estado_changed(nuevo_estado, detalle)
                except Exception as e:
                    logger.error(f"Error en callback on_estado_changed: {e}")

    def iniciar_sistema(self) -> bool:
        """Inicializa los subsistemas y conmuta al modo operativo correspondiente."""
        logger.info("Inicializando Controlador de Riego...")
        if not self.zona:
            self._cambiar_estado(EstadoSistema.FALLO_ACTUADOR, "Zona no configurada")
            return False

        if self.modo_manual:
            self._cambiar_estado(EstadoSistema.MODO_MANUAL, "Arranque en modo manual")
            self.subestado_manual = SubestadoManual.ESPERANDO_COMANDO
        else:
            self._cambiar_estado(EstadoSistema.MODO_AUTOMATICO, "Arranque en modo automático")
            self.subestado_auto = SubestadoAutomatico.MONITOREANDO

        return True

    def alternar_modo(self, modo_manual: bool):
        """Conmuta entre Modo Automático y Modo Manual."""
        if self.estado == EstadoSistema.PARADA_EMERGENCIA:
            raise EmergencyStopActiveError("No se puede alternar el modo mientras el sistema esté en Parada de Emergencia.")

        self.modo_manual = modo_manual
        if modo_manual:
            self._cambiar_estado(EstadoSistema.MODO_MANUAL, "Operador activó Modo Manual")
            self.subestado_manual = SubestadoManual.ESPERANDO_COMANDO
        else:
            if self.estado_riego:
                self.detener_riego_manual()
            self._cambiar_estado(EstadoSistema.MODO_AUTOMATICO, "Operador activó Modo Automático")
            self.subestado_auto = SubestadoAutomatico.MONITOREANDO

    def establecer_estrategia(self, estrategia: EstrategiaRiego):
        """Aplica el patrón Strategy cambiando dinámicamente el algoritmo de decisión."""
        logger.info(f"Cambiando estrategia de riego a: {estrategia.tipo}")
        self.estrategia_activa = estrategia

    def evaluar_ciclo_agrometeorologico(
        self,
        r1: float,
        r2: Optional[float] = None,
        coef_cal: Tuple[float, float] = (-0.054054054, 172.972973),
        t_c: float = 28.0,
        hr: float = 70.0,
        lux: float = 20000.0,
        tmax24: Optional[float] = None,
        tmin24: Optional[float] = None,
        fecha: Optional[datetime] = None,
        min_desde_riego: Optional[float] = None,
        serie_h: Optional[Sequence[float]] = None,
        serie_theta: Optional[Sequence[float]] = None,
        r_hat: Optional[float] = None,
        offset_t: float = 0.0,
        bomba_activa: Optional[bool] = None,
        s_desde_apagado: float = 999.0,
        theta_prev: Optional[float] = None,
        riego_reciente: bool = False,
        hist_12h: Optional[Sequence[float]] = None,
        dr_bal: Optional[float] = None,
        q_medido: Optional[float] = None,
        t0_medido: float = 0.0,
        ens160: Optional[Dict[str, float]] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Ejecuta el pipeline completo D1..D20 integrando las mitigaciones de hardware (C01..C26)."""
        ts = fecha or datetime.now(timezone.utc)
        etapa = obtener_etapa(self.zona.especie, self.zona.etapa_fenologica)
        kc_actual = etapa.kc(self.zona.avance_etapa)

        # C26: Registro pasivo de ENS160 (eCO2, TVOC, AQI) sin entrar a ninguna fórmula
        if ens160 and self.repositorio is not None:
            unidades_ens = {"eco2": "ppm", "tvoc": "ppb", "aqi": "indice"}
            for var_name, val in ens160.items():
                k = var_name.lower().strip()
                if k in unidades_ens and val is not None:
                    self.repositorio.guardar_lectura(
                        LecturaSensor(
                            sensor_id=f"ENS160-{k.upper()}",
                            valor=float(val),
                            unidad_medida=unidades_ens[k],
                            tipo_variable=k,
                            fecha_hora=ts,
                        ),
                        zona_id=self.zona.zona_id,
                    )

        # Paso A (C15, C25): Guarda de ruido eléctrico del motor en el ADC
        activa_motor = self.actuador.estado_actual if bomba_activa is None else bomba_activa
        if not lectura_suelo_permitida(activa_motor, s_desde_apagado):
            res_bloqueado: Dict[str, Any] = {
                "permitida_suelo": False,
                "valida_suelo": False,
                "calidad": "INVALIDA",
                "estado_suelo": "SIN_DATO",
                "pulsos_s": [],
            }
            paquete_bloq = diagnosticar(self.zona, etapa, self.zona.avance_etapa, res_bloqueado)
            self.ultimo_resultado_ciclo = res_bloqueado
            self.ultimo_diagnostico = paquete_bloq
            return res_bloqueado, paquete_bloq

        # Paso B (C03, C11, C25): Corrección térmica AHT21 frente a autocalentamiento del ENS160
        t_real, hr_real, _ = corregir_aht21(t_c, hr, offset_t)

        if (tmax24 is None or tmin24 is None) and self.repositorio is not None:
            tmax_db, tmin_db, _ = self.repositorio.obtener_extremos_temperatura_24h(self.zona.zona_id, hasta=ts)
            tmax24 = tmax24 if tmax24 is not None else tmax_db
            tmin24 = tmin24 if tmin24 is not None else tmin_db
        tmax_val = tmax24 if tmax24 is not None else max(32.0, t_real)
        tmin_val = tmin24 if tmin24 is not None else min(25.0, t_real)

        if min_desde_riego is None:
            if self.repositorio is not None:
                min_desde_riego = self.repositorio.minutos_desde_ultimo_riego(self.zona.zona_id)
            else:
                _, min_desde_riego = self.zona.ha_pasado_intervalo_minimo(ts)

        if (serie_h is None or serie_theta is None) and self.repositorio is not None:
            sh, st = self.repositorio.obtener_serie_secado_6h(self.zona.zona_id, hasta=ts)
            if len(sh) >= 6:
                serie_h, serie_theta = sh, st

        # Paso C (C23, C25): Ejecución de procesar_ciclo
        res = procesar_ciclo(
            zona=self.zona,
            kc=kc_actual,
            r1=r1,
            r2=r2,
            coef_cal=coef_cal,
            t_c=t_real,
            hr=hr_real,
            lux=lux,
            tmax24=tmax_val,
            tmin24=tmin_val,
            fecha=ts,
            min_desde_riego=min_desde_riego,
            serie_h=serie_h,
            serie_theta=serie_theta,
            k_cubierta=self.zona.k_cubierta,
            r_hat=r_hat,
        )
        res["permitida_suelo"] = True

        if "etc" in res:
            j = ts.timetuple().tm_yday
            h_fin = ts.hour + (ts.minute / 60.0)
            res["tasa_horaria_ventana"] = tasa_esperada_pct_h(
                res["etc"], self.zona.zr_m, h_fin - 6.0, h_fin, j
            )

        # Paso D (C16, C21, C25): Calidad de sonda única si r2 es None
        if r2 is None and res.get("valida_suelo", False):
            res["calidad"] = calidad_sonda_unica(
                theta=res["theta"],
                theta_prev=theta_prev,
                riego_reciente=riego_reciente,
                hist_12h=list(hist_12h) if hist_12h is not None else [],
                dr_med=res["dr_mm"],
                dr_bal=dr_bal,
                raw_mm=res["raw_mm"],
                etc_mm_dia=res["etc"],
            )

        paquete_diagnostico = diagnosticar(self.zona, etapa, self.zona.avance_etapa, res)

        # Paso E (C07, C09, C10, C25): Tiempos del actuador compensando retardo mecánico t0
        if res.get("valida_suelo", False):
            q_uso = float(q_medido) if q_medido is not None else self.zona.q_ml_s
            if t0_medido > 0.0 or q_medido is not None:
                res["pulsos_s"] = pulsos_con_arranque(
                    self.zona, res["volumen_bruto_ml"], q_uso, t0_medido
                )

        self.ultimo_resultado_ciclo = res
        self.ultimo_diagnostico = paquete_diagnostico
        return res, paquete_diagnostico

    def recibir_telemetria(self, telemetria: dict) -> Optional[DecisionRiego]:
        """Procesa un paquete de telemetría entrante desde la capa M2M."""
        if self.estado == EstadoSistema.PARADA_EMERGENCIA:
            logger.warning("Telemetría recibida pero rechazada: PARADA DE EMERGENCIA activa.")
            return None

        # Restaurar estado si se recupera la telemetría
        if self.estado in (EstadoSistema.FALLO_TELEMETRIA, EstadoSistema.MODO_DEGRADADO):
            self.reintentos_telemetria = 0
            nuevo = EstadoSistema.MODO_MANUAL if self.modo_manual else EstadoSistema.MODO_AUTOMATICO
            self._cambiar_estado(nuevo, "Señal M2M restablecida")

        if "temperatura" in telemetria:
            self.ultimo_temp = float(telemetria["temperatura"])

        if "humedad_suelo" not in telemetria and ("adc" in telemetria or "humedad_suelo_cruda" in telemetria):
            try:
                from config import settings
                from core.services.agro_formulas import adc_a_theta
                adc_val = float(telemetria.get("adc", telemetria.get("humedad_suelo_cruda", 2400.0)))
                hum_suelo_in = adc_a_theta(adc_val, settings.CALIB_R_SECO_RS, settings.CALIB_R_AGUA_RH)
                telemetria["humedad_suelo"] = hum_suelo_in
            except Exception:
                hum_suelo_in = 50.0
        else:
            hum_suelo_in = float(telemetria.get("humedad_suelo", 50.0))
        self.ultimo_hum_suelo_raw = hum_suelo_in

        # Filtrado digital si está habilitado y la lectura no viene previamente filtrada
        if self.habilitar_filtro and self.filtro_edafolico and "humedad_suelo_raw" not in telemetria and "humedad_suelo" in telemetria:
            hum_suelo, fue_outlier = self.filtro_edafolico.filtrar_lectura(
                humedad_raw=hum_suelo_in,
                temperatura_c=self.ultimo_temp,
                bomba_activa=self.estado_riego
            )
            self.ultimo_hum_suelo_filtrada = hum_suelo
            telemetria["humedad_suelo_raw"] = hum_suelo_in
            telemetria["humedad_suelo_filtrada"] = hum_suelo
            telemetria["fue_outlier"] = fue_outlier
        else:
            hum_suelo = hum_suelo_in
            self.ultimo_hum_suelo_filtrada = float(telemetria.get("humedad_suelo_filtrada", hum_suelo))

        temp = float(telemetria.get("temperatura", self.ultimo_temp))
        luz = float(telemetria.get("luminosidad", 0.5))
        hum_amb = float(telemetria.get("humedad_ambiente", 60.0))

        if self.modo_manual:
            return None

        # --- MODO AUTOMÁTICO ---
        self.subestado_auto = SubestadoAutomatico.EVALUANDO_ESTRATEGIA

        tasa_desecacion = telemetria.get("tasa_desecacion_estimada", self.tasa_desecacion_actual)
        if tasa_desecacion is None and self.repositorio is not None:
            try:
                from core.services.analysis_service import AnalisisHistorico
                tasa_desecacion = AnalisisHistorico(self.repositorio).calcular_tasa_desecacion_actual(
                    self.zona.zona_id
                )
                self.tasa_desecacion_actual = tasa_desecacion
            except Exception as e:
                logger.debug(f"No se pudo estimar tasa de desecación desde repositorio: {e}")

        diag_en_vivo = telemetria.get("diagnostico")
        if diag_en_vivo is None and (getattr(self.zona, "theta_fc", 1.0) <= 0.35 or self.zona.h_max <= 25.0):
            try:
                from core.services.agro_formulas import (
                    LAT_CARTAGENA,
                    calcular_tiempo_al_umbral_h,
                    et0_hargreaves,
                    etc_cultivo,
                    ra_mm,
                    tasa_secado_media_pct_h,
                    vpd_kpa,
                )
                lux_real = luz * 25000.0 if luz <= 1.5 else luz
                etapa_obj = obtener_etapa(self.zona.especie, self.zona.etapa_fenologica)
                kc_val = etapa_obj.kc(self.zona.avance_etapa)
                dr = self.zona.dr_mm(hum_suelo)
                taw = self.zona.taw_mm
                raw = self.zona.raw_mm
                ia = min(1.0, max(0.0, dr / taw)) if taw > 0 else 0.0
                vpd = vpd_kpa(temp, hum_amb)
                ahora_utc = datetime.now(timezone.utc)
                min_ultimo = (
                    self.repositorio.minutos_desde_ultimo_riego(self.zona.zona_id)
                    if self.repositorio
                    else 999999.0
                )
                ra = ra_mm(LAT_CARTAGENA, ahora_utc.timetuple().tm_yday)
                et0 = et0_hargreaves(max(temp, 30.0), min(temp - 6.0, 24.0), ra, self.zona.k_cubierta)
                etc = etc_cultivo(kc_val, et0)
                tasa_media = tasa_secado_media_pct_h(etc, self.zona.zr_m)
                t_umbral_h = calcular_tiempo_al_umbral_h(
                    hum_suelo, self.zona.theta_umbral_pct, tasa_desecacion or tasa_media
                )
                res_vivo = {
                    "valida_suelo": True,
                    "valida_aire": True,
                    "valida_luz": True,
                    "luz_saturada": lux_real >= 120000.0,
                    "calidad": str(telemetria.get("calidad", "OK")),
                    "theta": hum_suelo,
                    "dr_mm": dr,
                    "ia": ia,
                    "theta_umbral": self.zona.theta_umbral_pct,
                    "taw_mm": taw,
                    "raw_mm": raw,
                    "estado_suelo": self.zona.estado_suelo(hum_suelo),
                    "temp": temp,
                    "hr": hum_amb,
                    "lux": lux_real,
                    "vpd": vpd,
                    "et0": et0,
                    "etc": etc,
                    "kc": kc_val,
                    "t_umbral_h": t_umbral_h,
                    "min_desde_riego": float(min_ultimo),
                }
                diag_en_vivo = diagnosticar(self.zona, etapa_obj, self.zona.avance_etapa, res_vivo)
                self.ultimo_diagnostico = diag_en_vivo
            except Exception as e:
                logger.debug(f"No se pudo autocalcular diagnóstico determinista en vivo: {e}")

        contexto = ContextoEvaluacion(
            humedad_suelo=hum_suelo,
            temperatura=temp,
            luminosidad=luz,
            humedad_ambiente=hum_amb,
            hora_actual=datetime.now(timezone.utc),
            tasa_desecacion_estimada=tasa_desecacion,
            calidad_lectura=str(telemetria.get("calidad", "OK")),
            diagnostico=diag_en_vivo,
        )

        decision = self.estrategia_activa.evaluar(contexto)

        # Gobernanza Human-In-The-Loop (HITL): Si se requiere confirmación humana del operador
        if (
            getattr(decision, "modo_ejecucion", "AUTONOMO") == "REQUIERE_APROBACION_HUMANA"
            and getattr(decision, "ticket_hitl_id", None)
        ):
            logger.warning(
                f"[FSM] Decisión Nivel 3 en modo HITL retenida ({decision.ticket_hitl_id}): {decision.motivo}"
            )
            if self.on_solicitud_hitl:
                try:
                    self.on_solicitud_hitl({
                        "ticket_id": decision.ticket_hitl_id,
                        "motivo": decision.motivo,
                        "duracion_segundos": decision.duracion_segundos,
                        "volumen_ml": decision.volumen_ml,
                        "pulsos_fraccionados_s": list(getattr(decision, "pulsos_fraccionados_s", ())),
                        "fragmentos_citados": list(getattr(decision, "fragmentos_citados", ())),
                    })
                except Exception as e:
                    logger.error(f"Error notificando callback on_solicitud_hitl: {e}")

        if decision.requiere_riego:
            # Validación determinista con la zona (incluye bloqueo de saturación si aplica)
            valida, motivo_invalidez = self.zona.validar_propuesta_riego(
                decision.duracion_segundos,
                humedad_actual=hum_suelo if self.zona.hc <= self.zona.theta_sat_pct else None
            )
            if not valida:
                logger.warning(f"Propuesta de riego rechazada por validación determinista: {motivo_invalidez}")
                self.subestado_auto = SubestadoAutomatico.MONITOREANDO
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"Rechazado por guardrail: {motivo_invalidez}",
                    estrategia=decision.estrategia,
                    codigo_decision="BLOQUEO_SATURACION" if "saturación" in motivo_invalidez else "NO_REGAR",
                )

            if "PREDICTIVA" in decision.estrategia:
                self.subestado_auto = SubestadoAutomatico.RIEGO_PREDICTIVO
            else:
                self.subestado_auto = SubestadoAutomatico.RIEGO_CONVENCIONAL

            self._ejecutar_ciclo_automatico(decision)
        else:
            self.subestado_auto = SubestadoAutomatico.MONITOREANDO

        return decision

    def _ejecutar_ciclo_automatico(self, decision: DecisionRiego):
        """Ejecuta el accionamiento físico de la bomba en modo automático."""
        self.subestado_auto = SubestadoAutomatico.EJECUTANDO_RIEGO
        logger.info(f"Iniciando riego automático: {decision.duracion_segundos}s ({decision.motivo})")

        exito = self.actuador.activar(decision.duracion_segundos)
        if not exito:
            logger.error("La bomba no respondió al comando de activación.")
            self._cambiar_estado(EstadoSistema.FALLO_ACTUADOR, "Fallo al accionar bomba")
            self.activar_parada_emergencia("Fallo electromecánico del actuador de riego.")
            return

        self.estado_riego = True
        self.zona.registrar_riego()

        volumen_real = self.zona.calcular_volumen(decision.duracion_segundos)

        self.subestado_auto = SubestadoAutomatico.REGISTRANDO_EVENTO
        evento = EventoRiego(
            zona_id=self.zona.zona_id,
            duracion_segundos=decision.duracion_segundos,
            volumen_ml=volumen_real,
            origen=f"AUTO_{decision.estrategia}",
            exitoso=True,
            motivo=decision.motivo
        )

        if self.on_evento_riego:
            try:
                self.on_evento_riego(evento)
            except Exception as e:
                logger.error(f"Error al persistir evento de riego: {e}. Activando buffer de persistencia.")
                self._cambiar_estado(EstadoSistema.FALLO_PERSISTENCIA, str(e))

        self.estado_riego = False
        self.actuador.estado_actual = False
        self.subestado_auto = SubestadoAutomatico.MONITOREANDO

    def ejecutar_ciclo_riego_manual(self, duracion_segundos: int) -> bool:
        """Activa manualmente el actuador de riego respetando límites de seguridad."""
        if self.estado == EstadoSistema.PARADA_EMERGENCIA:
            raise EmergencyStopActiveError("No se puede regar manualmente con Parada de Emergencia activa.")

        if not self.modo_manual:
            raise IrrigationDomainError("Debe conmutar a Modo Manual antes de forzar el riego.")

        duracion_efectiva = min(duracion_segundos, self.zona.t_max)
        self.subestado_manual = SubestadoManual.RIEGO_MANUAL_ACTIVO
        exito = self.actuador.activar(duracion_efectiva)
        if not exito:
            self.activar_parada_emergencia("Actuador no respondió en ciclo manual.")
            return False

        self.estado_riego = True
        self.zona.registrar_riego()

        volumen = self.zona.calcular_volumen(duracion_efectiva)
        evento = EventoRiego(
            zona_id=self.zona.zona_id,
            duracion_segundos=duracion_efectiva,
            volumen_ml=volumen,
            origen="MANUAL",
            exitoso=True,
            motivo="Riego activado manualmente por el operador."
        )

        if self.on_evento_riego:
            try:
                self.on_evento_riego(evento)
            except Exception as e:
                logger.error(f"Fallo al registrar evento manual: {e}")

        return True

    def detener_riego_manual(self) -> bool:
        """Detiene de inmediato el riego manual."""
        exito = self.actuador.desactivar()
        self.estado_riego = False
        if self.modo_manual:
            self.subestado_manual = SubestadoManual.ESPERANDO_COMANDO
        return exito

    def activar_parada_emergencia(self, motivo: str):
        """Detiene todo accionamiento de emergencia y bloquea el sistema."""
        logger.critical(f"¡PARADA DE EMERGENCIA ACTIVADA! Motivo: {motivo}")
        self.motivo_emergencia = motivo
        self.actuador.desactivar()
        self.estado_riego = False
        self._cambiar_estado(EstadoSistema.PARADA_EMERGENCIA, motivo)

    def resetear_parada_emergencia(self):
        """Permite al operador restablecer la operación tras subsanar la contingencia."""
        logger.info("Reseteando Parada de Emergencia por intervención del operador...")
        self.motivo_emergencia = ""
        self.iniciar_sistema()

    def registrar_fallo_telemetria(self):
        """Registra la falta de mensajes M2M y conmuta a Modo Degradado si se superan los reintentos."""
        self.reintentos_telemetria += 1
        logger.warning(f"Fallo de telemetría detectado ({self.reintentos_telemetria}/{self.max_reintentos_telemetria}).")

        if self.reintentos_telemetria >= self.max_reintentos_telemetria:
            self._cambiar_estado(EstadoSistema.MODO_DEGRADADO, "Reintentos de telemetría agotados. Modo degradado activo.")
        else:
            self._cambiar_estado(EstadoSistema.FALLO_TELEMETRIA, f"Pérdida de señal {self.reintentos_telemetria}")

    def obtener_estado_completo(self) -> dict:
        """Retorna un resumen estructurado del estado actual del sistema para la HMI/API."""
        return {
            "estado_general": self.estado.name,
            "modo_manual": self.modo_manual,
            "estado_riego": self.estado_riego,
            "subestado_auto": self.subestado_auto.name if not self.modo_manual else None,
            "subestado_manual": self.subestado_manual.name if self.modo_manual else None,
            "estrategia_activa": self.estrategia_activa.tipo,
            "motivo_emergencia": self.motivo_emergencia,
            "bomba_activa": self.actuador.estado_actual,
            "ultimo_diagnostico": self.ultimo_diagnostico,
        }
