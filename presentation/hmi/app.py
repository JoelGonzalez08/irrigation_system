"""Panel HMI en PySide6 y PyQtGraph para supervisión y control del cultivo en tiempo real.

La capa visual consume el estado existente del controlador y la telemetría recibida;
no modifica las reglas de decisión, la persistencia ni la comunicación.
"""

import html
import math
import os
import sys
import time
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Dict, List, Optional, Tuple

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
    from .theme import COLORS, construir_estilo
    from .widgets import Banner, KpiTile, MetricCard, StatusBadge, Toast
    from .workers import TelemetriaSignalBridge
except ImportError:
    from presentation.hmi.theme import COLORS, construir_estilo
    from presentation.hmi.widgets import Banner, KpiTile, MetricCard, StatusBadge, Toast
    from presentation.hmi.workers import TelemetriaSignalBridge

pg.setConfigOption("background", COLORS["surface"])
pg.setConfigOption("foreground", COLORS["text"])
pg.setConfigOption("antialias", True)

ORG_NAME = "RiegoPredictivo"
APP_NAME_HMI = "HMI-Dashboard"

MAX_PUNTOS_GRAFICA = 1200
UMBRAL_TELEMETRIA_ESTABLE_S = 8.0
UMBRAL_TELEMETRIA_OBSOLETA_S = 20.0
GAP_GRAFICA_S = 60.0

SERIES = {
    "humedad_suelo": {
        "etiqueta": "Humedad del suelo",
        "unidad": "%",
        "color": COLORS["blue"],
        "rango": (0.0, 100.0),
    },
    "temperatura": {
        "etiqueta": "Temperatura",
        "unidad": "°C",
        "color": COLORS["peach"],
        "rango": None,
    },
    "humedad_ambiente": {
        "etiqueta": "Humedad ambiente",
        "unidad": "%",
        "color": COLORS["teal"],
        "rango": (0.0, 100.0),
    },
}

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

NIVELES_LOG = {
    "info": COLORS["subtext"],
    "ok": COLORS["green"],
    "warn": COLORS["yellow"],
    "error": COLORS["red"],
    "critical": COLORS["red"],
}


