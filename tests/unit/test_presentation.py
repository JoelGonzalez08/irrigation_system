"""Pruebas unitarias para la Capa de Presentación: API REST (FastAPI) y Panel HMI (PySide6)."""
import os
import sys
import tempfile
import time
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


@pytest.fixture
def hmi_window(monkeypatch):
    """Construye una ventana HMI aislada para las pruebas de interacción."""
    from PySide6 import QtCore, QtWidgets
    from presentation.hmi import app as hmi_app

    monkeypatch.setattr(hmi_app, "APP_NAME_HMI", "HMI-Dashboard-Test")

    app = QtWidgets.QApplication.instance()
    if not app:
        app = QtWidgets.QApplication(sys.argv)
    QtCore.QSettings(hmi_app.ORG_NAME, hmi_app.APP_NAME_HMI).clear()

    zona = ZonaCultivo(
        zona_id="ZONA-HMI-TEST",
        nombre_zona="Zona HMI de prueba",
        especie="Lechuga",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=30,
        intervalo_min_delta_minutos=15.0,
        caudal_bomba_q_ml_s=25.0,
    )
    controlador = ControladorRiego(zona_cultivo=zona)
    controlador.iniciar_sistema()
    bridge = hmi_app.TelemetriaSignalBridge(controlador)
    ventana = hmi_app.IrrigationHMIMainWindow(
        controlador=controlador, bridge_senales=bridge
    )
    ventana._set_bitacora_visible(True)
    yield ventana, controlador, bridge
    ventana.close()


def test_hmi_controles_sincronizados_con_el_controlador(hmi_window):
    ventana, controlador, _ = hmi_window

    ventana._on_toggle_modo_clicked()
    assert controlador.modo_manual is True
    assert "MODO MANUAL" in ventana.lbl_modo_badge.text()
    assert ventana.btn_regar_manual.isEnabled() is True
    assert ventana.btn_reset_emergencia.isEnabled() is False
    assert ventana.btn_toggle_modo.text() == "Cambiar a Modo Automático"

    ventana._on_toggle_modo_clicked()
    assert controlador.modo_manual is False
    assert "MODO AUTOMÁTICO" in ventana.lbl_modo_badge.text()
    assert ventana.btn_regar_manual.isEnabled() is False


def test_hmi_alerta_emergencia_y_reset_visual(hmi_window):
    ventana, controlador, _ = hmi_window

    controlador.activar_parada_emergencia("Prueba de emergencia HMI")
    ventana._sincronizar_controles()
    ventana._actualizar_banner()

    assert "PARADA DE EMERGENCIA" in ventana.lbl_modo_badge.text()
    assert ventana.btn_reset_emergencia.isEnabled() is True
    assert ventana.btn_emergencia.isEnabled() is False
    assert "emergencia" in ventana._banner_clave
    assert "Prueba de emergencia HMI" in ventana.banner.lbl_texto.text()


def test_hmi_detecta_telemetria_obsoleta(hmi_window):
    ventana, _, _ = hmi_window

    ventana._ultima_telemetria_mono = time.monotonic() - 30
    ventana._tick_ui()

    assert ventana.lbl_conexion.text() == "SIN CONEXIÓN"
    assert ventana._banner_clave == "telemetria_sin_conexion"
    assert "No se reciben datos de campo" in ventana.banner.lbl_texto.text()


def test_hmi_series_grafica_y_ventana_temporal(hmi_window):
    ventana, _, bridge = hmi_window

    ahora = time.time()
    bridge.emitir_telemetria(
        {
            "timestamp": ahora,
            "humedad_suelo": 52.5,
            "temperatura": 27.2,
            "humedad_ambiente": 64.0,
            "bomba_activa": False,
        }
    )
    ventana._refrescar_grafica(force=True)

    assert len(ventana._puntos_visibles) >= 1
    assert ventana._serie_actual == "humedad_suelo"

    ventana.combo_series.setCurrentIndex(1)
    assert ventana._serie_actual == "temperatura"

    ventana.combo_ventana.setCurrentIndex(2)
    assert ventana._ventana_segundos == 900


def test_hmi_kpis_con_repositorio(hmi_window, tmp_path):
    ventana, controlador, _ = hmi_window
    repo = RepositorioOperativo(str(tmp_path / "hmi_kpi.db"))
    repo.guardar_o_actualizar_zona(controlador.zona)
    repo.guardar_evento(
        EventoRiego(
            zona_id=controlador.zona.zona_id,
            duracion_segundos=10,
            volumen_ml=250.0,
            origen="AUTO_PREDICTIVO",
            motivo="Prueba KPI",
        )
    )

    ventana.repositorio = repo
    ventana._actualizar_kpis()

    assert ventana.kpi_riegos.lbl_valor.text() == "1"
    assert "250" in ventana.kpi_volumen.lbl_valor.text()
    assert "min" in ventana.kpi_ultimo.lbl_valor.text()


def test_hmi_bitacora_filtros_y_colapso(hmi_window):
    ventana, _, _ = hmi_window

    ventana._log_mensaje("Evento de riego de prueba", "RIEGO", "ok")
    ventana.combo_filtro_log.setCurrentText("Riego")
    texto_riego = ventana.txt_log.toPlainText()
    assert "Evento de riego de prueba" in texto_riego
    assert "Panel HMI inicializado" not in texto_riego

    ventana.combo_filtro_log.setCurrentText("Todos")
    assert "Panel HMI inicializado" in ventana.txt_log.toPlainText()

    ventana._set_bitacora_visible(False)
    assert ventana.txt_log.isHidden() is True
    assert ventana.grupo_log.maximumHeight() == 72

    ventana._set_bitacora_visible(True)
    assert ventana.txt_log.isHidden() is False
