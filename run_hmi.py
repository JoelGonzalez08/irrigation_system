"""Script de lanzamiento directo para la interfaz gráfica HMI en PySide6.
Permite iniciar la interfaz con un solo clic o comando.
"""
import os
import sys

# Asegurar que el directorio raíz del proyecto esté en el PYTHONPATH
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from config import settings
from core.models import Actuador, ZonaCultivo
from core.state_machine import ControladorRiego
from infrastructure.persistence import RepositorioOperativo
from presentation.hmi.app import (
    IrrigationHMIMainWindow,
    construir_estrategia_predictiva_integrada,
    lanzar_panel_hmi,
)
from presentation.hmi.workers import TelemetriaSignalBridge
from simulator.virtual_esp32 import VirtualESP32


def main():
    print("=========================================================")
    print("  Iniciando Interfaz HMI - Sistema de Riego Predictivo")
    print("  Tecnología: PySide6 (LGPLv3) + PyQtGraph")
    print("=========================================================")

    # 1. Base de datos operativa en modo WAL
    repo = RepositorioOperativo(
        db_path=settings.DB_OPERATIVA_PATH,
        enable_wal=settings.SQLITE_ENABLE_WAL
    )

    # 2. Zona de cultivo y actuador de bombeo
    zona = ZonaCultivo(
        nombre_zona="Invernadero Experimental (Lechuga Bajo Cubierta)",
        especie="Lactuca sativa L.",
        humedad_critica_hc=40.0,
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

    # 3. Controlador FSM con EstrategiaPredictiva + AgentePredictivoRAG y Bridge de Señales Qt
    estrategia_rag = construir_estrategia_predictiva_integrada(repo)
    controlador = ControladorRiego(
        zona_cultivo=zona,
        actuador=bomba,
        estrategia_inicial=estrategia_rag,
        repositorio=repo
    )
    controlador.iniciar_sistema()
    bridge = TelemetriaSignalBridge(controlador)

    # 4. Simulador Virtual integrado (alimenta la interfaz con telemetría en tiempo real)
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
        simulador.stop()
        print("[HMI] Simulador detenido y recursos liberados.")
    sys.exit(codigo)


if __name__ == "__main__":
    main()