class IrrigationHMIMainWindow(QtWidgets.QMainWindow):
    """Ventana principal del dashboard de monitoreo y control ciberfísico."""

    def __init__(
        self,
        controlador: ControladorRiego,
        bridge_senales: Optional[TelemetriaSignalBridge] = None,
        repositorio: Optional[RepositorioOperativo] = None,
    ):
        super().__init__()
        self.controlador = controlador
        self.bridge = bridge_senales or TelemetriaSignalBridge(controlador)
        self.repositorio = repositorio
        self.zona = controlador.zona

        self._settings = QtCore.QSettings(ORG_NAME, APP_NAME_HMI)
        self._serie_actual = "humedad_suelo"
        self._ventana_segundos = 300
        self._pausa_grafica = False
        self._series: Dict[str, Deque[Tuple[float, float]]] = {
            clave: deque(maxlen=MAX_PUNTOS_GRAFICA) for clave in SERIES
        }
        self._puntos_visibles: List[Tuple[float, float]] = []
        self._ultima_telemetria_mono: Optional[float] = None
        self._ultima_telemetria_dt: Optional[datetime] = None
        self._nivel_conexion = ""
        self._humedad_actual: Optional[float] = None
        self._humedad_anterior: Optional[float] = None
        self._min_sesion: Optional[float] = None
        self._max_sesion: Optional[float] = None
        self._banner_clave = ""
        self._banner_ack = ""
        self._log_entries: List[dict] = []
        self._estado_cache: dict = {}

        self.setWindowTitle(f"Sistema IoT de Riego Predictivo - {self.zona.nombre_zona}")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 820)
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
        self._log_mensaje("Panel HMI inicializado.", "SISTEMA")
        self._log_mensaje(
            f"Zona {self.zona.zona_id} · {self.zona.nombre_zona}",
            "SISTEMA",
        )

    def _construir_interfaz(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        raiz = QtWidgets.QVBoxLayout(central)
        raiz.setContentsMargins(16, 14, 16, 12)
        raiz.setSpacing(10)

        raiz.addLayout(self._construir_barra_superior())

        self.banner = Banner()
        self.banner.cerrado.connect(self._on_banner_cerrado)
        raiz.addWidget(self.banner)

        raiz.addLayout(self._construir_kpis())

        cuerpo = QtWidgets.QHBoxLayout()
        cuerpo.setSpacing(12)
        cuerpo.addWidget(self._construir_columna_metricas(), 1)
        cuerpo.addWidget(self._construir_panel_grafica(), 3)
        cuerpo.addWidget(self._construir_panel_control(), 1)
        raiz.addLayout(cuerpo, 1)

        raiz.addWidget(self._construir_bitacora())

        self.toast = Toast(self)

    def _construir_barra_superior(self) -> QtWidgets.QHBoxLayout:
        barra = QtWidgets.QHBoxLayout()
        barra.setSpacing(10)

        bloque_titulo = QtWidgets.QVBoxLayout()
        bloque_titulo.setSpacing(1)
        self.lbl_titulo = QtWidgets.QLabel(f"🌱 {self.zona.especie}")
        self.lbl_titulo.setObjectName("tituloApp")
        self.lbl_subtitulo = QtWidgets.QLabel(
            f"{self.zona.nombre_zona} · Zona {self.zona.zona_id} · {self.zona.etapa_fenologica}"
        )
        self.lbl_subtitulo.setObjectName("subtituloApp")
        bloque_titulo.addWidget(self.lbl_titulo)
        bloque_titulo.addWidget(self.lbl_subtitulo)

        barra.addLayout(bloque_titulo)
        barra.addStretch(1)

        self.lbl_modo_badge = StatusBadge("MODO AUTOMÁTICO", "ok")
        self.lbl_estrategia_badge = StatusBadge("UMBRAL_FIJO", "info")
        self.lbl_estado_fsm = StatusBadge("FSM · INICIALIZANDO", "neutral")
        self.lbl_conexion = StatusBadge("SIN DATOS", "offline")

        barra.addWidget(self.lbl_modo_badge)
        barra.addWidget(self.lbl_estrategia_badge)
        barra.addWidget(self.lbl_estado_fsm)
        barra.addWidget(self.lbl_conexion)
        return barra

    def _construir_kpis(self) -> QtWidgets.QHBoxLayout:
        franja = QtWidgets.QHBoxLayout()
        franja.setSpacing(8)

        self.kpi_riegos = KpiTile("Riegos hoy", "—", "sin registros")
        self.kpi_volumen = KpiTile("Volumen hoy", "—", "consumo acumulado")
        self.kpi_ultimo = KpiTile("Último riego", "—", "sin registros")
        self.kpi_estabilidad = KpiTile("Estabilidad de sesión", "—", "muestras en banda")

        for tile in (
            self.kpi_riegos,
            self.kpi_volumen,
            self.kpi_ultimo,
            self.kpi_estabilidad,
        ):
            franja.addWidget(tile, 1)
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

        self.card_humedad = MetricCard("HUMEDAD DEL SUELO", "-- %", COLORS["blue"])
        self.card_temperatura = MetricCard("TEMPERATURA", "-- °C", COLORS["peach"])
        self.card_hum_amb = MetricCard("HUMEDAD AMBIENTE", "-- %", COLORS["teal"])
        self.card_bomba = MetricCard("ESTADO DE BOMBA", "APAGADA", COLORS["overlay"])

        for tarjeta in (
            self.card_humedad,
            self.card_temperatura,
            self.card_hum_amb,
            self.card_bomba,
        ):
            layout.addWidget(tarjeta)
        layout.addStretch(1)
        scroll.setWidget(contenedor)
        return scroll

    def _construir_panel_grafica(self) -> QtWidgets.QGroupBox:
        grupo = QtWidgets.QGroupBox("Dinámica ambiental en tiempo real")
        layout = QtWidgets.QVBoxLayout(grupo)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)

        barra = QtWidgets.QHBoxLayout()
        barra.setSpacing(6)

        barra.addWidget(QtWidgets.QLabel("Serie"))
        self.combo_series = QtWidgets.QComboBox()
        self.combo_series.setToolTip("Variable mostrada en la gráfica")
        for clave, config in SERIES.items():
            self.combo_series.addItem(config["etiqueta"], clave)
        barra.addWidget(self.combo_series)

        barra.addSpacing(6)
        barra.addWidget(QtWidgets.QLabel("Ventana"))
        self.combo_ventana = QtWidgets.QComboBox()
        self.combo_ventana.setToolTip("Rango temporal visible")
        self.combo_ventana.addItem("1 min", 60)
        self.combo_ventana.addItem("5 min", 300)
        self.combo_ventana.addItem("15 min", 900)
        barra.addWidget(self.combo_ventana)

        barra.addStretch(1)

        self.btn_pausa = QtWidgets.QPushButton("Pausar")
        self.btn_pausa.setObjectName("btnGhost")
        self.btn_pausa.setCheckable(True)
        self.btn_pausa.setToolTip("Pausar o reanudar la actualización visual")
        barra.addWidget(self.btn_pausa)

        self.btn_limpiar_grafica = QtWidgets.QPushButton("Limpiar")
        self.btn_limpiar_grafica.setObjectName("btnGhost")
        self.btn_limpiar_grafica.setToolTip("Vaciar las series de la sesión")
        barra.addWidget(self.btn_limpiar_grafica)

        self.btn_png = QtWidgets.QPushButton("PNG")
        self.btn_png.setObjectName("btnGhost")
        self.btn_png.setToolTip("Exportar la gráfica como imagen")
        barra.addWidget(self.btn_png)

        self.btn_csv = QtWidgets.QPushButton("CSV")
        self.btn_csv.setObjectName("btnGhost")
        self.btn_csv.setToolTip("Exportar la serie actual a CSV")
        barra.addWidget(self.btn_csv)

        layout.addLayout(barra)

        self.plot_widget = pg.PlotWidget(
            axisItems={"bottom": pg.DateAxisItem(orientation="bottom")}
        )
        self.plot_widget.setLabel("left", "Humedad del suelo (%)")
        self.plot_widget.setLabel("bottom", "Hora local")
        self.plot_widget.showGrid(x=True, y=True, alpha=0.22)
        self.plot_widget.setMouseEnabled(x=True, y=False)
        self.plot_widget.viewport().setMouseTracking(True)
        self.plot_widget.viewport().installEventFilter(self)

        self.curva = self.plot_widget.plot(
            pen=pg.mkPen(color=SERIES["humedad_suelo"]["color"], width=2.4)
        )

        self.region_optima = pg.LinearRegionItem(
            values=(self.zona.h_min, self.zona.h_max),
            orientation="horizontal",
            movable=False,
            brush=pg.mkBrush(166, 227, 161, 28),
            pen=pg.mkPen(color=(166, 227, 161, 70), width=1),
        )
        self.region_optima.setZValue(-10)
        self.plot_widget.addItem(self.region_optima)

        self.linea_hc = pg.InfiniteLine(
            pos=self.zona.hc,
            angle=0,
            movable=False,
            pen=pg.mkPen(color=COLORS["red"], width=1.4, style=QtCore.Qt.DashLine),
            label="Hc",
            labelOpts={"position": 0.06, "color": COLORS["red"]},
        )
        self.linea_hmin = pg.InfiniteLine(
            pos=self.zona.h_min,
            angle=0,
            movable=False,
            pen=pg.mkPen(color=COLORS["green"], width=1.0, style=QtCore.Qt.DotLine),
            label="Hmin",
            labelOpts={"position": 0.06, "color": COLORS["green"]},
        )
        self.linea_hmax = pg.InfiniteLine(
            pos=self.zona.h_max,
            angle=0,
            movable=False,
            pen=pg.mkPen(color=COLORS["green"], width=1.0, style=QtCore.Qt.DotLine),
            label="Hmax",
            labelOpts={"position": 0.06, "color": COLORS["green"]},
        )
        for linea in (self.linea_hc, self.linea_hmin, self.linea_hmax):
            self.plot_widget.addItem(linea)

        self.cursor_texto = pg.TextItem(
            anchor=(0, 1),
            color=COLORS["text"],
            fill=pg.mkBrush(17, 17, 27, 235),
            border=pg.mkPen(COLORS["surface2"]),
        )
        self.cursor_texto.setZValue(100)
        self.plot_widget.addItem(self.cursor_texto)
        self.cursor_texto.hide()

        self.plot_widget.scene().sigMouseMoved.connect(self._on_mouse_moved)
        layout.addWidget(self.plot_widget, 1)

        self.lbl_ultimo_dato = QtWidgets.QLabel("Último dato: —")
        self.lbl_ultimo_dato.setObjectName("cardStats")
        layout.addWidget(self.lbl_ultimo_dato)
        return grupo

    def _construir_panel_control(self) -> QtWidgets.QGroupBox:
        grupo = QtWidgets.QGroupBox("Operación y mando")
        grupo.setMinimumWidth(260)
        layout = QtWidgets.QVBoxLayout(grupo)
        layout.setContentsMargins(9, 8, 9, 9)
        layout.setSpacing(6)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )

        contenido = QtWidgets.QWidget()
        controles = QtWidgets.QVBoxLayout(contenido)
        controles.setContentsMargins(0, 0, 0, 0)
        controles.setSpacing(4)

        self.btn_toggle_modo = QtWidgets.QPushButton("Cambiar a Modo Manual")
        self.btn_toggle_modo.setMinimumHeight(36)
        self.btn_toggle_modo.setToolTip("Conmutar entre operación automática y manual")
        controles.addWidget(self.btn_toggle_modo)

        controles.addWidget(QtWidgets.QLabel("Estrategia activa"))
        self.combo_estrategia = QtWidgets.QComboBox()
        self.combo_estrategia.setMinimumHeight(30)
        self.combo_estrategia.setToolTip("Algoritmo de decisión de riego")
        self.combo_estrategia.addItems(
            ["UMBRAL_FIJO", "PROGRAMADA_HORARIO", "PREDICTIVA_RAG"]
        )
        controles.addWidget(self.combo_estrategia)

        separador = QtWidgets.QFrame()
        separador.setFrameShape(QtWidgets.QFrame.HLine)
        separador.setStyleSheet(f"color: {COLORS['surface1']};")
        controles.addWidget(separador)

        fila_duracion = QtWidgets.QHBoxLayout()
        fila_duracion.setSpacing(6)
        self.lbl_duracion = QtWidgets.QLabel("Duración")
        self.lbl_duracion.setObjectName("cardDetalle")
        self.lbl_duracion.setToolTip(
            f"Rango permitido: {self.zona.t_min}–{self.zona.t_max} s"
        )
        fila_duracion.addWidget(self.lbl_duracion)

        self.spin_duracion_manual = QtWidgets.QSpinBox()
        self.spin_duracion_manual.setRange(self.zona.t_min, self.zona.t_max)
        self.spin_duracion_manual.setValue(
            min(max(10, self.zona.t_min), self.zona.t_max)
        )
        self.spin_duracion_manual.setSuffix(" s")
        self.spin_duracion_manual.setMinimumHeight(30)
        fila_duracion.addWidget(self.spin_duracion_manual, 1)
        controles.addLayout(fila_duracion)

        self.lbl_volumen_estimado = QtWidgets.QLabel("")
        self.lbl_volumen_estimado.setObjectName("cardStats")
        controles.addWidget(self.lbl_volumen_estimado)
        self._actualizar_volumen_estimado()

        self.btn_regar_manual = QtWidgets.QPushButton("💧 Activar riego manual")
        self.btn_regar_manual.setEnabled(False)
        self.btn_regar_manual.setMinimumHeight(32)
        self.btn_regar_manual.setToolTip("Requiere modo manual y confirmación")
        controles.addWidget(self.btn_regar_manual)

        self.btn_detener_riego = QtWidgets.QPushButton("⏹ Detener riego")
        self.btn_detener_riego.setObjectName("btnSecundario")
        self.btn_detener_riego.setEnabled(False)
        self.btn_detener_riego.setMinimumHeight(32)
        self.btn_detener_riego.setToolTip("Cortar el riego manual en curso")
        controles.addWidget(self.btn_detener_riego)

        controles.addStretch(1)
        scroll.setWidget(contenido)
        layout.addWidget(scroll, 1)

        self.btn_emergencia = QtWidgets.QPushButton("🚨 PARADA DE EMERGENCIA")
        self.btn_emergencia.setObjectName("btnEmergencia")
        self.btn_emergencia.setMinimumHeight(38)
        self.btn_emergencia.setToolTip("Detiene la bomba de inmediato y bloquea el sistema")
        layout.addWidget(self.btn_emergencia)

        self.btn_reset_emergencia = QtWidgets.QPushButton("🔄 Restablecer parada")
        self.btn_reset_emergencia.setObjectName("btnReset")
        self.btn_reset_emergencia.setEnabled(False)
        self.btn_reset_emergencia.setMinimumHeight(32)
        self.btn_reset_emergencia.setToolTip("Disponible únicamente tras una parada de emergencia")
        layout.addWidget(self.btn_reset_emergencia)

        return grupo

    def _construir_bitacora(self) -> QtWidgets.QGroupBox:
        grupo = QtWidgets.QGroupBox("Bitácora de eventos")
        self.grupo_log = grupo
        self._altura_log = 140
        self._bitacora_visible = True
        grupo.setMaximumHeight(self._altura_log)
        layout = QtWidgets.QVBoxLayout(grupo)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        barra = QtWidgets.QHBoxLayout()
        barra.setSpacing(6)

        barra.addWidget(QtWidgets.QLabel("Filtrar"))
        self.combo_filtro_log = QtWidgets.QComboBox()
        self.combo_filtro_log.addItems(
            ["Todos", "Riego", "FSM", "Sistema", "Errores"]
        )
        self.combo_filtro_log.setToolTip("Filtrar los mensajes de la bitácora")
        barra.addWidget(self.combo_filtro_log)

        self.chk_autoscroll = QtWidgets.QCheckBox("Autoscroll")
        self.chk_autoscroll.setChecked(True)
        barra.addWidget(self.chk_autoscroll)
        barra.addStretch(1)

        self.btn_colapsar_log = QtWidgets.QPushButton("Ocultar")
        self.btn_colapsar_log.setObjectName("btnGhost")
        self.btn_colapsar_log.setToolTip("Ocultar o mostrar el panel de bitácora")
        barra.addWidget(self.btn_colapsar_log)

        self.btn_copiar_log = QtWidgets.QPushButton("Copiar")
        self.btn_copiar_log.setObjectName("btnGhost")
        barra.addWidget(self.btn_copiar_log)

        self.btn_limpiar_log = QtWidgets.QPushButton("Limpiar")
        self.btn_limpiar_log.setObjectName("btnGhost")
        barra.addWidget(self.btn_limpiar_log)

        self.btn_exportar_log = QtWidgets.QPushButton("Exportar")
        self.btn_exportar_log.setObjectName("btnGhost")
        barra.addWidget(self.btn_exportar_log)

        layout.addLayout(barra)

        self.txt_log = QtWidgets.QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setAcceptRichText(True)
        self.txt_log.setMaximumHeight(95)
        layout.addWidget(self.txt_log)
        return grupo

    def _crear_menus(self):
        barra = self.menuBar()
        barra.setNativeMenuBar(False)

        archivo = barra.addMenu("&Archivo")
        self.act_exportar_png = QtGui.QAction("Exportar gráfica (PNG)...", self)
        self.act_exportar_png.setShortcut(QtGui.QKeySequence("Ctrl+Shift+G"))
        self.act_exportar_png.triggered.connect(self._exportar_grafica_png)
        archivo.addAction(self.act_exportar_png)

        self.act_exportar_csv = QtGui.QAction("Exportar serie (CSV)...", self)
        self.act_exportar_csv.setShortcut(QtGui.QKeySequence("Ctrl+Shift+C"))
        self.act_exportar_csv.triggered.connect(self._exportar_csv)
        archivo.addAction(self.act_exportar_csv)

        self.act_exportar_log = QtGui.QAction("Exportar bitácora...", self)
        self.act_exportar_log.setShortcut(QtGui.QKeySequence("Ctrl+Shift+L"))
        self.act_exportar_log.triggered.connect(self._exportar_bitacora)
        archivo.addAction(self.act_exportar_log)

        archivo.addSeparator()
        salir = QtGui.QAction("Salir", self)
        salir.setShortcut(QtGui.QKeySequence("Ctrl+Q"))
        salir.triggered.connect(self.close)
        archivo.addAction(salir)

        ver = barra.addMenu("&Ver")
        self.act_pausa = QtGui.QAction("Pausar gráfica", self, checkable=True)
        self.act_pausa.setShortcut(QtGui.QKeySequence("Ctrl+P"))
        self.act_pausa.toggled.connect(self._set_pausa)
        ver.addAction(self.act_pausa)

        limpiar = QtGui.QAction("Limpiar gráfica", self)
        limpiar.setShortcut(QtGui.QKeySequence("Ctrl+L"))
        limpiar.triggered.connect(self._limpiar_grafica)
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
        self.lbl_status_modo = QtWidgets.QLabel("Modo: —")
        self.lbl_status_actualizacion = QtWidgets.QLabel("Última lectura: —")
        self.lbl_status_reloj = QtWidgets.QLabel("")

        barra.addWidget(self.lbl_status_conexion, 1)
        barra.addPermanentWidget(self.lbl_status_modo)
        barra.addPermanentWidget(self.lbl_status_actualizacion)
        barra.addPermanentWidget(self.lbl_status_reloj)

    def _configurar_timers(self):
        self._timer_ui = QtCore.QTimer(self)
        self._timer_ui.setInterval(1000)
        self._timer_ui.timeout.connect(self._tick_ui)
        self._timer_ui.start()

        self._timer_grafica = QtCore.QTimer(self)
        self._timer_grafica.setInterval(1000)
        self._timer_grafica.timeout.connect(self._refrescar_grafica)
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

        self.spin_duracion_manual.valueChanged.connect(self._actualizar_volumen_estimado)
        self.combo_series.currentIndexChanged.connect(self._on_serie_changed)
        self.combo_ventana.currentIndexChanged.connect(self._on_ventana_changed)
        self.btn_pausa.toggled.connect(self._set_pausa)
        self.btn_limpiar_grafica.clicked.connect(self._limpiar_grafica)
        self.btn_png.clicked.connect(self._exportar_grafica_png)
        self.btn_csv.clicked.connect(self._exportar_csv)

        self.combo_filtro_log.currentIndexChanged.connect(self._render_log)
        self.chk_autoscroll.toggled.connect(self._render_log)
        self.btn_colapsar_log.clicked.connect(self._toggle_bitacora)
        self.btn_copiar_log.clicked.connect(self._copiar_bitacora)
        self.btn_limpiar_log.clicked.connect(self._limpiar_bitacora)
        self.btn_exportar_log.clicked.connect(self._exportar_bitacora)

        self.bridge.telemetria_recibida.connect(self.actualizar_telemetria)
        self.bridge.estado_cambiado.connect(self.actualizar_estado_fsm)
        self.bridge.evento_riego_registrado.connect(self.registrar_evento_riego_gui)
        self.bridge.alerta_emergencia.connect(self.mostrar_alerta_emergencia)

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

        bitacora_visible = self._settings.value("bitacora_visible", True, type=bool)
        self._set_bitacora_visible(bool(bitacora_visible))

        self._serie_actual = self.combo_series.currentData()
        self._ventana_segundos = int(self.combo_ventana.currentData())
        self._cambiar_serie_visual()

    def _guardar_preferencias(self):
        self._settings.setValue("geometria", self.saveGeometry())
        self._settings.setValue("serie", self._serie_actual)
        self._settings.setValue("ventana", self._ventana_segundos)
        self._settings.setValue("filtro_log", self.combo_filtro_log.currentText())
        self._settings.setValue("autoscroll", self.chk_autoscroll.isChecked())
        self._settings.setValue("bitacora_visible", self._bitacora_visible)
        self._settings.sync()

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
                texto = valor.replace("Z", "+00:00")
                fecha = datetime.fromisoformat(texto)
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=timezone.utc)
                return fecha.timestamp()
            except ValueError:
                pass
        return time.time()

    @staticmethod
    def _hora_local(timestamp: float, con_fecha: bool = False) -> str:
        formato = "%d/%m %H:%M:%S" if con_fecha else "%H:%M:%S"
        return datetime.fromtimestamp(timestamp).strftime(formato)

    def _formatear_volumen(self, volumen_ml: float) -> str:
        if volumen_ml >= 1000.0:
            return f"{volumen_ml / 1000.0:.2f} L"
        return f"{volumen_ml:.0f} ml"

    @staticmethod
    def _formatear_minutos(minutos: float) -> str:
        if minutos >= 999999.0:
            return "Sin registros"
        if minutos < 60.0:
            return f"{minutos:.0f} min"
        if minutos < 1440.0:
            return f"{minutos / 60.0:.1f} h"
        return f"{minutos / 1440.0:.1f} d"

    def _actualizar_volumen_estimado(self):
        duracion = self.spin_duracion_manual.value()
        volumen = self.zona.calcular_volumen(duracion)
        self.lbl_volumen_estimado.setText(
            f"Volumen estimado: {self._formatear_volumen(volumen)}"
        )

    def actualizar_telemetria(self, data: dict):
        """Actualiza tarjetas y series con la telemetría entrante, sin evaluar reglas."""
        if not isinstance(data, dict):
            return

        timestamp = self._timestamp(data.get("timestamp"))
        humedad = self._numero(data.get("humedad_suelo"))
        temperatura = self._numero(data.get("temperatura"))
        humedad_ambiente = self._numero(data.get("humedad_ambiente"))
        bomba = data.get("bomba_activa")
        if bomba is None:
            bomba = self.controlador.actuador.estado_actual

        self._ultima_telemetria_mono = time.monotonic()
        self._ultima_telemetria_dt = datetime.now()

        if humedad is not None:
            self._humedad_anterior = self._humedad_actual
            self._humedad_actual = humedad
            self._series["humedad_suelo"].append((timestamp, humedad))
            self._min_sesion = (
                humedad if self._min_sesion is None else min(self._min_sesion, humedad)
            )
            self._max_sesion = (
                humedad if self._max_sesion is None else max(self._max_sesion, humedad)
            )
            self._actualizar_tarjeta_humedad(humedad)

        if temperatura is not None:
            self._series["temperatura"].append((timestamp, temperatura))
            self._actualizar_tarjeta_temperatura(temperatura)

        if humedad_ambiente is not None:
            self._series["humedad_ambiente"].append((timestamp, humedad_ambiente))
            self._actualizar_tarjeta_humedad_ambiente(humedad_ambiente)

        self._actualizar_tarjeta_bomba(bool(bomba))
        self._actualizar_conexion()
        self._actualizar_banner()
        self._sincronizar_controles(actualizar_estrategia=False)
        self._actualizar_ultimo_dato(humedad, temperatura, humedad_ambiente)

    def _actualizar_tarjeta_humedad(self, humedad: float):
        if humedad <= self.zona.hc:
            estado, color = "critical", COLORS["red"]
        elif self.zona.h_min <= humedad <= self.zona.h_max:
            estado, color = "ok", COLORS["green"]
        else:
            estado, color = "warn", COLORS["yellow"]

        self.card_humedad.actualizar_valor(f"{humedad:.1f} %", color)
        self.card_humedad.actualizar_estado(estado)
        self.card_humedad.actualizar_detalle(
            f"Banda {self.zona.h_min:.0f}–{self.zona.h_max:.0f} % · Hc {self.zona.hc:.0f} %"
        )

        tendencia = "→"
        delta = 0.0
        if self._humedad_anterior is not None:
            delta = humedad - self._humedad_anterior
            if delta > 0.05:
                tendencia = "↑"
            elif delta < -0.05:
                tendencia = "↓"
        self.card_humedad.actualizar_stats(
            f"Mín {self._min_sesion:.1f} % · Máx {self._max_sesion:.1f} % · {tendencia} {delta:+.1f}"
        )
        valores = [valor for _, valor in self._series["humedad_suelo"]]
        if valores:
            en_banda = sum(
                1 for valor in valores if self.zona.h_min <= valor <= self.zona.h_max
            )
            estabilidad = en_banda / len(valores) * 100.0
            self.kpi_estabilidad.set_valor(
                f"{estabilidad:.1f} %", "muestras en banda óptima"
            )

    def _actualizar_tarjeta_temperatura(self, temperatura: float):
        estado = "ok" if 15.0 <= temperatura <= 32.0 else "warn"
        color = COLORS["peach"] if estado == "ok" else COLORS["yellow"]
        self.card_temperatura.actualizar_valor(f"{temperatura:.1f} °C", color)
        self.card_temperatura.actualizar_estado(estado)
        self.card_temperatura.actualizar_detalle("Rango operativo DHT22 −40…80 °C")
        self.card_temperatura.actualizar_stats("Variable ambiental de apoyo")

    def _actualizar_tarjeta_humedad_ambiente(self, humedad: float):
        estado = "ok" if 40.0 <= humedad <= 80.0 else "warn"
        color = COLORS["teal"] if estado == "ok" else COLORS["yellow"]
        self.card_hum_amb.actualizar_valor(f"{humedad:.1f} %", color)
        self.card_hum_amb.actualizar_estado(estado)
        self.card_hum_amb.actualizar_detalle("Humedad relativa del ambiente")
        self.card_hum_amb.actualizar_stats("Apoyo para el modelo predictivo")

    def _actualizar_tarjeta_bomba(self, activa: bool):
        if activa:
            self.card_bomba.actualizar_valor("ENCENDIDA", COLORS["green"])
            self.card_bomba.actualizar_estado("ok", "ACTIVA")
            self.card_bomba.actualizar_detalle("Bomba de riego en operación")
        else:
            self.card_bomba.actualizar_valor("APAGADA", COLORS["overlay"])
            self.card_bomba.actualizar_estado("neutral", "INACTIVA")
            self.card_bomba.actualizar_detalle("Bomba de riego en reposo")

    def _actualizar_ultimo_dato(
        self,
        humedad: Optional[float],
        temperatura: Optional[float],
        humedad_ambiente: Optional[float],
    ):
        valores = []
        if humedad is not None:
            valores.append(f"{humedad:.1f} %")
        if temperatura is not None:
            valores.append(f"{temperatura:.1f} °C")
        if humedad_ambiente is not None:
            valores.append(f"{humedad_ambiente:.1f} %")
        hora = datetime.now().strftime("%H:%M:%S")
        detalle = " · ".join(valores) if valores else "sin valores"
        self.lbl_ultimo_dato.setText(f"Último dato {hora}: {detalle}")

    def actualizar_estado_fsm(self, estado_nombre: str, detalle: str):
        self.lbl_estado_fsm.set_nivel(
            f"FSM · {ETIQUETAS_FSM.get(estado_nombre, estado_nombre)}",
            self._nivel_estado(estado_nombre),
        )
        nivel_log = (
            "critical"
            if estado_nombre in ("PARADA_EMERGENCIA", "FALLO_ACTUADOR")
            else "warn"
            if estado_nombre in ("MODO_DEGRADADO", "FALLO_TELEMETRIA", "FALLO_PERSISTENCIA")
            else "info"
        )
        self._log_mensaje(
            f"Transición a {ETIQUETAS_FSM.get(estado_nombre, estado_nombre)}: {detalle}",
            "FSM",
            nivel_log,
        )
        self._sincronizar_controles(actualizar_estrategia=True)
        self._actualizar_banner()

    def registrar_evento_riego_gui(self, ev: dict):
        volumen = self._numero(ev.get("volumen_ml")) or 0.0
        duracion = ev.get("duracion_segundos", 0)
        self._log_mensaje(
            f"Riego {ev.get('origen', '—')} · {duracion} s · "
            f"{self._formatear_volumen(volumen)} · "
            f"{ev.get('motivo', '')}",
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

    def _nivel_estado(self, estado_nombre: str) -> str:
        if estado_nombre in ("PARADA_EMERGENCIA", "FALLO_ACTUADOR"):
            return "critical"
        if estado_nombre in (
            "MODO_DEGRADADO",
            "FALLO_TELEMETRIA",
            "FALLO_PERSISTENCIA",
            "FALLO_MOTOR_PREDICTIVO",
        ):
            return "warn"
        if estado_nombre in ("MODO_AUTOMATICO", "MODO_MANUAL"):
            return "ok"
        return "neutral"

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
        self.lbl_modo_badge.setToolTip(
            f"Subestado: {estado.get('subestado_manual') or estado.get('subestado_auto') or '—'}"
        )

        estado_nombre = str(estado.get("estado_general", ""))
        self.lbl_estado_fsm.set_nivel(
            f"FSM · {ETIQUETAS_FSM.get(estado_nombre, estado_nombre)}",
            self._nivel_estado(estado_nombre),
        )
        self.lbl_estado_fsm.setToolTip(
            f"Subestado: {estado.get('subestado_manual') or estado.get('subestado_auto') or '—'}"
        )

        manual_activo = manual and not emergencia
        self.spin_duracion_manual.setEnabled(manual_activo)
        self.btn_regar_manual.setEnabled(manual_activo and not riego_activo)
        self.btn_detener_riego.setEnabled(
            manual_activo and (riego_activo or bomba_activa)
        )
        self.btn_emergencia.setEnabled(not emergencia)
        self.btn_reset_emergencia.setEnabled(emergencia)

        estrategia = str(estado.get("estrategia_activa", ""))
        self.lbl_estrategia_badge.set_nivel(estrategia or "SIN ESTRATEGIA", "info")
        self.lbl_estrategia_badge.setToolTip("Estrategia de decisión activa")
        self.lbl_status_modo.setText(
            f"Modo: {'Manual' if manual else 'Automático'} · Estrategia: {estrategia}"
        )

        if (
            actualizar_estrategia
            and not self.combo_estrategia.hasFocus()
            and not self.combo_estrategia.view().isVisible()
        ):
            indice = self.combo_estrategia.findText(estrategia)
            if indice >= 0 and indice != self.combo_estrategia.currentIndex():
                self.combo_estrategia.blockSignals(True)
                self.combo_estrategia.setCurrentIndex(indice)
                self.combo_estrategia.blockSignals(False)

    def _actualizar_conexion(self):
        if self._ultima_telemetria_mono is None:
            nivel = "offline"
            texto = "SIN DATOS"
            detalle = "esperando nodo"
        else:
            edad = max(0.0, time.monotonic() - self._ultima_telemetria_mono)
            if edad <= UMBRAL_TELEMETRIA_ESTABLE_S:
                nivel = "ok"
                texto = "EN LÍNEA"
            elif edad <= UMBRAL_TELEMETRIA_OBSOLETA_S:
                nivel = "warn"
                texto = "DATOS OBSOLETOS"
            else:
                nivel = "critical"
                texto = "SIN CONEXIÓN"
            detalle = f"hace {edad:.0f} s"

        if nivel != self._nivel_conexion:
            self._nivel_conexion = nivel
            self.lbl_conexion.set_nivel(texto, nivel)
        self.lbl_status_conexion.setText(f"Telemetría: {texto.lower()} · {detalle}")

        if self._ultima_telemetria_dt is not None:
            hora = self._ultima_telemetria_dt.strftime("%H:%M:%S")
            edad = max(0.0, time.monotonic() - (self._ultima_telemetria_mono or 0.0))
            self.lbl_status_actualizacion.setText(
                f"Última lectura: {hora} (hace {edad:.0f} s)"
            )
        else:
            self.lbl_status_actualizacion.setText("Última lectura: —")

    def _actualizar_banner(self):
        clave = ""
        nivel = "info"
        texto = ""

        if self._estado_cache.get("estado_general") == "PARADA_EMERGENCIA":
            motivo = self._estado_cache.get("motivo_emergencia") or "Intervención requerida"
            clave = f"emergencia:{motivo}"
            nivel = "critical"
            texto = f"Parada de emergencia activa: {motivo}"
        elif self._nivel_conexion == "critical":
            clave = "telemetria_sin_conexion"
            nivel = "critical"
            texto = (
                "No se reciben datos de campo. La última lectura supera los "
                f"{UMBRAL_TELEMETRIA_OBSOLETA_S:.0f} s."
            )
        elif self._nivel_conexion == "warn":
            clave = "telemetria_obsoleta"
            nivel = "warn"
            texto = "La telemetría presenta retraso; verifique el enlace con el nodo de campo."
        elif self._humedad_actual is not None and self._humedad_actual <= self.zona.hc:
            clave = "humedad_critica"
            nivel = "critical"
            texto = (
                f"Humedad del suelo en {self._humedad_actual:.1f} %, por debajo del "
                f"umbral crítico Hc ({self.zona.hc:.0f} %)."
            )
        elif self._humedad_actual is not None and self._humedad_actual < self.zona.h_min:
            clave = "humedad_baja"
            nivel = "warn"
            texto = (
                f"Humedad del suelo en {self._humedad_actual:.1f} %, por debajo de la "
                f"banda óptima ({self.zona.h_min:.0f}–{self.zona.h_max:.0f} %)."
            )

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

    def _on_banner_cerrado(self):
        self._banner_ack = self._banner_clave

    def _tick_ui(self):
        self.lbl_status_reloj.setText(datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
        self._actualizar_conexion()
        self._sincronizar_controles(actualizar_estrategia=False)
        self._actualizar_banner()

    def _mostrar_toast(self, mensaje: str, nivel: str = "info", duracion_ms: int = 3200):
        if hasattr(self, "toast"):
            self.toast.mostrar(mensaje, nivel, duracion_ms)

    def _log_mensaje(self, mensaje: str, categoria: str = "SISTEMA", nivel: str = "info"):
        self._log_entries.append(
            {
                "hora": datetime.now(),
                "categoria": categoria,
                "nivel": nivel,
                "mensaje": mensaje,
            }
        )
        if len(self._log_entries) > 500:
            self._log_entries = self._log_entries[-500:]
        self._render_log()

    def _render_log(self):
        if not hasattr(self, "txt_log"):
            return
        filtro = self.combo_filtro_log.currentText()
        categoria_objetivo = {
            "Riego": "RIEGO",
            "FSM": "FSM",
            "Sistema": "SISTEMA",
        }.get(filtro)

        lineas = []
        for entrada in self._log_entries:
            if categoria_objetivo and entrada["categoria"] != categoria_objetivo:
                continue
            if filtro == "Errores" and entrada["nivel"] not in ("error", "critical"):
                continue
            color = NIVELES_LOG.get(entrada["nivel"], COLORS["subtext"])
            hora = entrada["hora"].strftime("%H:%M:%S")
            lineas.append(
                f'<span style="color:{COLORS["overlay"]}">[{hora}]</span> '
                f'<span style="color:{color}; font-weight:700">'
                f'[{html.escape(entrada["categoria"])}]</span> '
                f'<span style="color:{color}">{html.escape(entrada["mensaje"])}</span>'
            )

        cursor = self.txt_log.textCursor()
        posicion = cursor.position()
        self.txt_log.setHtml("<br>".join(lineas))
        if self.chk_autoscroll.isChecked():
            self.txt_log.moveCursor(QtGui.QTextCursor.End)
        else:
            cursor = self.txt_log.textCursor()
            cursor.setPosition(min(posicion, len(self.txt_log.toPlainText())))
            self.txt_log.setTextCursor(cursor)

    def _toggle_bitacora(self):
        self._set_bitacora_visible(not self._bitacora_visible)

    def _set_bitacora_visible(self, visible: bool):
        self._bitacora_visible = bool(visible)
        self.txt_log.setVisible(self._bitacora_visible)
        self.grupo_log.setMaximumHeight(
            self._altura_log if self._bitacora_visible else 72
        )
        self.btn_colapsar_log.setText("Ocultar" if self._bitacora_visible else "Mostrar")
        if hasattr(self, "act_bitacora"):
            self.act_bitacora.blockSignals(True)
            self.act_bitacora.setChecked(self._bitacora_visible)
            self.act_bitacora.blockSignals(False)

    def _copiar_bitacora(self):
        QtWidgets.QApplication.clipboard().setText(self.txt_log.toPlainText())
        self._mostrar_toast("Bitácora copiada al portapapeles", "ok")

    def _limpiar_bitacora(self):
        self._log_entries.clear()
        self._render_log()
        self._mostrar_toast("Bitácora limpiada", "info")

    def _exportar_bitacora(self):
        ruta, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Exportar bitácora",
            f"bitacora_{datetime.now():%Y%m%d_%H%M%S}.txt",
            "Texto (*.txt)",
        )
        if not ruta:
            return
        try:
            with open(ruta, "w", encoding="utf-8") as archivo:
                for entrada in self._log_entries:
                    archivo.write(
                        f"[{entrada['hora'].strftime('%Y-%m-%d %H:%M:%S')}] "
                        f"[{entrada['categoria']}] [{entrada['nivel']}] "
                        f"{entrada['mensaje']}\n"
                    )
            self._mostrar_toast("Bitácora exportada", "ok")
        except OSError as error:
            QtWidgets.QMessageBox.warning(self, "Exportación fallida", str(error))

    def _actualizar_kpis(self):
        if self.repositorio is None:
            return
        try:
            eventos = self.repositorio.obtener_eventos_riego(self.zona.zona_id, limite=200)
            hoy = datetime.now().date()
            eventos_hoy = []
            for evento in eventos:
                fecha = self._fecha_local(evento.get("fecha_hora"))
                if fecha is not None and fecha.date() == hoy:
                    eventos_hoy.append(evento)

            volumen = sum(
                float(evento.get("volumen_ml", 0.0))
                for evento in eventos_hoy
                if evento.get("exitoso", 1)
            )
            self.kpi_riegos.set_valor(str(len(eventos_hoy)), "eventos de hoy")
            self.kpi_volumen.set_valor(
                self._formatear_volumen(volumen), "consumo acumulado"
            )

            minutos = self.repositorio.minutos_desde_ultimo_riego(self.zona.zona_id)
            self.kpi_ultimo.set_valor(
                self._formatear_minutos(minutos), "desde el último evento"
            )
        except Exception:
            self.kpi_riegos.set_valor("—", "sin datos")
            self.kpi_volumen.set_valor("—", "sin datos")
            self.kpi_ultimo.set_valor("—", "sin datos")

    @staticmethod
    def _fecha_local(valor) -> Optional[datetime]:
        if not valor:
            return None
        try:
            texto = str(valor).replace("Z", "+00:00")
            fecha = datetime.fromisoformat(texto)
            if fecha.tzinfo is not None:
                fecha = fecha.astimezone()
            return fecha
        except ValueError:
            return None

    def _on_toggle_modo_clicked(self):
        nuevo_modo = not self.controlador.modo_manual
        try:
            self.controlador.alternar_modo(nuevo_modo)
            self._log_mensaje(
                f"Modo {'manual' if nuevo_modo else 'automático'} activado por el operador.",
                "SISTEMA",
                "ok",
            )
            self._mostrar_toast(
                f"Modo {'manual' if nuevo_modo else 'automático'} activo", "ok"
            )
            self._sincronizar_controles(actualizar_estrategia=True)
            self._actualizar_banner()
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Error de control", str(error))

    def _on_estrategia_changed(self, index: int):
        if index < 0:
            return
        nombre = self.combo_estrategia.currentText()
        if nombre == "UMBRAL_FIJO":
            estrategia = EstrategiaUmbralFija(
                umbral_minimo=self.zona.hc,
                duracion_segundos=self.zona.t_min,
            )
        elif nombre == "PROGRAMADA_HORARIO":
            estrategia = EstrategiaProgramadaHorario()
        else:
            estrategia = EstrategiaPredictiva()

        self.controlador.establecer_estrategia(estrategia)
        self._log_mensaje(
            f"Estrategia activa cambiada a {nombre}.", "SISTEMA", "info"
        )
        self._mostrar_toast(f"Estrategia activa: {nombre}", "info")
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
            exito = self.controlador.ejecutar_ciclo_riego_manual(duracion)
            if exito:
                self._log_mensaje(
                    f"Riego manual enviado: {duracion} s · {volumen}.",
                    "RIEGO",
                    "ok",
                )
                self._mostrar_toast("Comando de riego manual enviado", "ok")
            else:
                self._log_mensaje(
                    "El actuador no respondió al comando manual.", "ERROR", "error"
                )
                self._mostrar_toast("El actuador no respondió", "critical")
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Acción bloqueada", str(error))
        self._sincronizar_controles(actualizar_estrategia=False)

    def _on_detener_riego_clicked(self):
        exito = self.controlador.detener_riego_manual()
        if exito:
            self._log_mensaje("Bomba detenida manualmente.", "RIEGO", "ok")
            self._mostrar_toast("Bomba detenida", "ok")
        else:
            self._log_mensaje(
                "La orden de detención no fue confirmada.", "ERROR", "error"
            )
            self._mostrar_toast("No se pudo confirmar la detención", "critical")
        self._sincronizar_controles(actualizar_estrategia=False)

    def _on_emergencia_clicked(self):
        self.controlador.activar_parada_emergencia(
            "Activada manualmente por el operador desde el panel HMI."
        )
        self._log_mensaje(
            "Parada de emergencia activada desde el panel.", "ERROR", "critical"
        )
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

    def _on_serie_changed(self, index: int):
        clave = self.combo_series.itemData(index)
        if clave in SERIES:
            self._serie_actual = clave
            self._cambiar_serie_visual()
            self._refrescar_grafica(force=True)

    def _on_ventana_changed(self, index: int):
        ventana = self.combo_ventana.itemData(index)
        if ventana:
            self._ventana_segundos = int(ventana)
            self._refrescar_grafica(force=True)

    def _cambiar_serie_visual(self):
        config = SERIES[self._serie_actual]
        self.curva.setPen(pg.mkPen(color=config["color"], width=2.4))
        self.plot_widget.setLabel(
            "left", f"{config['etiqueta']} ({config['unidad']})"
        )
        es_humedad = self._serie_actual == "humedad_suelo"
        self.region_optima.setVisible(es_humedad)
        self.linea_hc.setVisible(es_humedad)
        self.linea_hmin.setVisible(es_humedad)
        self.linea_hmax.setVisible(es_humedad)
        if config["rango"] is not None:
            self.plot_widget.setYRange(*config["rango"], padding=0.0)
        else:
            self.plot_widget.setYRange(0.0, 50.0, padding=0.0)
        self.cursor_texto.hide()

    def _set_pausa(self, activo: bool):
        self._pausa_grafica = bool(activo)
        self.btn_pausa.blockSignals(True)
        self.btn_pausa.setChecked(self._pausa_grafica)
        self.btn_pausa.setText("Reanudar" if self._pausa_grafica else "Pausar")
        self.btn_pausa.blockSignals(False)
        self.act_pausa.blockSignals(True)
        self.act_pausa.setChecked(self._pausa_grafica)
        self.act_pausa.blockSignals(False)
        if not self._pausa_grafica:
            self._refrescar_grafica(force=True)

    def _limpiar_grafica(self):
        for serie in self._series.values():
            serie.clear()
        self._puntos_visibles = []
        self._min_sesion = None
        self._max_sesion = None
        self._humedad_anterior = None
        self.cursor_texto.hide()
        self.curva.setData([], [])
        self.lbl_ultimo_dato.setText("Último dato: —")
        self.kpi_estabilidad.set_valor("—", "muestras en banda")
        self._log_mensaje("Series de la gráfica limpiadas.", "SISTEMA", "info")
        self._mostrar_toast("Gráfica limpiada", "info")

    def _refrescar_grafica(self, force: bool = False):
        if self._pausa_grafica and not force:
            return

        config = SERIES[self._serie_actual]
        serie = self._series[self._serie_actual]
        if not serie:
            self.curva.setData([], [])
            self._puntos_visibles = []
            self.lbl_ultimo_dato.setText("Último dato: —")
            return

        limite = time.time() - self._ventana_segundos
        puntos = [(x, y) for x, y in serie if x >= limite]
        if not puntos:
            self.curva.setData([], [])
            self._puntos_visibles = []
            self.lbl_ultimo_dato.setText("Último dato: —")
            return

        xs: List[float] = []
        ys: List[float] = []
        anterior: Optional[float] = None
        for x, y in puntos:
            if anterior is not None and x - anterior > GAP_GRAFICA_S:
                xs.append(x)
                ys.append(float("nan"))
            xs.append(x)
            ys.append(y)
            anterior = x

        self.curva.setData(xs, ys, connect="finite")
        self._puntos_visibles = [(x, y) for x, y in puntos if y == y]

        if config["rango"] is not None:
            minimo, maximo = config["rango"]
            self.plot_widget.setYRange(minimo, maximo, padding=0.0)
        else:
            valores = [y for _, y in puntos]
            minimo = min(valores)
            maximo = max(valores)
            margen = max(1.0, (maximo - minimo) * 0.15)
            self.plot_widget.setYRange(minimo - margen, maximo + margen, padding=0.0)

        ultimo_x, ultimo_y = puntos[-1]
        self.lbl_ultimo_dato.setText(
            f"Último dato {self._hora_local(ultimo_x, con_fecha=True)}: "
            f"{ultimo_y:.1f} {config['unidad']}"
        )

    def _on_mouse_moved(self, pos: QtCore.QPointF):
        if not hasattr(self, "plot_widget"):
            return
        if not self.plot_widget.sceneBoundingRect().contains(pos):
            self.cursor_texto.hide()
            return
        if not self._puntos_visibles:
            self.cursor_texto.hide()
            return

        punto = self.plot_widget.plotItem.vb.mapSceneToView(pos)
        x_cercano, y_cercano = min(
            self._puntos_visibles, key=lambda p: abs(p[0] - punto.x())
        )
        config = SERIES[self._serie_actual]
        self.cursor_texto.setText(
            f"{self._hora_local(x_cercano)}  {y_cercano:.1f} {config['unidad']}"
        )
        self.cursor_texto.setPos(x_cercano, y_cercano)
        self.cursor_texto.show()

    def eventFilter(self, objeto, evento):
        if (
            hasattr(self, "plot_widget")
            and objeto is self.plot_widget.viewport()
            and evento.type() == QtCore.QEvent.Leave
        ):
            self.cursor_texto.hide()
        return super().eventFilter(objeto, evento)

    def _exportar_grafica_png(self):
        ruta, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Exportar gráfica",
            f"grafica_{datetime.now():%Y%m%d_%H%M%S}.png",
            "Imagen PNG (*.png)",
        )
        if not ruta:
            return
        try:
            from pyqtgraph.exporters import ImageExporter

            exportador = ImageExporter(self.plot_widget.plotItem)
            exportador.parameters()["width"] = 1600
            exportador.export(ruta)
            self._mostrar_toast("Gráfica exportada", "ok")
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Exportación fallida", str(error))

    def _exportar_csv(self):
        ruta, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Exportar serie",
            f"serie_{self._serie_actual}_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV (*.csv)",
        )
        if not ruta:
            return
        try:
            import csv

            config = SERIES[self._serie_actual]
            with open(ruta, "w", encoding="utf-8-sig", newline="") as archivo:
                escritor = csv.writer(archivo, delimiter=";")
                escritor.writerow(["fecha_hora_local", "valor", "unidad"])
                for timestamp, valor in self._series[self._serie_actual]:
                    escritor.writerow(
                        [
                            datetime.fromtimestamp(timestamp).isoformat(timespec="seconds"),
                            f"{valor:.3f}",
                            config["unidad"],
                        ]
                    )
            self._mostrar_toast("Serie exportada a CSV", "ok")
        except OSError as error:
            QtWidgets.QMessageBox.warning(self, "Exportación fallida", str(error))

    def _toggle_pantalla_completa(self, activo: bool):
        if activo:
            self.showFullScreen()
        else:
            self.showNormal()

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
        estado_riego = bool(self._estado_cache.get("estado_riego"))
        if estado_riego:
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
        super().closeEvent(evento)

    def resizeEvent(self, evento: QtGui.QResizeEvent):
        super().resizeEvent(evento)
        if hasattr(self, "toast"):
            self.toast.reposicionar()


