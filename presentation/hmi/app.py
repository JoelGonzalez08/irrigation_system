"""Panel HMI en PySide6 y PyQtGraph para supervisión y control del cultivo en tiempo real.

Actúa como coordinador ligero de la estación SCADA, delegando pestañas centrales,
paneles laterales/bitácora y formateo de reportes en módulos independientes.
"""

from __future__ import annotations

import math
import re
import os
import sys
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

_raiz_proyecto = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if _raiz_proyecto not in sys.path:
    sys.path.insert(0, _raiz_proyecto)

from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from core.state_machine import ControladorRiego
from core.strategies import (
    EstrategiaPredictiva,
    EstrategiaProgramadaHorario,
    EstrategiaUmbralFija,
)
from infrastructure.persistence import RepositorioOperativo

try:
    from .components import (
        Banner,
        BarraHumedad,
        PanelAccion,
        nombre_estrategia,
        BitacoraPanelWidget,
        ControlPanelWidget,
        KpiTile,
        MetricCard,
        StatusBadge,
        Toast,
    )
    from .tabs import (
        CognitiveAuditTabWidget,
        GAP_GRAFICA_S,
        MAX_PUNTOS_GRAFICA,
        SERIES,
        StrategiesTabWidget,
        TelemetryTabWidget,
    )
    from .theme import COLORS, construir_estilo
    from .workers import TelemetriaSignalBridge
except ImportError:
    from presentation.hmi.components import (
        Banner,
        BarraHumedad,
        PanelAccion,
        nombre_estrategia,
        BitacoraPanelWidget,
        ControlPanelWidget,
        KpiTile,
        MetricCard,
        StatusBadge,
        Toast,
    )
    from presentation.hmi.tabs import (
        CognitiveAuditTabWidget,
        GAP_GRAFICA_S,
        MAX_PUNTOS_GRAFICA,
        SERIES,
        StrategiesTabWidget,
        TelemetryTabWidget,
    )
    from presentation.hmi.theme import COLORS, construir_estilo
    from presentation.hmi.workers import TelemetriaSignalBridge

pg.setConfigOption("background", COLORS["surface"])
pg.setConfigOption("foreground", COLORS["text"])
pg.setConfigOption("antialias", True)

ORG_NAME = "RiegoPredictivo"
APP_NAME_HMI = "HMI-Dashboard"

UMBRAL_TELEMETRIA_ESTABLE_S = 8.0
UMBRAL_TELEMETRIA_OBSOLETA_S = 20.0

ETIQUETAS_FSM = {
    "INICIALIZANDO": "INICIALIZANDO",
    "MODO_AUTOMATICO": "AUTOMÁTICO",
    "MODO_MANUAL": "MANUAL",
    "MODO_DEGRADADO": "DEGRADADO",
    "FALLO_TELEMETRIA": "FALLO TELEMETRÍA",
    "FALLO_ACTUADOR": "FALLO ACTUADOR",
    "PARADA_EMERGENCIA": "EMERGENCIA",
    "FALLO_PERSISTENCIA": "FALLO PERSISTENCIA",
    "FALLO_MOTOR_PREDICTIVO": "FALLO PREDICTIVO",
    "APAGADO": "APAGADO",
}


