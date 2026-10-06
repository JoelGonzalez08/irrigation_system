"""Pruebas unitarias para la Capa de Presentación: API REST (FastAPI) y Panel HMI (PySide6)."""
import os
import sys
import tempfile
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient

from core.models import EventoRiego, LecturaSensor, ZonaCultivo
from core.services import AnalisisHistorico
from core.state_machine import ControladorRiego
from infrastructure.persistence import RepositorioOperativo
from presentation.api import crear_api_app


@pytest.fixture
def api_test_client():
    """Configura una instancia aislada de la API REST con base de datos temporal."""
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_api_operativa.db")
    repo = RepositorioOperativo(db_path)
    analisis = AnalisisHistorico(repo)

    zona = ZonaCultivo(
        zona_id="ZONA-TEST-API",
        nombre_zona="Zona Lechuga API",
        especie="Lactuca sativa",
        humedad_critica_hc=45.0,
        banda_optima_hmin=65.0,
        banda_optima_hmax=80.0,
        duracion_min_tmin=6,
        duracion_max_tmax=20,
        intervalo_min_delta_minutos=15.0,
        caudal_bomba_q_ml_s=25.0
    )
    repo.guardar_o_actualizar_zona(zona)

    # Insertar lecturas de prueba
    ahora = datetime.now(timezone.utc)
    repo.guardar_lectura(LecturaSensor(
        sensor_id="SOIL-01",
        tipo_variable="humedad_suelo",
        valor=68.5,
        unidad_medida="%",
        fecha_hora=ahora
    ), zona_id="ZONA-TEST-API")

    # Insertar un evento de riego
    repo.guardar_evento(EventoRiego(
        zona_id="ZONA-TEST-API",
        duracion_segundos=10,
        volumen_ml=250.0,
        origen="AUTO_PREDICTIVO",
        hora_inicio=ahora,
        exitoso=True,
        motivo="Prueba API"
    ))

    # Insertar una decisión de auditoría
    repo.guardar_decision_auditoria({
        "zona_id": "ZONA-TEST-API",
        "requiere_riego": True,
        "duracion_segundos": 10,
        "volumen_ml": 250.0,
        "estrategia": "PREDICTIVA_RAG",
        "motivo": "Decisión de prueba",
        "fragmentos_citados": ["frag-01", "frag-02"],
        "confianza": 0.95
    })

    app = crear_api_app(repositorio=repo, analisis=analisis)
    client = TestClient(app)

    yield client, zona
    # Limpieza
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except Exception:
            pass


def test_api_health_check(api_test_client):
    """Verifica el endpoint de salud de la API."""
    client, _ = api_test_client
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["estado"] == "SALUDABLE"
    assert data["modo_api"] == "SOLO_CONSULTA"


def test_api_consultar_zonas(api_test_client):
    """Verifica la consulta de zonas y parámetros agronómicos de la Tabla 6."""
    client, zona = api_test_client
    resp = client.get("/api/v1/zonas")
    assert resp.status_code == 200
    zonas = resp.json()
    assert len(zonas) >= 1
    z0 = zonas[0]
    assert z0["zona_id"] == zona.zona_id
    assert z0["hc"] == 45.0
    assert z0["t_min"] == 6
    assert z0["delta_min_minutos"] == 15.0


def test_api_consultar_historico_formal(api_test_client):
    """Verifica el método consultarHistorico() expuesto por la API (Sección 8.1 / Tabla 3)."""
    client, zona = api_test_client
    resp = client.get(f"/api/v1/historico/{zona.zona_id}?tipo_variable=humedad_suelo")
    assert resp.status_code == 200
    lecturas = resp.json()
    assert len(lecturas) == 1
    assert lecturas[0]["tipo_variable"] == "humedad_suelo"
    assert lecturas[0]["valor"] == 68.5


def test_api_reporte_kpis_y_auditoria(api_test_client):
    """Verifica la entrega del reporte de indicadores E y auditoría de citas del agente."""
    client, zona = api_test_client

    # 1. Reporte de KPIs
    resp_rep = client.get(f"/api/v1/reporte/{zona.zona_id}")
    assert resp_rep.status_code == 200
    rep = resp_rep.json()
    assert "indicador_estabilidad_e_pct" in rep
    assert rep["volumen_total_consumido_ml"] == 250.0
    assert rep["total_riegos_registrados"] == 1

    # 2. Auditoría del Agente
    resp_aud = client.get(f"/api/v1/auditoria/{zona.zona_id}")
    assert resp_aud.status_code == 200
    auds = resp_aud.json()
    assert len(auds) == 1
    assert auds[0]["fragmentos_citados"] == ["frag-01", "frag-02"]
    assert auds[0]["confianza"] == 0.95


def test_pyside6_hmi_inicializacion_y_widgets():
    """Verifica que la ventana principal de PySide6 se construya y responda a señales en modo headless."""
    from PySide6 import QtWidgets
    from presentation.hmi import IrrigationHMIMainWindow, TelemetriaSignalBridge

    # Asegurar QApplication
    app = QtWidgets.QApplication.instance()
    if not app:
        app = QtWidgets.QApplication(sys.argv)

    zona = ZonaCultivo(nombre_zona="Zona Test GUI", especie="Albahaca", humedad_critica_hc=40.0)
    controlador = ControladorRiego(zona_cultivo=zona)
    controlador.iniciar_sistema()

    bridge = TelemetriaSignalBridge(controlador)
    ventana = IrrigationHMIMainWindow(controlador=controlador, bridge_senales=bridge)

    # Verificar existencia de controles principales
    assert ventana.plot_widget is not None
    assert ventana.btn_toggle_modo is not None
    assert ventana.btn_emergencia is not None
    assert ventana.combo_estrategia.count() == 3

    # Emitir telemetría a través del bridge y verificar actualización de datos
    bridge.emitir_telemetria({
        "humedad_suelo": 52.3,
        "temperatura": 27.8,
        "humedad_ambiente": 63.0,
        "bomba_activa": False
    })

    lbl_hum = ventana.card_humedad.findChild(QtWidgets.QLabel, "lblValor")
    assert lbl_hum.text() == "52.3 %"

    lbl_temp = ventana.card_temperatura.findChild(QtWidgets.QLabel, "lblValor")
    assert lbl_temp.text() == "27.8 °C"

    # Probar alternancia de modo desde la GUI
    ventana._on_toggle_modo_clicked()
    assert controlador.modo_manual is True
    assert "MODO MANUAL" in ventana.lbl_modo_badge.text()

    # Cerrar ventana
    ventana.close()