def lanzar_panel_hmi(
    controlador: ControladorRiego,
    bridge_senales: Optional[TelemetriaSignalBridge] = None,
    repositorio: Optional[RepositorioOperativo] = None,
):
    """Punto de entrada para ejecutar la interfaz gráfica PySide6."""
    app = QtWidgets.QApplication.instance()
    if not app:
        app = QtWidgets.QApplication(sys.argv)
    try:
        from .login import LoginDialog
    except ImportError:
        from presentation.hmi.login import LoginDialog

    if LoginDialog().exec() != QtWidgets.QDialog.Accepted:
        return 1
    ventana = IrrigationHMIMainWindow(
        controlador=controlador,
        bridge_senales=bridge_senales,
        repositorio=repositorio,
    )
    ventana.show()
    return app.exec()


if __name__ == "__main__":
    from config import settings
    from core.models import Actuador, ZonaCultivo
    from core.strategies import EstrategiaPredictiva
    from infrastructure.persistence import RepositorioOperativo
    from simulator.virtual_esp32 import VirtualESP32

    repo = RepositorioOperativo(
        db_path=settings.DB_OPERATIVA_PATH, enable_wal=settings.SQLITE_ENABLE_WAL
    )

    zona_demo = ZonaCultivo(
        nombre_zona="Zona 1: Invernadero Ají Picante (Capsicum spp.)",
        especie="Capsicum spp.",
        humedad_critica_hc=42.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,

        duracion_min_tmin=5,
        duracion_max_tmax=30,
        intervalo_min_delta_minutos=0.5,
        caudal_bomba_q_ml_s=25.0,
        zona_id="ZONA-01",
    )
    bomba_demo = Actuador(tipo="BOMBA_RIEGO", pin_hardware=26, actuador_id="ACT-BOMBA-01")
    zona_demo.agregar_actuador(bomba_demo)
    repo.guardar_o_actualizar_zona(zona_demo)

    controlador_demo = ControladorRiego(
        zona_cultivo=zona_demo,
        actuador=bomba_demo,
        estrategia_inicial=EstrategiaPredictiva(),
        repositorio=repo,
    )
    controlador_demo.iniciar_sistema()
    bridge_demo = TelemetriaSignalBridge(controlador_demo)

    simulador = VirtualESP32(
        nodo_id="ESP32-VIRTUAL-01",
        zona_id="ZONA-01",
        intervalo_muestreo_segundos=2.0,
    )

    def on_telemetria_llegada(data: dict):
        controlador_demo.recibir_telemetria(data)
        bridge_demo.emitir_telemetria(data)

    simulador.on_telemetry_callback = on_telemetria_llegada
    simulador.start()

    codigo = lanzar_panel_hmi(controlador_demo, bridge_senales=bridge_demo, repositorio=repo)
    simulador.stop()
    sys.exit(codigo)

def construir_estrategia_predictiva_integrada(repositorio=None):
    from core.strategies import EstrategiaPredictiva
    from intelligence.rag_engine import AgentePredictivoRAG
    agente = AgentePredictivoRAG(repositorio=repositorio)
    return EstrategiaPredictiva(callback_agente_rag=agente.formular_propuesta)
