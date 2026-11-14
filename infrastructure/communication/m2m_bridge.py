"""Puente M2M (M2MBridge) que conecta las capas de comunicación, persistencia y control.
Orquesta MQTT, contingencia Serial, Watchdog, persistencia en SQLite y buffer local.
"""
import logging
import threading
import time
from typing import Dict, Optional

from core.models import EventoRiego, LecturaSensor
from core.services import FiltroEdafolico
from core.state_machine import ControladorRiego, EstadoSistema
from infrastructure.persistence import LocalBuffer, RepositorioOperativo
from .mqtt_client import MqttCommunicationManager
from .serial_client import SerialCommunicationManager

logger = logging.getLogger("M2MBridge")


class M2MBridge:
    """Orquestador integral del flujo de datos M2M (Pipeline de la Sección 10.1)."""

    def __init__(
        self,
        controlador: ControladorRiego,
        repositorio: RepositorioOperativo,
        local_buffer: Optional[LocalBuffer] = None,
        broker_host: str = "localhost",
        broker_port: int = 1883,
        serial_port: str = "COM3",
        telemetry_timeout_seconds: float = 30.0,
        filtro_edafolico: Optional[FiltroEdafolico] = None,
        habilitar_filtrado: bool = True
    ):
        self.controlador = controlador
        self.repositorio = repositorio
        self.buffer = local_buffer or LocalBuffer()
        self._ultimo_estado_telemetria: Dict[str, dict] = {}
        self.habilitar_filtrado = habilitar_filtrado
        self.filtro_edafolico = (
            filtro_edafolico
            or getattr(controlador, "filtro_edafolico", None)
            or FiltroEdafolico()
        )
        self._ultima_temperatura: float = 25.0

        # Conectar persistencia automática de eventos de riego si no está definida
        if self.controlador.on_evento_riego is None:
            self.controlador.on_evento_riego = self._handle_evento_riego

        # 1. Configurar cliente MQTT
        self.mqtt_manager = MqttCommunicationManager(
            broker_host=broker_host,
            broker_port=broker_port,
            telemetry_timeout_seconds=telemetry_timeout_seconds,
            on_lectura_valida=self._handle_lectura_entrante,
            on_watchdog_timeout=self._handle_watchdog_timeout
        )

        # 2. Configurar cliente Serial de contingencia
        self.serial_manager = SerialCommunicationManager(
            port=serial_port,
            on_lectura_valida=self._handle_lectura_entrante
        )

        # Conectar el comando del actuador físico al puente M2M
        if self.controlador.actuador:
            self.controlador.actuador.comando_callback = self._despachar_comando_a_hardware

        # Bucle periódico de flush del buffer
        self._running = False
        self._flush_thread: Optional[threading.Thread] = None

    def start(self):
        """Inicia el puente M2M y todos sus adaptadores."""
        self._running = True
        self.mqtt_manager.start()

        # Iniciar hilo de sincronización diferida del buffer
        self._flush_thread = threading.Thread(target=self._buffer_flush_loop, daemon=True, name="M2M-BufferFlush")
        self._flush_thread.start()
        logger.info("M2MBridge iniciado exitosamente.")

    def stop(self):
        """Detiene el puente y cierra enlaces."""
        self._running = False
        self.mqtt_manager.stop()
        self.serial_manager.stop()
        logger.info("M2MBridge detenido.")

    def _handle_lectura_entrante(self, lectura: LecturaSensor, zona_id: str):
        """Paso 5, 6 y 7 de la Sección 10.1: Persistencia y evaluación lógica con filtrado digital."""
        valor_original = lectura.valor
        fue_outlier = False

        if lectura.tipo_variable == "temperatura":
            self._ultima_temperatura = float(lectura.valor)

        if self.habilitar_filtrado and lectura.tipo_variable == "humedad_suelo" and self.filtro_edafolico:
            bomba_activa = (
                self.controlador.actuador.estado_actual
                if self.controlador and self.controlador.actuador
                else False
            )
            hum_filtrada, fue_outlier = self.filtro_edafolico.filtrar_lectura(
                humedad_raw=lectura.valor,
                temperatura_c=self._ultima_temperatura,
                bomba_activa=bomba_activa
            )
            if fue_outlier:
                logger.warning(
                    f"[M2MBridge] Outlier de humedad detectado en zona {zona_id}: "
                    f"{valor_original}% -> Corregido a {hum_filtrada}%"
                )
            lectura_a_guardar = LecturaSensor(
                sensor_id=lectura.sensor_id,
                tipo_variable=lectura.tipo_variable,
                valor=hum_filtrada,
                unidad_medida=lectura.unidad_medida,
                id=lectura.id,
                fecha_hora=lectura.fecha_hora,
            )
        else:
            lectura_a_guardar = lectura

        # 1. Intentar persistencia en SQLite operativa.db (Paso 5)
        try:
            self.repositorio.guardar_lectura(lectura_a_guardar, zona_id=zona_id)
        except Exception as e:
            logger.error(f"Fallo de SQLite al guardar lectura ({e}). Encolando en buffer local.")
            self.buffer.encolar_lectura(lectura_a_guardar, zona_id=zona_id)
            if hasattr(self.controlador, "registrar_fallo_persistencia"):
                try:
                    self.controlador.registrar_fallo_persistencia(str(e))
                except Exception:
                    pass

        # 2. Reenviar al ControladorRiego (Paso 7: Decisión y FSM)
        telemetria_dict = {
            "zona_id": zona_id,
            "sensor_id": lectura_a_guardar.sensor_id,
            lectura_a_guardar.tipo_variable: lectura_a_guardar.valor,
            "temperatura": self._ultima_temperatura
        }
        if lectura.tipo_variable == "humedad_suelo":
            telemetria_dict["humedad_suelo_raw"] = valor_original
            telemetria_dict["humedad_suelo_filtrada"] = lectura_a_guardar.valor
            telemetria_dict["fue_outlier"] = fue_outlier

        estado_zona = self._ultimo_estado_telemetria.setdefault(zona_id, {"zona_id": zona_id})
        estado_zona.update(telemetria_dict)

        # Solo disparar la máquina de estados cuando exista una medición real de humedad de suelo en la zona
        if "humedad_suelo" in estado_zona:
            self.controlador.recibir_telemetria(dict(estado_zona))

    def _handle_evento_riego(self, evento: EventoRiego):
        """Persiste el evento generado por el Controlador en la base operativa o encolado."""
        try:
            self.repositorio.guardar_evento(evento)
            logger.info(f"[M2MBridge] Evento de riego persistido en SQLite: {evento.to_dict()}")
        except Exception as e:
            logger.error(f"[M2MBridge] Fallo persistiendo evento ({e}). Encolando en buffer local.")
            self.buffer.encolar_evento(evento)
            if hasattr(self.controlador, "registrar_fallo_persistencia"):
                try:
                    self.controlador.registrar_fallo_persistencia(str(e))
                except Exception:
                    pass

    def _handle_watchdog_timeout(self):
        """Maneja la contingencia ante pérdida prolongada de telemetría."""
        logger.warning("Watchdog M2M disparado: notificando al controlador.")
        self.controlador.registrar_fallo_telemetria()

        # Si entra en Modo Degradado, intentar activar contingencia Serial si no está ya activa
        if self.controlador.estado == EstadoSistema.MODO_DEGRADADO:
            if not self.serial_manager._running:
                logger.info("Intentando levantar enlace Serial de contingencia...")
                self.serial_manager.start()

    def _despachar_comando_a_hardware(self, comando: str, duracion: int) -> bool:
        """Envía el comando físico hacia el ESP32, priorizando MQTT y recurriendo a Serial."""
        zona_id = self.controlador.zona.zona_id

        # Prioridad 1: Canal MQTT
        if self.mqtt_manager.esta_conectado():
            enviado = self.mqtt_manager.publicar_comando(zona_id, comando, duracion)
            if enviado:
                return True

        # Prioridad 2: Fallback Serial
        if self.serial_manager._running:
            return self.serial_manager.enviar_comando(comando, duracion)

        logger.warning(f"No hay canales de comunicación M2M activos para despachar {comando}. Simulando éxito local.")
        return True

    def _buffer_flush_loop(self):
        """Hilo de fondo que vacía periódicamente el buffer local cuando SQLite reacciona."""
        while self._running:
            time.sleep(10.0)
            if self.buffer.contar_pendientes() > 0:
                self.buffer.sincronizar_con_repositorio(self.repositorio)