class IrrigationHMIMainWindow(QtWidgets.QMainWindow):
    """Ventana principal coordinadora del dashboard de monitoreo y control ciberfísico."""

    def __init__(
        self,
        controlador: ControladorRiego,
        bridge_senales: Optional[TelemetriaSignalBridge] = None,
        repositorio: Optional[RepositorioOperativo] = None,
        agente_rag: Optional[object] = None,
    ):
        super().__init__()
        self.controlador = controlador
        self.bridge = bridge_senales or TelemetriaSignalBridge(controlador)
        self.repositorio = repositorio
        self.zona = controlador.zona
        self.agente_rag = agente_rag

        self._temperatura_actual: float = 28.0
        self._humedad_ambiente_actual: float = 65.0
        self._settings = QtCore.QSettings(ORG_NAME, APP_NAME_HMI)
        self._ultima_telemetria_mono: Optional[float] = None
        self._ultima_telemetria_dt: Optional[datetime] = None
        self._nivel_conexion = ""
        self._humedad_actual: Optional[float] = None
        self._humedad_anterior: Optional[float] = None
        self._min_sesion: Optional[float] = None
        self._max_sesion: Optional[float] = None
        self._banner_clave = ""
        self._banner_ack = ""
        self._estado_cache: dict = {}
        self._eventos_sesion: List[dict] = []
        self._ultimo_riego_sesion_dt: Optional[datetime] = None
        self._bomba_nodo: bool = False

        self.setWindowTitle(f"Sistema IoT de Riego Predictivo - {self.zona.nombre_zona}")
        self.setMinimumSize(1180, 720)
        self.resize(1360, 840)
        self._restaurar_geometria()

        self.setStyleSheet(construir_estilo())
        self._construir_interfaz()
        self._crear_menus()
        self._crear_barra_estado()
        self._aplicar_preferencias()
        self._conectar_senales()
        self._configurar_timers()

        self._sincronizar_controles(actualizar_estrategia=True)
        self._actualizar_conexion()
        self._actualizar_banner()
        self._actualizar_kpis()
        self._refrescar_grafica()

        if self.controlador and hasattr(self.controlador, "estrategia_activa"):
            est = self.controlador.estrategia_activa
            if hasattr(est, "agente_predictivo") and est.agente_predictivo is not None:
                self.agente_rag = est.agente_predictivo
                self.tab_cognitiva.ejecutar_flujo_completo(registrar_log=False)

        self._log_mensaje("Panel HMI inicializado.", "SISTEMA")
        self._log_mensaje(f"Zona {self.zona.zona_id} · {self.zona.nombre_zona}", "SISTEMA")

    # --- Propiedades puente de compatibilidad con pruebas y herramientas ---
    @property
    def _puntos_visibles(self):
        return self.tab_telemetria._puntos_visibles

    @property
    def _serie_actual(self) -> str:
        return self.tab_telemetria._serie_actual

    @property
    def _ventana_segundos(self) -> int:
        return self.tab_telemetria._ventana_segundos

    @property
    def _series(self):
        return self.tab_telemetria._series

    @property
    def _ticket_hitl_activo_id(self) -> Optional[str]:
        return self.tab_cognitiva._ticket_hitl_activo_id

    @_ticket_hitl_activo_id.setter
    def _ticket_hitl_activo_id(self, value: Optional[str]):
        self.tab_cognitiva._ticket_hitl_activo_id = value

    def _construir_interfaz(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        raiz = QtWidgets.QVBoxLayout(central)
        raiz.setContentsMargins(14, 10, 14, 8)
        raiz.setSpacing(8)

        raiz.addLayout(self._construir_barra_superior())

        self.banner = Banner()
        self.banner.cerrado.connect(self._on_banner_cerrado)
        raiz.addWidget(self.banner)

        raiz.addLayout(self._construir_resumen())

        cuerpo = QtWidgets.QHBoxLayout()
        cuerpo.setSpacing(10)
        col_metricas = self._construir_columna_metricas()
        col_metricas.setMinimumWidth(205)
        col_metricas.setMaximumWidth(230)
        cuerpo.addWidget(col_metricas, 0)
        cuerpo.addWidget(self._construir_tabs_centrales(), 1)

        self.panel_control = ControlPanelWidget(self.zona)
        self.panel_control.setMinimumWidth(215)
        self.panel_control.setMaximumWidth(245)
        cuerpo.addWidget(self.panel_control, 0)
        raiz.addLayout(cuerpo, 1)

        self.panel_bitacora = BitacoraPanelWidget()
        raiz.addWidget(self.panel_bitacora)

        self._enlazar_aliases_widgets()
        self.toast = Toast(self)

    def _enlazar_aliases_widgets(self):
        """Expone referencias directas a controles internos para mantener API pública estable."""
        self.plot_widget = self.tab_telemetria.plot_widget
        self.combo_series = self.tab_telemetria.combo_series
        self.combo_ventana = self.tab_telemetria.combo_ventana
        self.lbl_ultimo_dato = self.tab_telemetria.lbl_ultimo_dato

        self.txt_pregunta_rag = self.tab_cognitiva.txt_pregunta_rag
        self.txt_respuesta_rag = self.tab_cognitiva.txt_respuesta_rag
        self.lbl_agente_estado_badge = self.tab_cognitiva.lbl_agente_estado_badge
        self.lbl_agente_hallazgos_badge = self.tab_cognitiva.lbl_agente_hallazgos_badge
        self.lbl_agente_citas_badge = self.tab_cognitiva.lbl_agente_citas_badge
        self.card_hitl = self.tab_cognitiva.card_hitl
        self.lbl_hitl_detalle = self.tab_cognitiva.lbl_hitl_detalle
        self.spin_sim_humedad = self.tab_cognitiva.spin_sim_humedad
        self.spin_sim_temp = self.tab_cognitiva.spin_sim_temp
        self.spin_sim_hr = self.tab_cognitiva.spin_sim_hr

        self.btn_toggle_modo = self.panel_control.btn_toggle_modo
        self.combo_estrategia = self.panel_control.combo_estrategia
        self.spin_duracion_manual = self.panel_control.spin_duracion_manual
        self.btn_regar_manual = self.panel_control.btn_regar_manual
        self.btn_detener_riego = self.panel_control.btn_detener_riego
        self.btn_emergencia = self.panel_control.btn_emergencia
        self.btn_reset_emergencia = self.panel_control.btn_reset_emergencia

        self.grupo_log = self.panel_bitacora
        self.combo_filtro_log = self.panel_bitacora.combo_filtro_log
        self.chk_autoscroll = self.panel_bitacora.chk_autoscroll
        self.txt_log = self.panel_bitacora.txt_log

    def _construir_barra_superior(self) -> QtWidgets.QHBoxLayout:
        barra = QtWidgets.QHBoxLayout()
        barra.setContentsMargins(0, 0, 0, 0)
        barra.setSpacing(10)

        bloque_titulo = QtWidgets.QVBoxLayout()
        bloque_titulo.setSpacing(2)
        self.lbl_titulo = QtWidgets.QLabel(f"RIEGO DEL CULTIVO · {self.zona.especie.upper()}")
        self.lbl_titulo.setObjectName("tituloApp")
        self.lbl_subtitulo = QtWidgets.QLabel(
            f"{self.zona.nombre_zona}  ·  Etapa del cultivo: {self.zona.etapa_fenologica.lower()}"
        )
        self.lbl_subtitulo.setObjectName("subtituloApp")
        bloque_titulo.addWidget(self.lbl_titulo)
        bloque_titulo.addWidget(self.lbl_subtitulo)

        barra.addLayout(bloque_titulo)
        barra.addStretch(1)

        self.lbl_conexion = StatusBadge("SIN DATOS", "offline")
        self.lbl_modo_badge = StatusBadge("MODO AUTOMÁTICO", "ok")
        self.lbl_estrategia_badge = StatusBadge("—", "info")
        # Estado interno de la máquina de estados: solo se muestra cuando hay un fallo
        self.lbl_estado_fsm = StatusBadge("", "neutral")
        self.lbl_estado_fsm.setVisible(False)

        for badge in (self.lbl_conexion, self.lbl_modo_badge, self.lbl_estrategia_badge, self.lbl_estado_fsm):
            barra.addWidget(badge)
        return barra

    def _construir_resumen(self) -> QtWidgets.QHBoxLayout:
        """Franja principal: humedad del suelo, qué hará el sistema y riegos del día."""
        franja = QtWidgets.QHBoxLayout()
        franja.setSpacing(8)

        self.card_humedad = MetricCard("HUMEDAD DEL SUELO", "-- %", COLORS["blue"], tamano_valor=34)
        self.barra_humedad = BarraHumedad(self.zona.hc, self.zona.h_min, self.zona.h_max)
        self.card_humedad.layout().insertWidget(2, self.barra_humedad)
        self.card_humedad.setMinimumWidth(300)
        franja.addWidget(self.card_humedad, 3)

        self.panel_accion = PanelAccion()
        franja.addWidget(self.panel_accion, 4)

        columna_kpi = QtWidgets.QVBoxLayout()
        columna_kpi.setSpacing(6)
        self.kpi_riegos = KpiTile("Riegos hoy", "—", "sin registros")
        self.kpi_volumen = KpiTile("Agua hoy", "—", "consumo acumulado")
        self.kpi_ultimo = KpiTile("Último riego", "—", "sin registros")
        fila_kpi = QtWidgets.QHBoxLayout()
        fila_kpi.setSpacing(6)
        fila_kpi.addWidget(self.kpi_riegos, 1)
        fila_kpi.addWidget(self.kpi_volumen, 1)
        columna_kpi.addLayout(fila_kpi)
        columna_kpi.addWidget(self.kpi_ultimo)
        franja.addLayout(columna_kpi, 3)
        return franja

    def _construir_columna_metricas(self) -> QtWidgets.QScrollArea:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )

        contenedor = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(contenedor)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.card_bomba = MetricCard("BOMBA", "APAGADA", COLORS["overlay"])
        self.card_temperatura = MetricCard("TEMPERATURA", "-- °C", COLORS["peach"])
        self.card_hum_amb = MetricCard("HUMEDAD DEL AIRE", "-- %", COLORS["teal"])
        self.card_luz = MetricCard("LUZ", "-- lx", COLORS["yellow"])

        for tarjeta in (self.card_bomba, self.card_temperatura, self.card_hum_amb, self.card_luz):
            layout.addWidget(tarjeta)
        layout.addStretch(1)
        scroll.setWidget(contenedor)
        return scroll

    def _construir_tabs_centrales(self) -> QtWidgets.QTabWidget:
        self.tabs_centrales = QtWidgets.QTabWidget()
        self.tabs_centrales.setDocumentMode(False)
        self.tabs_centrales.setUsesScrollButtons(False)

        self.tab_telemetria = TelemetryTabWidget(self.zona)
        self.tab_cognitiva = CognitiveAuditTabWidget(
            zona=self.zona,
            estado_vivo_fn=self._obtener_estado_vivo_cognitivo,
            obtener_agente_fn=self._obtener_o_crear_agente_rag,
            inyectar_simulacion_fn=self._inyectar_simulacion,
            ejecutar_actuador_hitl_fn=self._ejecutar_pulso_hitl,
            cambiar_a_tab_fn=lambda: self.tabs_centrales.setCurrentIndex(1),
            notificar_fn=self._mostrar_toast,
            log_fn=self._log_mensaje,
        )
        self.tab_estrategias = StrategiesTabWidget(self.zona)

        self.tabs_centrales.addTab(self.tab_telemetria, "Gráfica en vivo")
        self.tabs_centrales.addTab(self.tab_cognitiva, "Asistente y auditoría")
        self.tabs_centrales.addTab(self.tab_estrategias, "Estrategias y fórmulas")
        return self.tabs_centrales

    def _crear_menus(self):
        barra = self.menuBar()
        barra.setNativeMenuBar(False)

        archivo = barra.addMenu("&Archivo")
        for texto, shortcut, handler in (
            ("Exportar gráfica (PNG)...", "Ctrl+Shift+G", self.tab_telemetria.exportar_png),
            ("Exportar serie (CSV)...", "Ctrl+Shift+C", self.tab_telemetria.exportar_csv),
            ("Exportar bitácora...", "Ctrl+Shift+L", self.panel_bitacora.exportar),
        ):
            act = QtGui.QAction(texto, self)
            act.setShortcut(QtGui.QKeySequence(shortcut))
            act.triggered.connect(handler)
            archivo.addAction(act)

        archivo.addSeparator()
        salir = QtGui.QAction("Salir", self)
        salir.setShortcut(QtGui.QKeySequence("Ctrl+Q"))
        salir.triggered.connect(self.close)
        archivo.addAction(salir)

        ver = barra.addMenu("&Ver")
        self.act_pausa = QtGui.QAction("Pausar gráfica", self, checkable=True)
        self.act_pausa.setShortcut(QtGui.QKeySequence("Ctrl+P"))
        self.act_pausa.toggled.connect(self.tab_telemetria.set_pausa)
        ver.addAction(self.act_pausa)

        limpiar = QtGui.QAction("Limpiar gráfica", self)
        limpiar.setShortcut(QtGui.QKeySequence("Ctrl+L"))
        limpiar.triggered.connect(self.tab_telemetria.limpiar_grafica)
        ver.addAction(limpiar)

        self.act_bitacora = QtGui.QAction("Mostrar bitácora", self, checkable=True)
        self.act_bitacora.setChecked(True)
        self.act_bitacora.toggled.connect(self._set_bitacora_visible)
        ver.addAction(self.act_bitacora)

        ver.addSeparator()
        self.act_pantalla_completa = QtGui.QAction("Pantalla completa", self, checkable=True)
        self.act_pantalla_completa.setShortcut(QtGui.QKeySequence("F11"))
        self.act_pantalla_completa.toggled.connect(self._toggle_pantalla_completa)
        ver.addAction(self.act_pantalla_completa)

        ayuda = barra.addMenu("A&yuda")
        atajos = QtGui.QAction("Atajos de teclado", self)
        atajos.setShortcut(QtGui.QKeySequence("F1"))
        atajos.triggered.connect(self._mostrar_atajos)
        ayuda.addAction(atajos)

        acerca = QtGui.QAction("Acerca del panel", self)
        acerca.triggered.connect(self._mostrar_acerca)
        ayuda.addAction(acerca)

    def _crear_barra_estado(self):
        barra = self.statusBar()
        barra.setSizeGripEnabled(True)
        self.lbl_status_conexion = QtWidgets.QLabel("Telemetría: sin datos")
        self.lbl_status_actualizacion = QtWidgets.QLabel("Última lectura: —")
        self.lbl_status_reloj = QtWidgets.QLabel("")
        barra.addWidget(self.lbl_status_conexion, 1)
        barra.addPermanentWidget(self.lbl_status_actualizacion)
        barra.addPermanentWidget(self.lbl_status_reloj)

    def _configurar_timers(self):
        self._timer_ui = QtCore.QTimer(self)
        self._timer_ui.setInterval(1000)
        self._timer_ui.timeout.connect(self._tick_ui)
        self._timer_ui.start()

        self._timer_grafica = QtCore.QTimer(self)
        self._timer_grafica.setInterval(1000)
        self._timer_grafica.timeout.connect(lambda: self._refrescar_grafica())
        self._timer_grafica.start()

        self._timer_kpi = QtCore.QTimer(self)
        self._timer_kpi.setInterval(15000)
        self._timer_kpi.timeout.connect(self._actualizar_kpis)
        self._timer_kpi.start()

    def _conectar_senales(self):
        self.btn_toggle_modo.clicked.connect(self._on_toggle_modo_clicked)
        self.combo_estrategia.currentIndexChanged.connect(self._on_estrategia_changed)
        self.btn_regar_manual.clicked.connect(self._on_regar_manual_clicked)
        self.btn_detener_riego.clicked.connect(self._on_detener_riego_clicked)
        self.btn_emergencia.clicked.connect(self._on_emergencia_clicked)
        self.btn_reset_emergencia.clicked.connect(self._on_reset_emergencia_clicked)

        self.tab_telemetria.notificacion.connect(lambda msg, niv: self._mostrar_toast(msg, niv))
        self.tab_telemetria.bitacora_evento.connect(self._log_mensaje)
        self.tab_telemetria.limpieza_solicitada.connect(self._on_grafica_limpiada)
        self.tab_telemetria.pausa_cambiada.connect(self._on_pausa_grafica_cambiada)

        self.panel_bitacora.notificacion.connect(lambda msg, niv: self._mostrar_toast(msg, niv))
        self.panel_bitacora.visibilidad_cambiada.connect(self._on_bitacora_visibilidad)

        self.tab_estrategias.estrategia_solicitada.connect(self._seleccionar_estrategia_por_nombre)
        self.tab_estrategias.refresco_solicitado.connect(self._actualizar_panel_estrategias)

        self.bridge.telemetria_recibida.connect(self.actualizar_telemetria)
        self.bridge.estado_cambiado.connect(self.actualizar_estado_fsm)
        self.bridge.evento_riego_registrado.connect(self.registrar_evento_riego_gui)
        self.bridge.alerta_emergencia.connect(self.mostrar_alerta_emergencia)

        self.tabs_centrales.currentChanged.connect(self._on_tab_central_changed)
        if hasattr(self.bridge, "solicitud_hitl"):
            self.bridge.solicitud_hitl.connect(self.tab_cognitiva.mostrar_tarjeta_hitl)
        if hasattr(self.bridge, "respuesta_consultor_rag"):
            self.bridge.respuesta_consultor_rag.connect(self.tab_cognitiva.mostrar_respuesta_rag)

    def _restaurar_geometria(self):
        geometria = self._settings.value("geometria")
        if geometria:
            self.restoreGeometry(geometria)
        else:
            self.resize(1280, 820)

    def _aplicar_preferencias(self):
        serie = self._settings.value("serie", "humedad_suelo", type=str)
        indice_serie = self.combo_series.findData(serie)
        if indice_serie >= 0:
            self.combo_series.setCurrentIndex(indice_serie)

        ventana = self._settings.value("ventana", 300, type=int)
        indice_ventana = self.combo_ventana.findData(ventana)
        if indice_ventana >= 0:
            self.combo_ventana.setCurrentIndex(indice_ventana)

        filtro = self._settings.value("filtro_log", "Todos", type=str)
        indice_filtro = self.combo_filtro_log.findText(filtro)
        if indice_filtro >= 0:
            self.combo_filtro_log.setCurrentIndex(indice_filtro)

        autoscroll = self._settings.value("autoscroll", True, type=bool)
        self.chk_autoscroll.setChecked(bool(autoscroll))

        bitacora_visible = self._settings.value("bitacora_visible_v2", False, type=bool)
        self._set_bitacora_visible(bool(bitacora_visible))

        self.tab_telemetria._serie_actual = self.combo_series.currentData()
        self.tab_telemetria._ventana_segundos = int(self.combo_ventana.currentData())
        self.tab_telemetria.cambiar_serie_visual()

    def _guardar_preferencias(self):
        self._settings.setValue("geometria", self.saveGeometry())
        self._settings.setValue("serie", self._serie_actual)
        self._settings.setValue("ventana", self._ventana_segundos)
        self._settings.setValue("filtro_log", self.combo_filtro_log.currentText())
        self._settings.setValue("autoscroll", self.chk_autoscroll.isChecked())
        self._settings.setValue("bitacora_visible_v2", self.panel_bitacora._bitacora_visible)
        self._settings.sync()

    # --- Utilidades de formato y cálculo ---
    @staticmethod
    def _numero(valor) -> Optional[float]:
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            return None
        return numero if math.isfinite(numero) else None

    @staticmethod
    def _timestamp(valor) -> float:
        if isinstance(valor, (int, float)):
            return float(valor)
        if isinstance(valor, str):
            try:
                fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=timezone.utc)
                return fecha.timestamp()
            except ValueError:
                pass
        return time.time()

    @staticmethod
    def _formatear_volumen(volumen_ml: float) -> str:
        return f"{volumen_ml / 1000.0:.2f} L" if volumen_ml >= 1000.0 else f"{volumen_ml:.0f} ml"

    @staticmethod
    def _formatear_minutos(minutos: float) -> str:
        if minutos >= 999999.0:
            return "Sin registros"
        if minutos < 60.0:
            return f"{minutos:.0f} min"
        if minutos < 1440.0:
            return f"{minutos / 60.0:.1f} h"
        return f"{minutos / 1440.0:.1f} d"

    @staticmethod
    def _fecha_local(valor) -> Optional[datetime]:
        if not valor:
            return None
        try:
            fecha = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
            return fecha.astimezone() if fecha.tzinfo is not None else fecha
        except ValueError:
            return None

    # --- Actualización de telemetría, estado y KPIs ---
    def actualizar_telemetria(self, data: dict):
        """Actualiza tarjetas y series con la telemetría entrante, sin evaluar reglas."""
        if not isinstance(data, dict):
            return

        timestamp = self._timestamp(data.get("timestamp"))
        humedad = self._numero(data.get("humedad_suelo"))
        temperatura = self._numero(data.get("temperatura"))
        humedad_ambiente = self._numero(data.get("humedad_ambiente"))
        luz = self._numero(data.get("luminosidad"))
        rpm = self._numero(data.get("rpm_estimadas"))
        pwm = self._numero(data.get("pwm_pct"))
        bomba = data.get("bomba_activa")
        if bomba is None:
            bomba = self.controlador.actuador.estado_actual
        self._bomba_nodo = bool(bomba)

        self._ultima_telemetria_mono = time.monotonic()
        self._ultima_telemetria_dt = datetime.now()
        self.tab_telemetria.agregar_muestra(timestamp, humedad, temperatura, humedad_ambiente)

        if humedad is not None:
            self._humedad_anterior = self._humedad_actual
            self._humedad_actual = humedad
            self._min_sesion = humedad if self._min_sesion is None else min(self._min_sesion, humedad)
            self._max_sesion = humedad if self._max_sesion is None else max(self._max_sesion, humedad)
            self._actualizar_tarjeta_humedad(humedad)

        if temperatura is not None:
            self._temperatura_actual = temperatura
            estado_t = "ok" if 15.0 <= temperatura <= 32.0 else "warn"
            self.card_temperatura.actualizar_valor(
                f"{temperatura:.1f} °C", COLORS["peach"] if estado_t == "ok" else COLORS["yellow"]
            )
            self.card_temperatura.actualizar_estado(estado_t)
            self.card_temperatura.actualizar_detalle("Sensor AHT21")

        if humedad_ambiente is not None:
            self._humedad_ambiente_actual = humedad_ambiente
            estado_h = "ok" if 40.0 <= humedad_ambiente <= 80.0 else "warn"
            self.card_hum_amb.actualizar_valor(
                f"{humedad_ambiente:.1f} %", COLORS["teal"] if estado_h == "ok" else COLORS["yellow"]
            )
            self.card_hum_amb.actualizar_estado(estado_h)
            self.card_hum_amb.actualizar_detalle("Humedad relativa · sensor AHT21")

        if luz is not None:
            # Valores <= 1.5 sin unidad explícita vienen del formato antiguo normalizado [0, 1]
            lux = luz * 25000.0 if luz <= 1.5 and "unidad_luminosidad" not in data and "rpm_estimadas" not in data else luz
            es_dia = lux >= 100.0
            self.card_luz.actualizar_valor(f"{lux:,.0f} lx".replace(",", "."), COLORS["yellow"] if es_dia else COLORS["overlay"])
            self.card_luz.actualizar_estado("ok" if es_dia else "neutral", "DÍA" if es_dia else "NOCHE")
            self.card_luz.actualizar_detalle("Iluminancia · sensor VEML7700")

        if bomba:
            self.card_bomba.actualizar_valor("ENCENDIDA", COLORS["green"])
            self.card_bomba.actualizar_estado("ok", "ACTIVA")
            self.card_bomba.actualizar_detalle(
                f"PWM {pwm:.0f} % · ~{rpm:.0f} rpm estimadas" if rpm else "Bomba de riego en operación"
            )
        else:
            self.card_bomba.actualizar_valor("APAGADA", COLORS["overlay"])
            self.card_bomba.actualizar_estado("neutral", "INACTIVA")
            self.card_bomba.actualizar_detalle("Bomba de riego en reposo")

        self._actualizar_conexion()
        self._actualizar_banner()
        self._sincronizar_controles(actualizar_estrategia=False)
        self._actualizar_panel_accion()

        valores = []
        if humedad is not None:
            valores.append(f"{humedad:.1f} %")
        if temperatura is not None:
            valores.append(f"{temperatura:.1f} °C")
        if humedad_ambiente is not None:
            valores.append(f"{humedad_ambiente:.1f} %")
        self.lbl_ultimo_dato.setText(
            f"Último dato {datetime.now().strftime('%H:%M:%S')}: {' · '.join(valores) if valores else 'sin valores'}"
        )

    def _actualizar_tarjeta_humedad(self, humedad: float):
        if humedad <= self.zona.hc:
            estado, color, texto = "critical", COLORS["red"], "SECO"
        elif humedad < self.zona.h_min:
            estado, color, texto = "warn", COLORS["yellow"], "BAJA"
        elif humedad <= self.zona.h_max:
            estado, color, texto = "ok", COLORS["green"], "ÓPTIMA"
        else:
            estado, color, texto = "warn", COLORS["blue"], "ALTA"

        self.card_humedad.actualizar_valor(f"{humedad:.1f} %", color)
        self.card_humedad.actualizar_estado(estado, texto)
        self.barra_humedad.set_valor(humedad)
        self.card_humedad.actualizar_detalle(
            f"Rango ideal {self.zona.h_min:g}–{self.zona.h_max:g} % · se riega al bajar de {self.zona.hc:g} %"
        )

        tendencia, delta = "→", 0.0
        if self._humedad_anterior is not None:
            delta = humedad - self._humedad_anterior
            tendencia = "↑" if delta > 0.05 else ("↓" if delta < -0.05 else "→")
        self.card_humedad.actualizar_stats(
            f"Mín {self._min_sesion:.1f} % · Máx {self._max_sesion:.1f} % · {tendencia} {delta:+.1f}"
        )

    def _mostrar_estado_fsm(self, estado_nombre: str, subestado: str = "—"):
        """Muestra la insignia de estado interno solo cuando indica un fallo o modo degradado."""
        nivel = self._nivel_estado(estado_nombre)
        self.lbl_estado_fsm.set_nivel(ETIQUETAS_FSM.get(estado_nombre, estado_nombre), nivel)
        self.lbl_estado_fsm.setToolTip(f"Estado interno: {estado_nombre} · Subestado: {subestado}")
        self.lbl_estado_fsm.setVisible(nivel in ("warn", "critical") and estado_nombre != "PARADA_EMERGENCIA")

    def actualizar_estado_fsm(self, estado_nombre: str, detalle: str):
        self._mostrar_estado_fsm(estado_nombre)
        nivel_log = (
            "critical"
            if estado_nombre in ("PARADA_EMERGENCIA", "FALLO_ACTUADOR")
            else "warn"
            if estado_nombre in ("MODO_DEGRADADO", "FALLO_TELEMETRIA", "FALLO_PERSISTENCIA")
            else "info"
        )
        self._log_mensaje(f"Transición a {ETIQUETAS_FSM.get(estado_nombre, estado_nombre)}: {detalle}", "FSM", nivel_log)
        self._sincronizar_controles(actualizar_estrategia=True)
        self._actualizar_banner()

    def registrar_evento_riego_gui(self, ev: dict):
        volumen = self._numero(ev.get("volumen_ml")) or 0.0
        duracion = ev.get("duracion_segundos", 0)
        ahora_local = datetime.now()
        self._ultimo_riego_sesion_dt = ahora_local
        ev_copia = dict(ev)
        ev_copia.setdefault("fecha_hora", ahora_local.isoformat())
        self._eventos_sesion.append(ev_copia)
        self._log_mensaje(
            f"Riego {ev.get('origen', '—')} · {duracion} s · {self._formatear_volumen(volumen)} · {ev.get('motivo', '')}",
            "RIEGO",
            "ok",
        )
        self._actualizar_kpis()
        self._mostrar_toast("Evento de riego registrado", "ok")

    def mostrar_alerta_emergencia(self, motivo: str):
        self._log_mensaje(f"Parada de emergencia: {motivo}", "ERROR", "critical")
        self._actualizar_banner()
        self._sincronizar_controles(actualizar_estrategia=True)
        self._mostrar_toast("Parada de emergencia activa", "critical", 5000)

    @staticmethod
    def _nivel_estado(estado_nombre: str) -> str:
        if estado_nombre in ("PARADA_EMERGENCIA", "FALLO_ACTUADOR"):
            return "critical"
        if estado_nombre in ("MODO_DEGRADADO", "FALLO_TELEMETRIA", "FALLO_PERSISTENCIA", "FALLO_MOTOR_PREDICTIVO"):
            return "warn"
        return "ok" if estado_nombre in ("MODO_AUTOMATICO", "MODO_MANUAL") else "neutral"

    def _sincronizar_controles(self, actualizar_estrategia: bool = True):
        try:
            estado = self.controlador.obtener_estado_completo()
        except Exception:
            return

        self._estado_cache = estado
        emergencia = estado.get("estado_general") == "PARADA_EMERGENCIA"
        manual = bool(estado.get("modo_manual"))
        riego_activo = bool(estado.get("estado_riego"))
        bomba_activa = bool(estado.get("bomba_activa"))

        if emergencia:
            self.lbl_modo_badge.set_nivel("PARADA DE EMERGENCIA", "critical")
            self.btn_toggle_modo.setText("Sistema en emergencia")
        elif manual:
            self.lbl_modo_badge.set_nivel("MODO MANUAL", "warn")
            self.btn_toggle_modo.setText("Cambiar a Modo Automático")
        else:
            self.lbl_modo_badge.set_nivel("MODO AUTOMÁTICO", "ok")
            self.btn_toggle_modo.setText("Cambiar a Modo Manual")

        self.btn_toggle_modo.setEnabled(not emergencia)
        subestado = estado.get("subestado_manual") or estado.get("subestado_auto") or "—"
        self.lbl_modo_badge.setToolTip(f"Subestado: {subestado}")

        estado_nombre = str(estado.get("estado_general", ""))
        self._mostrar_estado_fsm(estado_nombre, subestado)

        manual_activo = manual and not emergencia
        self.spin_duracion_manual.setEnabled(manual_activo)
        self.btn_regar_manual.setEnabled(manual_activo and not riego_activo)
        self.btn_detener_riego.setEnabled(manual_activo and (riego_activo or bomba_activa))
        self.panel_control.lbl_ayuda_manual.setVisible(not manual and not emergencia)
        self.btn_emergencia.setEnabled(not emergencia)
        self.btn_reset_emergencia.setEnabled(emergencia)

        estrategia = str(estado.get("estrategia_activa", ""))
        self.lbl_estrategia_badge.set_nivel(f"ESTRATEGIA: {nombre_estrategia(estrategia).upper()}", "info")
        self.lbl_estrategia_badge.setToolTip(f"Identificador interno: {estrategia}")

        if (
            actualizar_estrategia
            and not self.combo_estrategia.hasFocus()
            and not self.combo_estrategia.view().isVisible()
        ):
            indice = self.combo_estrategia.findData(estrategia)
            if indice >= 0 and indice != self.combo_estrategia.currentIndex():
                self.combo_estrategia.blockSignals(True)
                self.combo_estrategia.setCurrentIndex(indice)
                self.combo_estrategia.blockSignals(False)

    def _actualizar_conexion(self):
        if self._ultima_telemetria_mono is None:
            nivel, texto, detalle = "offline", "SIN DATOS", "esperando nodo"
        else:
            edad = max(0.0, time.monotonic() - self._ultima_telemetria_mono)
            if edad <= UMBRAL_TELEMETRIA_ESTABLE_S:
                nivel, texto = "ok", "EN LÍNEA"
            elif edad <= UMBRAL_TELEMETRIA_OBSOLETA_S:
                nivel, texto = "warn", "DATOS OBSOLETOS"
            else:
                nivel, texto = "critical", "SIN CONEXIÓN"
            detalle = f"hace {edad:.0f} s"

        if nivel != self._nivel_conexion:
            self._nivel_conexion = nivel
            self.lbl_conexion.set_nivel(texto, nivel)
        self.lbl_status_conexion.setText(f"Telemetría: {texto.lower()} · {detalle}")

        if self._ultima_telemetria_dt is not None:
            edad = max(0.0, time.monotonic() - (self._ultima_telemetria_mono or 0.0))
            self.lbl_status_actualizacion.setText(
                f"Última lectura: {self._ultima_telemetria_dt:%H:%M:%S} (hace {edad:.0f} s)"
            )
        else:
            self.lbl_status_actualizacion.setText("Última lectura: —")

    def _actualizar_banner(self):
        clave, nivel, texto = "", "info", ""
        if self._estado_cache.get("estado_general") == "PARADA_EMERGENCIA":
            motivo = self._estado_cache.get("motivo_emergencia") or "Intervención requerida"
            clave, nivel, texto = f"emergencia:{motivo}", "critical", f"Parada de emergencia activa: {motivo}"
        elif self._nivel_conexion == "critical":
            clave, nivel = "telemetria_sin_conexion", "critical"
            texto = f"No se reciben datos de campo. La última lectura supera los {UMBRAL_TELEMETRIA_OBSOLETA_S:.0f} s."
        elif self._nivel_conexion == "warn":
            clave, nivel = "telemetria_obsoleta", "warn"
            texto = "La telemetría presenta retraso; verifique el enlace con el nodo de campo."
        elif self._humedad_actual is not None and self._humedad_actual <= self.zona.hc:
            clave, nivel = "humedad_critica", "critical"
            texto = f"Humedad del suelo en {self._humedad_actual:.1f} %, por debajo del umbral crítico Hc ({self.zona.hc:.0f} %)."
        elif self._humedad_actual is not None and self._humedad_actual < self.zona.h_min:
            clave, nivel = "humedad_baja", "warn"
            texto = f"Humedad del suelo en {self._humedad_actual:.1f} %, por debajo de la banda óptima ({self.zona.h_min:.0f}–{self.zona.h_max:.0f} %)."

        if not clave:
            self.banner.ocultar()
            self._banner_clave = ""
            self._banner_ack = ""
            return
        if clave != self._banner_clave:
            self._banner_ack = ""
        if clave == self._banner_ack:
            self.banner.ocultar()
            return
        if clave != self._banner_clave or not self.banner.isVisible():
            self.banner.mostrar(texto, nivel)
            self._banner_clave = clave
        else:
            self.banner.lbl_texto.setText(texto)

    def _minutos_desde_ultimo_riego(self) -> float:
        if self._ultimo_riego_sesion_dt is not None:
            return max(0.0, (datetime.now() - self._ultimo_riego_sesion_dt).total_seconds() / 60.0)
        if self.repositorio is not None:
            try:
                return float(self.repositorio.minutos_desde_ultimo_riego(self.zona.zona_id))
            except Exception:
                pass
        return 999999.0

    @staticmethod
    def _motivo_legible(motivo: str, limite: int = 220) -> str:
        """Quita prefijos técnicos como "[Nivel 2 Determinista: REGAR]" del motivo de una decisión."""
        texto = re.sub(r"^(\[[^\]]*\]\s*)+", "", str(motivo or "")).strip()
        texto = re.sub(r"^[A-Z_]{6,}:\s*", "", texto)
        return texto if len(texto) <= limite else texto[: limite - 1] + "…"

    def _actualizar_panel_accion(self):
        """Explica en lenguaje claro qué está haciendo el sistema y por qué."""
        est = self._estado_cache or {}
        rango = f"{self.zona.h_min:g}–{self.zona.h_max:g} %"
        if est.get("estado_general") == "PARADA_EMERGENCIA":
            self.panel_accion.set_texto(
                "Detenido por parada de emergencia.",
                "Revisa la instalación y pulsa «Restablecer Parada» cuando sea seguro.", "critical")
            return
        if self._ultima_telemetria_mono is None:
            self.panel_accion.set_texto(
                "Esperando datos del sensor…", "Comprueba que la placa esté conectada por USB.", "neutral")
            return
        if self._nivel_conexion == "critical":
            self.panel_accion.set_texto(
                "Sin datos recientes del sensor.",
                "No se toman decisiones de riego sin lecturas. Revisa el cable USB o la placa.", "critical")
            return
        if est.get("bomba_activa") or est.get("estado_riego") or self._bomba_nodo:
            self.panel_accion.set_texto("Regando ahora.", "La bomba se apagará sola al terminar el pulso.", "info")
            return
        if est.get("modo_manual"):
            self.panel_accion.set_texto(
                "Modo manual: el sistema no riega por su cuenta.",
                "Usa «Regar ahora» o vuelve a modo automático.", "warn")
            return

        dec = est.get("ultima_decision") or {}
        motivo_crudo = str(dec.get("motivo", ""))
        motivo = self._motivo_legible(motivo_crudo)
        hum = self._humedad_actual
        if "INFILTRACI" in motivo_crudo.upper():
            restante = max(0.0, self.zona.delta_min_min - self._minutos_desde_ultimo_riego())
            if restante >= 0.5:
                self.panel_accion.set_texto(
                    f"Esperando que el agua se infiltre: próximo riego posible en {restante:.0f} min.",
                    f"Entre pulsos se esperan {self.zona.delta_min_min:g} min para no encharcar el suelo.", "info")
            else:
                self.panel_accion.set_texto("Listo para el siguiente pulso de riego.", motivo, "info")
        elif dec.get("requiere_riego"):
            dur = dec.get("duracion_segundos")
            self.panel_accion.set_texto(f"Riego ordenado{f' ({dur} s)' if dur else ''}.", motivo, "info")
        elif motivo_crudo.startswith("Rechazado por guardrail"):
            self.panel_accion.set_texto("Riego bloqueado por seguridad.", motivo, "warn")
        elif hum is not None and hum <= self.zona.hc:
            self.panel_accion.set_texto(
                "La humedad está por debajo del mínimo.", motivo or "Se regará en la próxima evaluación.", "warn")
        elif hum is not None and hum > self.zona.h_max:
            self.panel_accion.set_texto("Suelo con exceso de agua: no se riega.", f"Rango ideal {rango}.", "ok")
        else:
            self.panel_accion.set_texto("No hace falta regar.", f"La humedad está en el rango ideal ({rango}).", "ok")
        self.panel_accion.setToolTip(motivo_crudo)

    def _on_banner_cerrado(self):
        self._banner_ack = self._banner_clave

    def _tick_ui(self):
        self.lbl_status_reloj.setText(datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
        self._actualizar_conexion()
        self._sincronizar_controles(actualizar_estrategia=False)
        self._actualizar_banner()
        self._actualizar_panel_accion()
        self._actualizar_panel_estrategias()

    def _actualizar_kpis(self):
        if self.repositorio is None and not self._eventos_sesion:
            return
        try:
            hoy = datetime.now().date()
            eventos_por_id: Dict[str, dict] = {}
            if self.repositorio is not None:
                for ev in self.repositorio.obtener_eventos_riego(self.zona.zona_id, limite=200):
                    eid = str(ev.get("evento_id") or ev.get("id") or id(ev))
                    eventos_por_id[eid] = ev
            for ev in self._eventos_sesion:
                eid = str(ev.get("evento_id") or ev.get("id") or id(ev))
                eventos_por_id.setdefault(eid, ev)

            eventos_hoy = [
                ev for ev in eventos_por_id.values()
                if (f := self._fecha_local(ev.get("fecha_hora") or ev.get("hora_inicio"))) is not None and f.date() == hoy
            ]
            volumen = sum(float(ev.get("volumen_ml", 0.0)) for ev in eventos_hoy if ev.get("exitoso", 1))
            self.kpi_riegos.set_valor(str(len(eventos_hoy)), "eventos de hoy")
            self.kpi_volumen.set_valor(self._formatear_volumen(volumen), "consumo acumulado")

            minutos = 999999.0
            if self._ultimo_riego_sesion_dt is not None:
                minutos = max(0.0, (datetime.now() - self._ultimo_riego_sesion_dt).total_seconds() / 60.0)
            elif self.repositorio is not None:
                minutos = self.repositorio.minutos_desde_ultimo_riego(self.zona.zona_id)

            if len(eventos_hoy) == 0 and minutos > 1440.0:
                self.kpi_ultimo.set_valor("Sin riegos hoy", "en espera de ciclo")
            else:
                self.kpi_ultimo.set_valor(self._formatear_minutos(minutos), "desde el último evento")
        except Exception:
            for tile in (self.kpi_riegos, self.kpi_volumen, self.kpi_ultimo):
                tile.set_valor("—", "sin datos")

    # --- Acciones de operación y mando ---
    def _on_toggle_modo_clicked(self):
        nuevo_modo = not self.controlador.modo_manual
        try:
            self.controlador.alternar_modo(nuevo_modo)
            self._log_mensaje(f"Modo {'manual' if nuevo_modo else 'automático'} activado por el operador.", "SISTEMA", "ok")
            self._mostrar_toast(f"Modo {'manual' if nuevo_modo else 'automático'} activo", "ok")
            self._sincronizar_controles(actualizar_estrategia=True)
            self._actualizar_banner()
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Error de control", str(error))

    def _on_estrategia_changed(self, index: int):
        if index < 0:
            return
        nombre = self.combo_estrategia.currentData() or self.combo_estrategia.currentText()
        if nombre == "UMBRAL_FIJO":
            estrategia = EstrategiaUmbralFija(umbral_minimo=self.zona.hc, duracion_segundos=self.zona.t_min)
        elif nombre == "PROGRAMADA_HORARIO":
            estrategia = EstrategiaProgramadaHorario()
        else:
            estrategia = EstrategiaPredictiva(agente_predictivo=self._obtener_o_crear_agente_rag())

        self.controlador.establecer_estrategia(estrategia)
        self._log_mensaje(f"Estrategia activa cambiada a {nombre_estrategia(nombre)}.", "SISTEMA", "info")
        self._mostrar_toast(f"Estrategia: {nombre_estrategia(nombre)}", "info")
        self._sincronizar_controles(actualizar_estrategia=False)

    def _on_regar_manual_clicked(self):
        duracion = self.spin_duracion_manual.value()
        volumen = self._formatear_volumen(self.zona.calcular_volumen(duracion))
        respuesta = QtWidgets.QMessageBox.question(
            self,
            "Confirmar riego manual",
            f"¿Activar la bomba durante {duracion} s?\nVolumen estimado: {volumen}",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if respuesta != QtWidgets.QMessageBox.Yes:
            return
        try:
            if self.controlador.ejecutar_ciclo_riego_manual(duracion):
                self._log_mensaje(f"Riego manual enviado: {duracion} s · {volumen}.", "RIEGO", "ok")
                self._mostrar_toast("Comando de riego manual enviado", "ok")
            else:
                self._log_mensaje("El actuador no respondió al comando manual.", "ERROR", "error")
                self._mostrar_toast("El actuador no respondió", "critical")
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Acción bloqueada", str(error))
        self._sincronizar_controles(actualizar_estrategia=False)

    def _on_detener_riego_clicked(self):
        if self.controlador.detener_riego_manual():
            self._log_mensaje("Bomba detenida manualmente.", "RIEGO", "ok")
            self._mostrar_toast("Bomba detenida", "ok")
        else:
            self._log_mensaje("La orden de detención no fue confirmada.", "ERROR", "error")
            self._mostrar_toast("No se pudo confirmar la detención", "critical")
        self._sincronizar_controles(actualizar_estrategia=False)

    def _on_emergencia_clicked(self):
        self.controlador.activar_parada_emergencia("Activada manualmente por el operador desde el panel HMI.")
        self._log_mensaje("Parada de emergencia activada desde el panel.", "ERROR", "critical")
        self._mostrar_toast("Parada de emergencia activa", "critical", 5000)
        self._sincronizar_controles(actualizar_estrategia=True)
        self._actualizar_banner()

    def _on_reset_emergencia_clicked(self):
        respuesta = QtWidgets.QMessageBox.question(
            self,
            "Restablecer parada",
            "¿Confirma que la contingencia fue subsanada y desea restablecer el sistema?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if respuesta != QtWidgets.QMessageBox.Yes:
            return
        self.controlador.resetear_parada_emergencia()
        self._banner_ack = ""
        self._log_mensaje("Parada de emergencia restablecida.", "SISTEMA", "ok")
        self._mostrar_toast("Sistema restablecido", "ok")
        self._sincronizar_controles(actualizar_estrategia=True)
        self._actualizar_banner()

    # --- Delegados de pestañas y paneles ---
    def _mostrar_toast(self, mensaje: str, nivel: str = "info", duracion_ms: int = 3200):
        if hasattr(self, "toast"):
            self.toast.mostrar(mensaje, nivel, duracion_ms)

    def _log_mensaje(self, mensaje: str, categoria: str = "SISTEMA", nivel: str = "info"):
        self.panel_bitacora.log_mensaje(mensaje, categoria, nivel)

    def _set_bitacora_visible(self, visible: bool):
        self.panel_bitacora.set_visible_log(visible)

    def _on_bitacora_visibilidad(self, visible: bool):
        if hasattr(self, "act_bitacora"):
            self.act_bitacora.blockSignals(True)
            self.act_bitacora.setChecked(visible)
            self.act_bitacora.blockSignals(False)

    def _refrescar_grafica(self, force: bool = False):
        self.tab_telemetria.refrescar_grafica(force=force)

    def _on_grafica_limpiada(self):
        self._min_sesion = None
        self._max_sesion = None
        self._humedad_anterior = None

    def _on_pausa_grafica_cambiada(self, activa: bool):
        if hasattr(self, "act_pausa"):
            self.act_pausa.blockSignals(True)
            self.act_pausa.setChecked(activa)
            self.act_pausa.blockSignals(False)

    def _seleccionar_estrategia_por_nombre(self, nombre: str):
        idx = self.combo_estrategia.findData(nombre)
        if idx >= 0:
            self.combo_estrategia.setCurrentIndex(idx)
        self._actualizar_panel_estrategias()

    def _actualizar_panel_estrategias(self):
        self.tab_estrategias.actualizar(
            nombre_activa=self.combo_estrategia.currentData() or self.combo_estrategia.currentText(),
            humedad_actual=self._humedad_actual,
            repositorio=self.repositorio,
        )

    def _on_tab_central_changed(self, index: int):
        if index == 1 and self.agente_rag is not None and "CITAS RAG: 0" in self.lbl_agente_citas_badge.text():
            self.tab_cognitiva.ejecutar_flujo_completo(registrar_log=False)

    def _obtener_estado_vivo_cognitivo(self) -> dict:
        min_ultimo = 120.0
        if self._ultimo_riego_sesion_dt is not None:
            min_ultimo = max(0.0, (datetime.now() - self._ultimo_riego_sesion_dt).total_seconds() / 60.0)
        elif self.repositorio is not None:
            try:
                min_ultimo = float(self.repositorio.minutos_desde_ultimo_riego(self.zona.zona_id))
            except Exception:
                min_ultimo = 120.0
        return {
            "humedad": self._humedad_actual if self._humedad_actual is not None else self.zona.theta_umbral_pct,
            "temperatura": self._temperatura_actual,
            "humedad_ambiente": self._humedad_ambiente_actual,
            "min_desde_riego": min_ultimo,
        }

    def _inyectar_simulacion(self, hum_sim: float, temp_sim: float, hr_sim: float, calidad: str):
        sim_virtual = getattr(self.controlador, "simulador_virtual", None)
        if sim_virtual is not None:
            sim_virtual.forzar_humedad_suelo(hum_sim)
            sim_virtual.temperatura_actual = temp_sim
            sim_virtual.humedad_ambiente_actual = hr_sim
        self.actualizar_telemetria(
            {
                "timestamp": time.time(),
                "humedad_suelo": hum_sim,
                "temperatura": temp_sim,
                "humedad_ambiente": hr_sim,
                "bomba_activa": self.controlador.actuador.estado_actual,
                "calidad": calidad,
            }
        )

    def _ejecutar_pulso_hitl(self, duracion_segundos: int):
        if not self.controlador:
            return
        if hasattr(self.controlador, "ejecutar_riego_aprobado_hitl"):
            self.controlador.ejecutar_riego_aprobado_hitl(duracion_segundos)
            return
        if getattr(self.controlador, "actuador", None):
            from core.models import EventoRiego
            exito = self.controlador.actuador.activar(duracion_segundos)
            if exito:
                ahora = datetime.now(timezone.utc)
                self.zona.registrar_riego(ahora)
                evento = EventoRiego(
                    zona_id=self.zona.zona_id,
                    duracion_segundos=duracion_segundos,
                    volumen_ml=self.zona.calcular_volumen(duracion_segundos),
                    origen="HITL_APROBADO",
                    hora_inicio=ahora,
                    exitoso=True,
                    motivo="Riego aprobado por supervisión humana (HITL) desde HMI",
                )
                if getattr(self.controlador, "on_evento_riego", None):
                    try:
                        self.controlador.on_evento_riego(evento)
                    except Exception:
                        pass
                self.registrar_evento_riego_gui(evento.to_dict())

    def _obtener_o_crear_agente_rag(self):
        if self.agente_rag is not None:
            return self.agente_rag
        if self.controlador and hasattr(self.controlador, "estrategia_activa"):
            est = self.controlador.estrategia_activa
            if getattr(est, "agente_predictivo", None) is not None:
                self.agente_rag = est.agente_predictivo
                return self.agente_rag
        try:
            self.agente_rag = construir_agente_predictivo_integrado(self.repositorio)
        except Exception as error:
            self._log_mensaje(f"No se pudo inicializar Agente RAG: {error}", "ERROR", "error")
        return self.agente_rag

    # Wrappers de compatibilidad directa para llamadas de pruebas
    def _on_consultar_rag_clicked(self):
        self.tab_cognitiva.consultar_rag()

    def _on_prescribir_riego_clicked(self):
        self.tab_cognitiva.prescribir_riego()

    def _on_auditar_formulas_clicked(self):
        self.tab_cognitiva.auditar_formulas()

    def _on_evaluar_rag_ahora_clicked(self):
        self.tab_cognitiva.ejecutar_flujo_completo(registrar_log=True)

    def _on_simular_escenario_clicked(self):
        self.tab_cognitiva.simular_escenario()

    def _on_aprobar_hitl_clicked(self):
        self.tab_cognitiva.aprobar_hitl()

    def _on_rechazar_hitl_clicked(self):
        self.tab_cognitiva.rechazar_hitl()

    # --- Ventana, menús y ciclo de vida ---
    def _toggle_pantalla_completa(self, activo: bool):
        self.showFullScreen() if activo else self.showNormal()

    def _mostrar_atajos(self):
        QtWidgets.QMessageBox.information(
            self,
            "Atajos de teclado",
            "F1  ·  Ayuda de atajos\n"
            "F11  ·  Pantalla completa\n"
            "Ctrl+P  ·  Pausar o reanudar la gráfica\n"
            "Ctrl+L  ·  Limpiar la gráfica\n"
            "Ctrl+Shift+G  ·  Exportar gráfica PNG\n"
            "Ctrl+Shift+C  ·  Exportar serie CSV\n"
            "Ctrl+Shift+L  ·  Exportar bitácora\n"
            "Ctrl+Q  ·  Salir",
        )

    def _mostrar_acerca(self):
        QtWidgets.QMessageBox.about(
            self,
            "Acerca del panel",
            "<b>Sistema IoT de Riego Predictivo</b><br><br>"
            "Panel HMI de supervisión y control.<br>"
            "PySide6 + PyQtGraph.<br><br>"
            "<span style='color:#a6adc8'>Universidad Tecnológica de Bolívar</span>",
        )

    def closeEvent(self, evento: QtGui.QCloseEvent):
        if bool(self._estado_cache.get("estado_riego")):
            respuesta = QtWidgets.QMessageBox.question(
                self,
                "Riego activo",
                "Hay un riego en curso. ¿Desea salir del panel de todos modos?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if respuesta != QtWidgets.QMessageBox.Yes:
                evento.ignore()
                return
        self._guardar_preferencias()
        for timer_attr in ("_timer_ui", "_timer_grafica", "_timer_kpi"):
            timer = getattr(self, timer_attr, None)
            if timer is not None:
                timer.stop()
        super().closeEvent(evento)

    def resizeEvent(self, evento: QtGui.QResizeEvent):
        super().resizeEvent(evento)
        if hasattr(self, "toast"):
            self.toast.reposicionar()


def construir_agente_predictivo_integrado(repositorio: Optional[RepositorioOperativo] = None):
    """Fábrica compartida que ensambla RAGEngine, ArnesHerramientas y AgenteGeminiPredictivo."""
    from core.strategies.predictiva import construir_estrategia_predictiva_integrada

    estrategia = construir_estrategia_predictiva_integrada(repositorio=repositorio)
    return estrategia.agente_predictivo


def construir_estrategia_predictiva_integrada(repositorio=None):
    """Construye la estrategia predictiva lista para conectar con la capa cognitiva."""
    from core.strategies.predictiva import (
        construir_estrategia_predictiva_integrada as _construir_estrategia_core,
    )

    return _construir_estrategia_core(repositorio=repositorio)


def lanzar_panel_hmi(
    controlador: ControladorRiego,
    bridge_senales: Optional[TelemetriaSignalBridge] = None,
    repositorio: Optional[RepositorioOperativo] = None,
):
    """Punto de entrada para ejecutar la interfaz gráfica PySide6."""
    app = QtWidgets.QApplication.instance()
    if not app:
        app = QtWidgets.QApplication(sys.argv)

    app.setQuitOnLastWindowClosed(False)
    try:
        from .components import LoginDialog
    except ImportError:
        from presentation.hmi.components import LoginDialog

    if LoginDialog().exec() != QtWidgets.QDialog.Accepted:
        return 1

    ventana = IrrigationHMIMainWindow(
        controlador=controlador,
        bridge_senales=bridge_senales,
        repositorio=repositorio,
    )
    ventana.show()
    app.setQuitOnLastWindowClosed(True)
    return app.exec()
