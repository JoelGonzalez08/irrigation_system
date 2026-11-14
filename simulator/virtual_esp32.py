"""Simulador virtual del nodo de campo ESP32.

Permite desacoplar el desarrollo del software de la disponibilidad física del hardware.
Modela dinámicas físicas de desecación del suelo, respuesta a riego y publicación M2M.
"""
import json
import logging
import math
import random
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

# Configuración básica de logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] (VirtualESP32) %(message)s")
logger = logging.getLogger("VirtualESP32")


class VirtualESP32:
    """Nodo IoT virtual que simula sensores ambientales y actuador de bomba."""

    def __init__(
        self,
        nodo_id: str = "ESP32-VIRTUAL-01",
        zona_id: str = "ZONA-01",
        intervalo_muestreo_segundos: float = 3.0,
        tasa_desecacion_base: float = 0.08,   # % de humedad perdido por tick sin riego
        tasa_hidratacion_riego: float = 2.5,  # % de humedad ganado por tick con bomba
        on_telemetry_callback: Optional[Callable[[dict], None]] = None
    ):
        self.nodo_id = nodo_id
        self.zona_id = zona_id
        self.intervalo = intervalo_muestreo_segundos
        self.tasa_desecacion = tasa_desecacion_base
        self.tasa_hidratacion = tasa_hidratacion_riego
        self.on_telemetry_callback = on_telemetry_callback

        # Estados de los sensores
        self.humedad_suelo = 55.0     # Porcentaje (%)
        self.temperatura = 26.5       # Grados Celsius (°C)
        self.humedad_ambiente = 65.0   # Humedad relativa (%)
        self.luminosidad = 600.0      # Lux

        # Estado del actuador
        self.bomba_activa = False
        self.segundos_riego_restantes = 0
        self.fallo_bomba_inducido = False

        # Control de hilos y ejecución
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._tick_counter = 0

    def start(self):
        """Inicia el ciclo de simulación en segundo plano."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="VirtualESP32-Thread")
        self._thread.start()
        logger.info(f"Nodo {self.nodo_id} iniciado. Muestreo cada {self.intervalo}s.")

    def stop(self):
        """Detiene la simulación."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info(f"Nodo {self.nodo_id} detenido.")

    def recibir_comando(self, comando_payload: dict) -> dict:
        """Procesa comandos de control recibidos vía M2M (MQTT o Serial).
        
        Esquema esperado:
        {"accion": "ACTIVAR_RIEGO", "duracion_segundos": 10}
        {"accion": "DETENER_RIEGO"}
        """
        accion = comando_payload.get("accion", "").upper()
        duracion = int(comando_payload.get("duracion_segundos", 10))

        if accion in ("ACTIVAR_RIEGO", "REGAR"):
            if self.fallo_bomba_inducido:
                logger.warning("Comando recibido pero la bomba presenta un fallo inducido.")
                return {"estado": "ERROR", "motivo": "FALLO_MECANICO_BOMBA"}
            
            self.bomba_activa = True
            self.segundos_riego_restantes = duracion
            logger.info(f"BOMBA ACTIVADA por {duracion} segundos.")
            return {"estado": "OK", "bomba": "ACTIVADA", "duracion": duracion}

        elif accion == "DETENER_RIEGO":
            self.bomba_activa = False
            self.segundos_riego_restantes = 0
            logger.info("BOMBA DETENIDA por comando de apagado.")
            return {"estado": "OK", "bomba": "DETENIDA"}

        elif accion == "CALIBRAR":
            logger.info("Simulación de calibración de sensores completada.")
            return {"estado": "OK", "mensaje": "CALIBRACION_EXITOSA"}

        elif accion == "REINICIAR":
            self.bomba_activa = False
            self.segundos_riego_restantes = 0
            logger.info("Simulación de reinicio de nodo ESP32 completada.")
            return {"estado": "OK", "mensaje": "REINICIO_EXITOSO"}

        return {"estado": "ERROR", "motivo": f"COMANDO_DESCONOCIDO: {accion}"}

    def forzar_humedad_suelo(self, valor: float):
        """Permite forzar un valor de humedad para testear condiciones de sequía."""
        self.humedad_suelo = max(0.0, min(100.0, valor))
        logger.info(f"Humedad del suelo forzada a {self.humedad_suelo:.1f}%")

    def simular_fallo_bomba(self, activo: bool = True):
        """Induce un fallo mecánico en la bomba para probar estados de emergencia."""
        self.fallo_bomba_inducido = activo
        if activo:
            self.bomba_activa = False
            logger.warning("Fallo inducido en bomba: la bomba no encenderá.")
        else:
            logger.info("Fallo en bomba resuelto.")

    def generar_telemetria(self) -> dict:
        """Genera un paquete de telemetría con formato JSON estándar."""
        return {
            "nodo_id": self.nodo_id,
            "zona_id": self.zona_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "temperatura": round(self.temperatura, 2),
            "humedad_ambiente": round(self.humedad_ambiente, 2),
            "humedad_suelo": round(self.humedad_suelo, 2),
            "luminosidad": round(self.luminosidad, 1),
            "bomba_activa": self.bomba_activa,
            "segundos_riego_restantes": self.segundos_riego_restantes,
            "rssi_dbm": random.randint(-68, -52)
        }

    def _actualizar_fisica(self):
        """Simula la física ambiental y la dinámica hídrica del sustrato."""
        self._tick_counter += 1

        # 1. Ciclo térmico diurno/nocturno simulado con onda senoidal
        t = self._tick_counter * 0.05
        temp_base = 27.0 + 4.0 * math.sin(t)
        self.temperatura = temp_base + random.uniform(-0.3, 0.3)

        # 2. Humedad ambiental inversamente proporcional a la temperatura
        hum_amb_base = 68.0 - (self.temperatura - 27.0) * 2.2
        self.humedad_ambiente = max(35.0, min(95.0, hum_amb_base + random.uniform(-1.0, 1.0)))

        # 3. Luminosidad diurna estimada
        luz_factor = max(0.0, math.sin(t))
        self.luminosidad = max(50.0, (luz_factor * 850.0) + random.uniform(-20.0, 20.0))

        # 4. Dinámica hídrica del suelo
        if self.bomba_activa:
            # Hidratación por riego
            self.humedad_suelo = min(88.0, self.humedad_suelo + self.tasa_hidratacion)
            self.segundos_riego_restantes -= int(self.intervalo)
            if self.segundos_riego_restantes <= 0:
                self.bomba_activa = False
                self.segundos_riego_restantes = 0
                logger.info("Temporizador de riego completado. Bomba apagada.")
        else:
            # Desecación natural acelerada por temperatura y radiación solar
            factor_evaporacion = 1.0 + (max(0.0, self.temperatura - 22.0) / 15.0) + (self.luminosidad / 1000.0)
            perdida = self.tasa_desecacion * factor_evaporacion
            self.humedad_suelo = max(10.0, self.humedad_suelo - perdida)

    def _run_loop(self):
        """Bucle principal de muestreo y emisión."""
        while self._running:
            self._actualizar_fisica()
            data = self.generar_telemetria()

            if self.on_telemetry_callback:
                try:
                    self.on_telemetry_callback(data)
                except Exception as e:
                    logger.error(f"Error en callback de telemetría: {e}")

            time.sleep(self.intervalo)


