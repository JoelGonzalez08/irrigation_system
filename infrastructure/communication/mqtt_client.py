"""Cliente MQTT robusto basado en paho-mqtt v2 con sellado temporal, validación y watchdog.
Conforme al pipeline de datos de la Sección 10.1 y Tabla 2.
"""
import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional
from uuid import uuid4

import paho.mqtt.client as mqtt

from core.models import LecturaSensor
from .message_schemas import ComandoM2MSchema, TelemetriaAgrupadaSchema, TelemetriaCompactaSchema

logger = logging.getLogger("MQTTClient")


class MqttCommunicationManager:
    """Gestiona la suscripción a telemetría MQTT y el despacho de comandos de control hacia el ESP32."""

    def __init__(
        self,
        broker_host: str = "localhost",
        broker_port: int = 1883,
        topics_subscripcion: Optional[List[str]] = None,
        telemetry_timeout_seconds: float = 30.0,
        on_lectura_valida: Optional[Callable[[LecturaSensor, str], None]] = None,
        on_watchdog_timeout: Optional[Callable[[], None]] = None
    ):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.topics = topics_subscripcion or ["sensores/#", "v1/irrigation/+/telemetry"]
        self.telemetry_timeout = telemetry_timeout_seconds
        self.on_lectura_valida = on_lectura_valida
        self.on_watchdog_timeout = on_watchdog_timeout

        # Estado interno
        self._conectado = False
        self._ultima_telemetria_timestamp: float = time.time()
        self._watchdog_thread: Optional[threading.Thread] = None
        self._running = False

        # Configurar cliente paho-mqtt v2
        try:
            # Compatibilidad con API v2 de paho-mqtt
            self.client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=f"irrigation-server-{str(uuid4())[:6]}"
            )
        except AttributeError:
            self.client = mqtt.Client(client_id=f"irrigation-server-{str(uuid4())[:6]}")

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def start(self):
        """Inicia la conexión y el bucle de red en segundo plano."""
        if self._running:
            return
        self._running = True
        logger.info(f"Conectando a broker MQTT en {self.broker_host}:{self.broker_port}...")
        try:
            self.client.connect_async(self.broker_host, self.broker_port, keepalive=60)
            self.client.loop_start()
        except Exception as e:
            logger.warning(f"No se pudo conectar de inmediato al broker MQTT ({e}). Reintentará en segundo plano.")

        # Iniciar hilo de watchdog
        self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True, name="MQTT-Watchdog")
        self._watchdog_thread.start()

    def stop(self):
        """Detiene el cliente y los hilos de supervisión."""
        self._running = False
        self.client.loop_stop()
        try:
            self.client.disconnect()
        except Exception:
            pass
        logger.info("Cliente MQTT desconectado y detenido.")

    def esta_conectado(self) -> bool:
        """Indica si el enlace MQTT con el broker está activo."""
        return self._conectado

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        """Callback al establecer conexión con el broker."""
        if rc == 0:
            self._conectado = True
            logger.info("Conexión MQTT establecida exitosamente.")
            for t in self.topics:
                client.subscribe(t, qos=1)
                logger.info(f"Suscrito a tópico MQTT (QoS 1): {t}")
        else:
            logger.error(f"Fallo de conexión MQTT. Código de retorno: {rc}")

    def _on_disconnect(self, client, userdata, flags, rc=None, properties=None):
        """Callback al perder conexión."""
        self._conectado = False
        logger.warning(f"Desconectado del broker MQTT (rc={rc}). Intentando reconexión automática...")

    def _on_message(self, client, userdata, msg):
        """Procesa y valida cada mensaje de telemetría entrante (Sección 10.1)."""
        self._ultima_telemetria_timestamp = time.time()
        try:
            payload_str = msg.payload.decode("utf-8")
            data = json.loads(payload_str)
            self._procesar_payload(data)
        except Exception as e:
            logger.error(f"Error procesando mensaje en tópico {msg.topic}: {e}")

    def _procesar_payload(self, data: dict):
        """Parsea y valida si es formato compacto (Código 1) o agrupado."""
        ahora_utc = datetime.now(timezone.utc)  # Paso 4: Sellado temporal en el servidor

        # Caso 1: Formato compacto (Código 1, Sección 10.1: {"zona_id": 1, "sensor": "humedad_suelo", "valor": 41.8, "unidad": "%"})
        if "sensor" in data and "valor" in data:
            try:
                esquema = TelemetriaCompactaSchema.model_validate(data)
            except Exception as e:
                logger.warning(f"Lectura compacta rechazada por esquema Pydantic: {e}")
                return

            zona_id = str(esquema.zona_id)
            tipo_sensor = str(esquema.sensor).lower()
            valor = float(esquema.valor)
            unidad = str(esquema.unidad or "%")

            lectura = LecturaSensor(
                sensor_id=f"{tipo_sensor}-{zona_id}",
                tipo_variable=tipo_sensor,
                valor=valor,
                unidad_medida=unidad,
                fecha_hora=ahora_utc
            )

            # Paso 3: Validación determinista
            valida, motivo = lectura.es_valida()
            if not valida:
                logger.warning(f"Lectura compacta rechazada por validación: {motivo}")
                return

            if self.on_lectura_valida:
                self.on_lectura_valida(lectura, zona_id)

        # Caso 2: Formato agrupado (del simulador o concentrador)
        elif "humedad_suelo" in data or "temperatura" in data:
            try:
                esquema_agr = TelemetriaAgrupadaSchema.model_validate(data)
            except Exception as e:
                logger.warning(f"Lectura agrupada rechazada por esquema Pydantic: {e}")
                return

            zona_id = str(esquema_agr.zona_id)
            nodo_id = str(esquema_agr.nodo_id)

            mapeo_variables = [
                ("humedad_suelo", "%"),
                ("temperatura", "°C"),
                ("humedad_ambiente", "%"),
                ("luminosidad", str(data.get("unidad_luminosidad", "lx")))
            ]

            for var, un in mapeo_variables:
                val_campo = getattr(esquema_agr, var, None)
                if val_campo is not None:
                    lec = LecturaSensor(
                        sensor_id=f"{var}-{nodo_id}",
                        tipo_variable=var,
                        valor=float(val_campo),
                        unidad_medida=un,
                        fecha_hora=ahora_utc
                    )
                    valida, motivo = lec.es_valida()
                    if valida and self.on_lectura_valida:
                        self.on_lectura_valida(lec, zona_id)

    def publicar_comando(self, zona_o_nodo_id: str, accion: str, duracion_segundos: int = 10) -> bool:
        """Despacha un comando de control M2M hacia el microcontrolador ESP32."""
        topico = f"v1/irrigation/{zona_o_nodo_id}/command"
        payload = {
            "accion": accion.upper(),
            "duracion_segundos": duracion_segundos,
            "origen": "SERVIDOR_M2M",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

        try:
            info = self.client.publish(topico, json.dumps(payload), qos=1)
            logger.info(f"Comando MQTT despachado a {topico}: {payload}")
            return info.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception as e:
            logger.error(f"Fallo al publicar comando MQTT en {topico}: {e}")
            return False

    def _watchdog_loop(self):
        """Supervisa la recepción periódica de telemetría y dispara alerta si hay desconexión prolongada."""
        while self._running:
            time.sleep(2.0)
            tiempo_sin_datos = time.time() - self._ultima_telemetria_timestamp
            if tiempo_sin_datos > self.telemetry_timeout:
                logger.warning(
                    f"[Watchdog M2M] Sin telemetría durante {tiempo_sin_datos:.1f}s "
                    f"(Límite: {self.telemetry_timeout}s). Disparando contingencia."
                )
                if self.on_watchdog_timeout:
                    try:
                        self.on_watchdog_timeout()
                    except Exception as e:
                        logger.error(f"Error en callback de watchdog: {e}")
                # Reiniciar para no spamear en cada ciclo de 2s
                self._ultima_telemetria_timestamp = time.time()
