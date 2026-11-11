"""Cliente Serial (pyserial) para enlace de contingencia M2M local.
Conforme a la Sección 7.1 y Tabla 1 (contingencia ante fallo de conectividad inalámbrica).
"""
import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

import serial

from core.models import LecturaSensor

logger = logging.getLogger("SerialClient")


class SerialCommunicationManager:
    """Gestiona la comunicación cableada USB/UART de contingencia con el microcontrolador ESP32."""

    def __init__(
        self,
        port: str = "COM3",
        baudrate: int = 115200,
        timeout: float = 1.0,
        on_lectura_valida: Optional[Callable[[LecturaSensor, str], None]] = None
    ):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.on_lectura_valida = on_lectura_valida

        self.serial_conn: Optional[serial.Serial] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        """Intenta abrir el puerto serial e inicia el hilo de escucha continua."""
        if self._running:
            return True

        try:
            self.serial_conn = serial.Serial(self.port, self.baudrate, timeout=self.timeout)
            self._running = True
            self._thread = threading.Thread(target=self._reader_loop, daemon=True, name="Serial-Reader")
            self._thread.start()
            logger.info(f"Enlace Serial de contingencia abierto en {self.port} a {self.baudrate} baudios.")
            return True
        except serial.SerialException as e:
            logger.warning(f"Puerto Serial {self.port} no disponible ({e}). Operando sin contingencia serial activa.")
            self._running = False
            return False

    def stop(self):
        """Cierra el enlace serial de contingencia."""
        self._running = False
        if self.serial_conn and self.serial_conn.is_open:
            try:
                self.serial_conn.close()
            except Exception:
                pass
        logger.info("Enlace Serial detenido.")

    def enviar_comando(self, accion: str, duracion_segundos: int = 10) -> bool:
        """Envía una instrucción de control serial delimitada por salto de línea."""
        if not self.serial_conn or not self.serial_conn.is_open:
            logger.warning("No se puede enviar comando serial: puerto no abierto.")
            return False

        payload = {
            "accion": accion.upper(),
            "duracion_segundos": duracion_segundos,
            "origen": "SERIAL_FALLBACK"
        }
        linea = json.dumps(payload) + "\n"
        try:
            self.serial_conn.write(linea.encode("utf-8"))
            self.serial_conn.flush()
            logger.info(f"Comando Serial enviado exitosamente: {linea.strip()}")
            return True
        except Exception as e:
            logger.error(f"Fallo al escribir en puerto serial: {e}")
            return False

    def _reader_loop(self):
        """Bucle de lectura de telemetría proveniente del puerto USB."""
        while self._running and self.serial_conn and self.serial_conn.is_open:
            try:
                linea = self.serial_conn.readline().decode("utf-8", errors="ignore").strip()
                if not linea or not (linea.startswith("{") and linea.endswith("}")):
                    continue

                data = json.loads(linea)
                ahora_utc = datetime.now(timezone.utc)

                # 1. Formato compacto (Código 1, Sección 10.1: {"sensor": "humedad_suelo", "valor": 41.8, "unidad": "%"})
                if "sensor" in data and "valor" in data:
                    zona_id = str(data.get("zona_id", "ZONA-01"))
                    tipo_sensor = str(data["sensor"]).lower()
                    lec = LecturaSensor(
                        sensor_id=f"{tipo_sensor}-{zona_id}-serial",
                        tipo_variable=tipo_sensor,
                        valor=float(data["valor"]),
                        unidad_medida=str(data.get("unidad", "%")),
                        fecha_hora=ahora_utc
                    )
                    valida, _ = lec.es_valida()
                    if valida and self.on_lectura_valida:
                        self.on_lectura_valida(lec, zona_id)

                # 2. Formato agrupado multivariable (del ESP32 en una sola ráfaga)
                elif any(k in data for k in ("humedad_suelo", "temperatura", "humedad_ambiente", "luminosidad", "adc")):
                    zona_id = str(data.get("zona_id", "ZONA-01"))
                    nodo_id = str(data.get("nodo_id", "ESP32-SERIAL"))
                    mapeo = [
                        ("humedad_suelo", "%"),
                        ("temperatura", "°C"),
                        ("humedad_ambiente", "%"),
                        ("luminosidad", "lx"),
                        ("adc", "cuentas"),
                    ]
                    for var, un in mapeo:
                        if var in data and data[var] is not None:
                            try:
                                val_f = float(data[var])
                                lec = LecturaSensor(
                                    sensor_id=f"{var}-{nodo_id}",
                                    tipo_variable=var,
                                    valor=val_f,
                                    unidad_medida=un,
                                    fecha_hora=ahora_utc
                                )
                                valida, _ = lec.es_valida()
                                if valida and self.on_lectura_valida:
                                    self.on_lectura_valida(lec, zona_id)
                            except (ValueError, TypeError):
                                continue

            except Exception as e:
                logger.error(f"Error en bucle de lectura serial: {e}")
                time.sleep(0.5)
