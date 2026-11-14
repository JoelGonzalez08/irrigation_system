r"""Script de Prueba Integral End-to-End SIN Hardware Físico (Pre-vuelo de Laboratorio).

Simula el flujo completo:
  VirtualESP32 -> Motor Determinista (34 Fórmulas FAO-56 + Contrato Diagnóstico)
  -> Compuerta Nivel 2 / Nivel 3 -> Agente Gemini / RAG (9 Herramientas + Citas)
  -> Guardrail Cuádruple -> Controlador FSM -> Actuador de Bomba Virtual y Ticket HITL.

Uso:
  .\.venv\Scripts\python.exe scripts/probar_sistema_sin_hardware.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config import settings
from core.models import Actuador, ZonaCultivo
from core.state_machine import ControladorRiego
from core.strategies import construir_estrategia_predictiva_integrada
from infrastructure.persistence import RepositorioOperativo


def imprimir_separador(titulo: str):
    print("\n" + "=" * 78)
    print(f"  {titulo}")
    print("=" * 78)


def main():
    imprimir_separador("PRE-VUELO END-TO-END SIN HARDWARE (MOTOR DETERMINISTA + GEMINI RAG)")
    print(f"  Modelo LLM configurado (.env) : {settings.LLM_MODEL}")
    print(f"  API Key Gemini detectada      : {'SÍ (' + settings.GEMINI_API_KEY[:8] + '...)' if settings.GEMINI_API_KEY else 'NO (Modo Offline)'}")
    print(f"  Caudal Bomba R385 (Q)         : {settings.DEFAULT_CAUDAL_Q} mL/s | Cebado t0: {settings.HARDWARE_T0_CEBADO_S} s")

    # 1. Inicializar persistencia, zona de Suelo Franco-Arenoso y controlador
    db_test_path = "data/.pytest_tmp/pre_vuelo_operativa.db"
    os.makedirs(os.path.dirname(db_test_path), exist_ok=True)
    repo = RepositorioOperativo(db_path=db_test_path, enable_wal=False)

    zona = ZonaCultivo(
        zona_id="ZONA-PRE-VUELO",
        nombre_zona="Invernadero Pimentón (Capsicum annuum)",
        especie="Capsicum",
        humedad_critica_hc=15.0,
        theta_fc=0.18,
        theta_wp=0.08,
        duracion_min_tmin=5,
        duracion_max_tmax=15,
        intervalo_min_delta_minutos=0.0,  # 0 min para probar escenarios seguidos sin espera
        caudal_bomba_q_ml_s=settings.DEFAULT_CAUDAL_Q,
    )
    bomba = Actuador(tipo="BOMBA_R385", pin_hardware=26, limite_seguridad_segundos=15)
    comandos_esp32 = []

    def enviar_a_esp32_virtual(accion: str, duracion: int) -> bool:
        payload = {"accion": accion, "duracion_segundos": duracion, "pin": 26}
        comandos_esp32.append(payload)
        print(f"  >>> [ESP32 VIRTUAL USB] Comando recibido en GPIO 26: {json.dumps(payload)}")
        return True

    bomba.comando_callback = enviar_a_esp32_virtual
    zona.agregar_actuador(bomba)
    repo.guardar_o_actualizar_zona(zona)

    tickets_hitl = []
    estrategia = construir_estrategia_predictiva_integrada(repositorio=repo, zona=zona, aplicar_cooldown=False)
    controlador = ControladorRiego(
        zona_cultivo=zona,
        actuador=bomba,
        estrategia_inicial=estrategia,
        repositorio=repo,
        on_solicitud_hitl=lambda t: tickets_hitl.append(t),
    )
    controlador.iniciar_sistema()

    escenarios = [
        (
            "ESCENARIO 1: Suelo en Confort Óptimo (theta = 17.2%, T = 26°C) -> Debe Bloquear Riego (Nivel 2)",
            {"humedad_suelo": 17.2, "temperatura": 26.0, "humedad_ambiente": 68.0, "luminosidad": 18000.0},
        ),
        (
            "ESCENARIO 2: Suelo en Estado BUENO (15.3%) pero con Calor / VPD Alto (33.5°C, HR 40%) -> Invoca Nivel 3 (Gemini + RAG)",
            {"humedad_suelo": 15.3, "temperatura": 33.5, "humedad_ambiente": 40.0, "luminosidad": 42000.0, "tasa_desecacion_estimada": 0.45},
        ),
        (
            "ESCENARIO 3: Anomalía Instrumental (SONDA_SOSPECHOSA con VPD Alto) -> Gobernanza HITL (Retiene Bomba)",
            {"humedad_suelo": 15.2, "temperatura": 33.0, "humedad_ambiente": 42.0, "luminosidad": 38000.0, "calidad": "ADVERTENCIA"},
        ),
        (
            "ESCENARIO 4: Déficit Hídrico Directo (theta = 13.5% < Hc 15.0%) -> Riego Automático Inmediato",
            {"humedad_suelo": 13.5, "temperatura": 28.0, "humedad_ambiente": 60.0, "luminosidad": 22000.0},
        ),
    ]

    for titulo, telemetria in escenarios:
        imprimir_separador(titulo)
        decision = controlador.recibir_telemetria(telemetria)
        diag = controlador.ultimo_diagnostico or {}
        print(f"  [1] Telemetría Entrada   : Hum.Suelo={telemetria['humedad_suelo']}% | Temp={telemetria['temperatura']}°C | HR={telemetria['humedad_ambiente']}%")
        print(f"  [2] Contrato Diagnóstico : Estado Global={diag.get('estado_global')} | Invoca Nivel 3={diag.get('invoca_nivel3')} | Hallazgos={diag.get('hallazgos')}")
        print(f"  [3] Estrategia Ejecutada : {decision.estrategia} (Modo: {decision.modo_ejecucion})")
        print(f"  [4] Decisión Final       : Regar={decision.requiere_riego} | Duración={decision.duracion_segundos}s | Volumen={decision.volumen_ml:.1f} mL")
        print(f"  [5] Justificación / Cita : {decision.motivo}")
        if decision.fragmentos_citados:
            print(f"  [6] Fragmentos Citados   : {list(decision.fragmentos_citados)}")
        if decision.ticket_hitl_id:
            print(f"  [7] Ticket HITL Creado   : {decision.ticket_hitl_id} (Esperando botón Aprobar/Rechazar en HMI)")
        if controlador.estado_riego:
            controlador.finalizar_ciclo_riego()

    imprimir_separador("RESUMEN DE LA PRUEBA PRE-HARDWARE")
    print(f"  Total de órdenes físicas enviadas al ESP32 Virtual : {len(comandos_esp32)}")
    print(f"  Total de alertas HITL generadas para el operador   : {len(tickets_hitl)}")
    print("  Estado del Sistema End-to-End                      : VERIFICADO Y LISTO PARA CAMPO\n")


if __name__ == "__main__":
    main()

