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


MAPEO_SINONIMOS = {
    "temp": "temperatura",
    "temperatura": "temperatura",
    "temperatura_aire": "temperatura",
    "temp_c": "temperatura",
    "hr": "humedad_ambiente",
    "humedad_ambiente": "humedad_ambiente",
    "humedad_aire": "humedad_ambiente",
    "hum_amb": "humedad_ambiente",
    "humedad_relativa": "humedad_ambiente",
    "lux": "luminosidad",
    "luminosidad": "luminosidad",
    "luz": "luminosidad",
    "veml7700": "luminosidad",
    "humedad_suelo": "humedad_suelo",
    "humedad": "humedad_suelo",
    "theta": "humedad_suelo",
    "soil_moisture": "humedad_suelo",
    "adc": "adc",
    "adc_sonda": "adc",
    "humedad_suelo_cruda": "adc",
    "raw_adc": "adc",
    "eco2": "eco2",
    "tvoc": "tvoc",
    "aqi": "aqi",
}


class SerialCommunicationManager:
    """Gestiona la comunicación cableada USB/UART de contingencia con el microcontrolador ESP32."""

    def __init__(
        self,
        port: str = "COM3",
        baudrate: int = 115200,
        timeout: float = 1.0,
        on_lectura_valida: Optional[Callable[[LecturaSensor, str], None]] = None,
        on_trama: Optional[Callable[[dict], None]] = None,
    ):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.on_lectura_valida = on_lectura_valida
        # Recibe cada trama JSON completa (p. ej. estado real de la bomba, PWM y RPM estimadas)
        self.on_trama = on_trama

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
        """Bucle de lectura de telemetría proveniente del puerto USB con tolerancia a fallos y auto-reconexión."""
        while self._running:
            if not self.serial_conn or not self.serial_conn.is_open:
                try:
                    time.sleep(2.0)
                    if not self._running:
                        break
                    self.serial_conn = serial.Serial(self.port, self.baudrate, timeout=self.timeout)
                    logger.info(f"Enlace Serial USB reconectado en {self.port}.")
                except Exception:
                    time.sleep(1.0)
                    continue

            try:
                linea = self.serial_conn.readline().decode("utf-8", errors="ignore").strip()
                if not linea or not (linea.startswith("{") and linea.endswith("}")):
                    continue

                data_cruda = json.loads(linea)
                ahora_utc = datetime.now(timezone.utc)
                data = {MAPEO_SINONIMOS.get(k.lower(), k.lower()): v for k, v in data_cruda.items()}
                if self.on_trama:
                    try:
                        self.on_trama(dict(data))
                    except Exception as e:
                        logger.debug(f"Error en callback on_trama: {e}")

                # Si el ESP32 envía cuentas ADC sin convertir a humedad, calcularla según calibración
                if "adc" in data and "humedad_suelo" not in data:
                    try:
                        from config import settings
                        from core.services.agro_formulas import adc_a_theta
                        data["humedad_suelo"] = adc_a_theta(
                            float(data["adc"]), settings.CALIB_R_SECO_RS, settings.CALIB_R_AGUA_RH
                        )
                    except Exception as e:
                        logger.debug(f"No se pudo derivar humedad desde adc: {e}")

                # 1. Formato compacto {"sensor": "humedad_suelo", "valor": 41.8}
                if "sensor" in data and "valor" in data:
                    zona_id = str(data.get("zona_id", "ZONA-01"))
                    tipo_sensor = MAPEO_SINONIMOS.get(str(data["sensor"]).lower(), str(data["sensor"]).lower())
                    lec = LecturaSensor(
                        sensor_id=f"{tipo_sensor}-{zona_id}-serial",
                        tipo_variable=tipo_sensor,
                        valor=float(data["valor"]),
                        unidad_medida=str(data.get("unidad", "%")),
                        fecha_hora=ahora_utc,
                    )
                    valida, _ = lec.es_valida()
                    if valida and self.on_lectura_valida:
                        self.on_lectura_valida(lec, zona_id)

                # 2. Formato agrupado multivariable (del ESP32 en una sola ráfaga)
                elif any(k in data for k in ("humedad_suelo", "temperatura", "humedad_ambiente", "luminosidad", "adc", "eco2", "tvoc")):
                    zona_id = str(data.get("zona_id", "ZONA-01"))
                    nodo_id = str(data.get("nodo_id", "ESP32-SERIAL"))
                    mapeo = [
                        ("humedad_suelo", "%"),
                        ("temperatura", "°C"),
                        ("humedad_ambiente", "%"),
                        ("luminosidad", "lx"),
                        ("adc", "cuentas"),
                        ("eco2", "ppm"),
                        ("tvoc", "ppb"),
                        ("aqi", "indice"),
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
                                    fecha_hora=ahora_utc,
                                )
                                valida, _ = lec.es_valida()
                                if valida and self.on_lectura_valida:
                                    self.on_lectura_valida(lec, zona_id)
                            except (ValueError, TypeError):
                                continue

            except (serial.SerialException, OSError) as e:
                logger.warning(f"Conexión serial interrumpida en {self.port} ({e}). Esperando reconexión...")
                try:
                    if self.serial_conn:
                        self.serial_conn.close()
                except Exception:
                    pass
                time.sleep(1.5)
            except Exception as e:
                logger.error(f"Error parseando trama serial: {e}")
                time.sleep(0.5)
