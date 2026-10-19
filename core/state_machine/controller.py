"""Controlador de Riego y Orquestador de la Máquina de Estados Finita (FSM).
Implementa las transiciones completas del Diagrama de Estados UML y las validaciones deterministas.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from uuid import UUID

from core.models import Actuador, EventoRiego, SensorHumedadSuelo, SensorLuz, SensorTemperatura, ZonaCultivo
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
        habilitar_filtro: bool = False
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

        # Gestión de resiliencia
        self.reintentos_telemetria: int = 0
        self.max_reintentos_telemetria: int = 3
        self.tasa_desecacion_actual: Optional[float] = None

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

        contexto = ContextoEvaluacion(
            humedad_suelo=hum_suelo,
            temperatura=temp,
            luminosidad=luz,
            humedad_ambiente=hum_amb,
            hora_actual=datetime.now(timezone.utc),
            tasa_desecacion_estimada=self.tasa_desecacion_actual
        )

        decision = self.estrategia_activa.evaluar(contexto)

        if decision.requiere_riego:
            # Validación determinista con la zona (Sección 11.5)
            valida, motivo_invalidez = self.zona.validar_propuesta_riego(decision.duracion_segundos)
            if not valida:
                logger.warning(f"Propuesta de riego rechazada por validación determinista: {motivo_invalidez}")
                self.subestado_auto = SubestadoAutomatico.MONITOREANDO
                return DecisionRiego(
                    requiere_riego=False,
                    motivo=f"Rechazado por guardrail: {motivo_invalidez}",
                    estrategia=decision.estrategia
                )

            # Distinguir subestado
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

        # Calcular volumen mediante Ecuación (2) V = Q * t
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
        self.subestado_auto = SubestadoAutomatico.MONITOREANDO

    def ejecutar_ciclo_riego_manual(self, duracion_segundos: int) -> bool:
        """Activa manualmente el actuador de riego respetando límites de seguridad."""
        if self.estado == EstadoSistema.PARADA_EMERGENCIA:
            raise EmergencyStopActiveError("No se puede regar manualmente con Parada de Emergencia activa.")

        if not self.modo_manual:
            raise IrrigationDomainError("Debe conmutar a Modo Manual antes de forzar el riego.")

        # Limitar por duraciones de la zona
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
            "bomba_activa": self.actuador.estado_actual
        }
