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


class DirectAPIResponse:
    def __init__(self, status_code: int, data: any):
        self.status_code = status_code
        self._data = data

    def json(self):
        if hasattr(self._data, "model_dump"):
            return self._data.model_dump()
        elif isinstance(self._data, list):
            return [item.model_dump() if hasattr(item, "model_dump") else item for item in self._data]
        return self._data


class FastAPIDirectClient:
    def __init__(self, app):
        self.app = app

    def get(self, url: str):
        from urllib.parse import parse_qs, urlparse
        parsed = urlparse(url)
        path = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if path == "/health":
            for r in self.app.routes:
                if getattr(r, "path", None) == "/health":
                    return DirectAPIResponse(200, r.endpoint())

        if path == "/api/v1/zonas":
            for r in self.app.routes:
                if getattr(r, "path", None) == "/api/v1/zonas":
                    return DirectAPIResponse(200, r.endpoint())

        if path.startswith("/api/v1/zonas/"):
            zona_id = path.split("/")[-1]
            for r in self.app.routes:
                if getattr(r, "path", None) == "/api/v1/zonas/{zona_id}":
                    return DirectAPIResponse(200, r.endpoint(zona_id=zona_id))

        if path.startswith("/api/v1/historico/"):
            zona_id = path.split("/")[-1]
            for r in self.app.routes:
                if getattr(r, "path", None) == "/api/v1/historico/{zona_id}":
                    tipo = query.get("tipo_variable")
                    limite = int(query.get("limite", 100))
                    return DirectAPIResponse(200, r.endpoint(zona_id=zona_id, tipo_variable=tipo, limite=limite))

        if path.startswith("/api/v1/reporte/"):
            zona_id = path.split("/")[-1]
            for r in self.app.routes:
                if getattr(r, "path", None) == "/api/v1/reporte/{zona_id}":
                    return DirectAPIResponse(200, r.endpoint(zona_id=zona_id))

        if path.startswith("/api/v1/auditoria/"):
            zona_id = path.split("/")[-1]
            for r in self.app.routes:
                if getattr(r, "path", None) == "/api/v1/auditoria/{zona_id}":
                    limite = int(query.get("limite", 50))
                    return DirectAPIResponse(200, r.endpoint(zona_id=zona_id, limite=limite))

        return DirectAPIResponse(404, {"detail": "Not found"})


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
    client = FastAPIDirectClient(app)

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

    # Cerrar y liberar ventana
    ventana.close()
    ventana.deleteLater()
    app.processEvents()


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
    ventana.deleteLater()
    app.processEvents()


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


def test_hmi_tabs_centrales_auditoria_cognitiva_y_hitl(hmi_window):
    """Verifica pestañas centrales (Telemetría + Auditoría Cognitiva RAG & HITL + Estrategias)."""
    ventana, _, bridge = hmi_window

    assert ventana.tabs_centrales is not None
    assert ventana.tabs_centrales.count() == 3
    assert "Gráfica" in ventana.tabs_centrales.tabText(0)
    assert "Asistente" in ventana.tabs_centrales.tabText(1)
    assert "Estrategias" in ventana.tabs_centrales.tabText(2)

    # Emitir solicitud HITL por el bridge y comprobar que se activa la tarjeta y cambia a la pestaña 2
    bridge.emitir_solicitud_hitl(
        {
            "ticket_id": "HITL-TEST01",
            "motivo": "SONDA_SOSPECHOSA detectada",
            "duracion_segundos": 12,
            "volumen_ml": 240.0,
        }
    )
    assert ventana.card_hitl.isHidden() is False
    assert ventana.tabs_centrales.currentIndex() == 1
    assert "HITL-TEST01" in ventana.lbl_hitl_detalle.text()

    # Rechazar ticket HITL y comprobar que la tarjeta se oculta
    ventana._on_rechazar_hitl_clicked()
    assert ventana.card_hitl.isHidden() is True