if __name__ == "__main__":
    print("=== Iniciando Demostración del Simulador Virtual ESP32 ===")
    print("Presiona Ctrl+C para finalizar.\n")

    def imprimir_telemetria(telemetria: dict):
        bomba_str = "ENCENDIDA" if telemetria["bomba_activa"] else "APAGADA"
        print(
            f"[{telemetria['timestamp']}] "
            f"Temp: {telemetria['temperatura']:>5.1f}°C | "
            f"Hum.Amb: {telemetria['humedad_ambiente']:>5.1f}% | "
            f"Suelo: {telemetria['humedad_suelo']:>5.1f}% | "
            f"Luz: {telemetria['luminosidad']:>5.0f} lux | "
            f"Bomba: {bomba_str}"
        )

    sim = VirtualESP32(intervalo_muestreo_segundos=1.0, on_telemetry_callback=imprimir_telemetria)
    sim.start()

    try:
        time.sleep(3)
        print("\n--> [Simulador] Forzando condición de suelo seco a 32%...")
        sim.forzar_humedad_suelo(32.0)
        time.sleep(2)

        print("\n--> [Simulador] Enviando comando de activación de riego por 4 segundos...")
        sim.recibir_comando({"accion": "ACTIVAR_RIEGO", "duracion_segundos": 4})
        time.sleep(6)

        print("\n--> [Simulador] Finalizando prueba controlada.")
    finally:
        sim.stop()
        print("=== Demostración completada ===")
