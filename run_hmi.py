"""Script de lanzamiento directo para la interfaz gráfica HMI en PySide6.
Permite iniciar la interfaz con un solo clic o comando.
"""
import argparse
import os
import sys

# Asegurar que el directorio raíz del proyecto esté en el PYTHONPATH
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from config import settings
from core.models import Actuador, LecturaSensor, ZonaCultivo
from core.state_machine import ControladorRiego
from core.strategies import EstrategiaPredictiva
from infrastructure.communication import SerialCommunicationManager
from infrastructure.persistence import RepositorioOperativo
from presentation.hmi.app import IrrigationHMIMainWindow, lanzar_panel_hmi
from presentation.hmi.workers import TelemetriaSignalBridge
from simulator.virtual_esp32 import VirtualESP32


def main():
    parser = argparse.ArgumentParser(description="Lanzador de interfaz HMI - Sistema de Riego")
    parser.add_argument("--port", "--serial", default=None, help="Puerto COM del ESP32 físico (ej. COM3 o COM4)")
    parser.add_argument("--baud", type=int, default=115200, help="Baudrate serial (por defecto 115200)")
    args = parser.parse_args()

    print("=========================================================")
    print("  Iniciando Interfaz HMI - Sistema de Riego Predictivo")
    print("  Tecnología: PySide6 (LGPLv3) + PyQtGraph")
    if args.port:
        print(f"  Modo: HARDWARE REAL ESP32 en puerto {args.port} ({args.baud} baudios)")
    else:
        print("  Modo: SIMULADOR VIRTUAL (usa --port COMx para hardware real)")
    print("=========================================================")

    # 1. Base de datos operativa en modo WAL
    repo = RepositorioOperativo(
        db_path=settings.DB_OPERATIVA_PATH,
        enable_wal=settings.SQLITE_ENABLE_WAL
    )

    # 2. Zona de cultivo y actuador de bombeo
    zona = ZonaCultivo(
        nombre_zona="Zona 1: Invernadero Ají Picante (Capsicum spp.)",
        especie="Capsicum spp.",
        humedad_critica_hc=42.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,

        duracion_min_tmin=5,
        duracion_max_tmax=30,
        intervalo_min_delta_minutos=0.5,
        caudal_bomba_q_ml_s=25.0,
        zona_id="ZONA-01"
    )
    bomba = Actuador(tipo="BOMBA_RIEGO", pin_hardware=26, actuador_id="ACT-BOMBA-01")
    zona.agregar_actuador(bomba)
    repo.guardar_o_actualizar_zona(zona)

    # 3. Controlador FSM y Bridge de Señales Qt
    controlador = ControladorRiego(
        zona_cultivo=zona,
        actuador=bomba,
        estrategia_inicial=EstrategiaPredictiva(),
        repositorio=repo
    )
    controlador.iniciar_sistema()
    bridge = TelemetriaSignalBridge(controlador)


    # 4. Enlace de telemetría: Hardware Real vía USB/Serial o Simulador Virtual
    simulador = None
    serial_client = None

    if args.port:
        # Modo Hardware Físico: Conexión Serial con el ESP32 real de Álvaro
        estado_cache = {"zona_id": "ZONA-01"}

        def on_lectura_serial(lectura: LecturaSensor, zona_id: str):
            repo.guardar_lectura(lectura, zona_id=zona_id)
            estado_cache["zona_id"] = zona_id
            estado_cache[lectura.tipo_variable] = lectura.valor
            estado_cache["sensor_id"] = lectura.sensor_id
            controlador.recibir_telemetria(dict(estado_cache))
            bridge.emitir_telemetria(dict(estado_cache))

        serial_client = SerialCommunicationManager(
            port=args.port,
            baudrate=args.baud,
            on_lectura_valida=on_lectura_serial
        )
        # Conectar el actuador para que los comandos de riego vayan físicamente al ESP32 por USB
        bomba.comando_callback = lambda cmd, dur: serial_client.enviar_comando(cmd, dur)

        if serial_client.start():
            print(f"[HMI] Enlace Serial activo con ESP32 físico en {args.port}.")
        else:
            print(f"[HMI] AVISO: No se pudo abrir {args.port}. Verifique conexión y permisos.")
    else:
        # Modo Simulador Virtual integrado (cuando no hay hardware físico conectado)
        simulador = VirtualESP32(
            nodo_id="ESP32-VIRTUAL-01",
            zona_id="ZONA-01",
            intervalo_muestreo_segundos=2.0
        )

        def on_telemetria_llegada(data: dict):
            controlador.recibir_telemetria(data)
            bridge.emitir_telemetria(data)

        simulador.on_telemetry_callback = on_telemetria_llegada
        simulador.start()
        print("[HMI] Simulador de campo activo. Abriendo ventana gráfica...")

    # 5. Ejecutar GUI
    try:
        codigo = lanzar_panel_hmi(controlador, bridge_senales=bridge, repositorio=repo)
    finally:
        if simulador:
            simulador.stop()
            print("[HMI] Simulador detenido y recursos liberados.")
        if serial_client:
            serial_client.stop()
            print("[HMI] Enlace Serial cerrado correctamente.")
    sys.exit(codigo)


if __name__ == "__main__":
    main()