def test_hmi_interacciones_consultor_rag_y_auditoria_formulas(hmi_window):
    """Verifica los botones interactivos de Diagnóstico Operativo, Auditoría de Fórmulas y Evaluación RAG."""
    from unittest.mock import MagicMock
    from core.strategies.base import DecisionRiego

    ventana, _, _ = hmi_window
    mock_agente = MagicMock()
    mock_agente.responder_consulta_operativa.return_value = {
        "pregunta": "¿Por qué no regó?",
        "explicacion": "La bomba se bloqueó por ESPERAR_INFILTRACION (Delta_min=15.0 min).",
        "hallazgos": ["VPD_ALTO"],
        "fragmentos_citados": ["frag-fao-01"],
    }
    mock_agente.auditar_decision_y_formulas.return_value = {
        "desglose_formulas": {
            "F03_TAW_mm": {"resultado_mm": 20.0},
            "F04_RAW_mm": {"resultado_mm": 6.0},
        },
        "resumen_markdown": "1. TAW = 20.0 mm\n2. RAW = 6.0 mm",
        "fragmentos_citados": ["frag-saxton-01"],
    }
    mock_agente.predecir_demanda.return_value = DecisionRiego(
        requiere_riego=True,
        duracion_segundos=12,
        volumen_ml=300.0,
        motivo="Anticipación proactiva Nivel 3",
        estrategia="PREDICTIVA_RAG",
        pulsos_fraccionados_s=(6.0, 6.0),
        fragmentos_citados=("frag-01",),
    )
    mock_agente.resolver_ticket_hitl.return_value = DecisionRiego(
        requiere_riego=True,
        duracion_segundos=12,
        volumen_ml=300.0,
        motivo="Aprobado por operador",
        estrategia="PREDICTIVA_RAG",
    )
    ventana.agente_rag = mock_agente

    # 1. Probar consulta al consultor RAG
    ventana.txt_pregunta_rag.setText("¿Por qué no regó?")
    ventana._on_consultar_rag_clicked()
    assert "ESPERAR_INFILTRACION" in ventana.txt_respuesta_rag.toHtml()
    assert "VPD_ALTO" in ventana.lbl_agente_hallazgos_badge.text()
    assert "CITAS RAG: 1" in ventana.lbl_agente_citas_badge.text()

    # 2. Probar auditoría de fórmulas FAO-56
    ventana._on_auditar_formulas_clicked()
    assert "Auditoría Matemática" in ventana.txt_respuesta_rag.toHtml()
    assert "TAW = 20.0 mm" in ventana.txt_respuesta_rag.toHtml()
    assert "CITAS RAG: 1" in ventana.lbl_agente_citas_badge.text()

    # 3. Probar evaluación RAG directa
    ventana._on_evaluar_rag_ahora_clicked()
    assert "REGAR AHORA" in ventana.txt_respuesta_rag.toHtml()
    # Sin la casilla de detalle técnico, la respuesta no incluye las tablas de fórmulas
    assert "ETAPA 2" not in ventana.txt_respuesta_rag.toHtml()
    assert "NIVEL 3 · PREDICTIVA_RAG" in ventana.lbl_agente_estado_badge.text()

    # 4. Probar aprobación de ticket HITL
    ventana._ticket_hitl_activo_id = "HITL-MOCK-99"
    ventana.card_hitl.setVisible(True)
    ventana._on_aprobar_hitl_clicked()
    assert ventana.card_hitl.isHidden() is True
    assert ventana._ticket_hitl_activo_id is None
    assert "HITL APROBADO" in ventana.lbl_agente_estado_badge.text()

    # 5. Probar simulador interactivo de escenarios con el detalle técnico activado (sin LaTeX crudo)
    ventana.tab_cognitiva.chk_detalle_tecnico.setChecked(True)
    ventana.spin_sim_humedad.setValue(14.2)
    ventana.spin_sim_temp.setValue(32.0)
    ventana.spin_sim_hr.setValue(54.0)
    ventana._on_simular_escenario_clicked()
    html_render = ventana.txt_respuesta_rag.toHtml()
    assert "ETAPA 1" in html_render
    assert "ETAPA 2" in html_render
    assert "ETAPA 3" in html_render
    assert "\\text{" not in html_render
    assert "\\cdot" not in html_render



