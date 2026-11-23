"""Pestaña 1 de la HMI: Telemetría y Dinámica Ambiental en tiempo real (PyQtGraph)."""

from __future__ import annotations

import csv
import time
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional, Tuple

from PySide6 import QtCore, QtWidgets
import pyqtgraph as pg

try:
    from ..theme import COLORS
except ImportError:
    from presentation.hmi.theme import COLORS


MAX_PUNTOS_GRAFICA = 1200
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


class EjeHoraLocal(pg.DateAxisItem):
    """Eje temporal que siempre muestra hora local legible (HH:MM o HH:MM:SS).

    DateAxisItem cambia a formato de milisegundos ("06.000") cuando la ventana de
    datos es de pocos segundos; para un operador eso no es legible.
    """

    def tickStrings(self, values, scale, spacing):
        formato = "%H:%M" if spacing >= 60 else "%H:%M:%S"
        textos = []
        for v in values:
            try:
                textos.append(datetime.fromtimestamp(v).strftime(formato))
            except (OverflowError, OSError, ValueError):
                textos.append("")
        return textos


class TelemetryTabWidget(QtWidgets.QGroupBox):
    """Encapsula la gráfica interactiva en vivo, rango dinámico, tooltips y exportación."""

    notificacion = QtCore.Signal(str, str)
    bitacora_evento = QtCore.Signal(str, str, str)
    limpieza_solicitada = QtCore.Signal()
    pausa_cambiada = QtCore.Signal(bool)

    def __init__(self, zona: Any, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__("Evolución reciente", parent)
        self.zona = zona
        self._serie_actual = "humedad_suelo"
        self._ventana_segundos = 300
        self._pausa_grafica = False
        self._series: Dict[str, Deque[Tuple[float, float]]] = {
            clave: deque(maxlen=MAX_PUNTOS_GRAFICA) for clave in SERIES
        }
        self._puntos_visibles: List[Tuple[float, float]] = []

        self._construir_ui()
        self._conectar_eventos()

    def _construir_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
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
            axisItems={"bottom": EjeHoraLocal(orientation="bottom")}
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
            label=(f"Hc = Hmin {self.zona.hc:g}%" if abs(self.zona.hc - self.zona.h_min) < 0.05
                   else f"Hc {self.zona.hc:g}%"),
            labelOpts={"position": 0.94, "color": COLORS["red"], "anchors": [(1, 1), (1, 1)]},
        )
        self.linea_hmin = pg.InfiniteLine(
            pos=self.zona.h_min,
            angle=0,
            movable=False,
            pen=pg.mkPen(color=COLORS["green"], width=1.0, style=QtCore.Qt.DotLine),
            label=(None if abs(self.zona.hc - self.zona.h_min) < 0.05 else f"Hmin {self.zona.h_min:g}%"),
            labelOpts={"position": 0.06, "color": COLORS["green"], "anchors": [(0, 0), (0, 0)]},
        )
        self.linea_hmax = pg.InfiniteLine(
            pos=self.zona.h_max,
            angle=0,
            movable=False,
            pen=pg.mkPen(color=COLORS["green"], width=1.0, style=QtCore.Qt.DotLine),
            label=f"Hmax {self.zona.h_max:g}%",
            labelOpts={"position": 0.06, "color": COLORS["green"], "anchors": [(0, 1), (0, 1)]},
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

    def _conectar_eventos(self):
        self.combo_series.currentIndexChanged.connect(self._on_serie_changed)
        self.combo_ventana.currentIndexChanged.connect(self._on_ventana_changed)
        self.btn_pausa.toggled.connect(self.set_pausa)
        self.btn_limpiar_grafica.clicked.connect(self.limpiar_grafica)
        self.btn_png.clicked.connect(self.exportar_png)
        self.btn_csv.clicked.connect(self.exportar_csv)

    @staticmethod
    def _hora_local(timestamp: float, con_fecha: bool = False) -> str:
        formato = "%d/%m %H:%M:%S" if con_fecha else "%H:%M:%S"
        return datetime.fromtimestamp(timestamp).strftime(formato)

    def agregar_muestra(
        self,
        timestamp: float,
        humedad: Optional[float],
        temperatura: Optional[float],
        humedad_ambiente: Optional[float],
    ):
        if humedad is not None:
            self._series["humedad_suelo"].append((timestamp, humedad))
        if temperatura is not None:
            self._series["temperatura"].append((timestamp, temperatura))
        if humedad_ambiente is not None:
            self._series["humedad_ambiente"].append((timestamp, humedad_ambiente))

    def _on_serie_changed(self, index: int):
        clave = self.combo_series.itemData(index)
        if clave in SERIES:
            self._serie_actual = clave
            self.cambiar_serie_visual()
            self.refrescar_grafica(force=True)

    def _on_ventana_changed(self, index: int):
        ventana = self.combo_ventana.itemData(index)
        if ventana:
            self._ventana_segundos = int(ventana)
            self.refrescar_grafica(force=True)

    def rango_y_humedad_suelo(self, valores: Optional[List[float]] = None) -> Tuple[float, float]:
        if self.zona.h_max <= 30.0:
            base_min = max(0.0, self.zona.theta_wp_pct - 3.0)
            base_max = min(100.0, max(24.0, self.zona.h_max + 4.5))
        else:
            base_min, base_max = 0.0, 100.0
        if valores:
            v_min = min(valores)
            v_max = max(valores)
            # Margen bajo el 0 % para que una lectura de 0 no quede pegada al borde del gráfico
            base_min = max(-2.0, min(base_min, v_min - 2.5))
            base_max = min(100.0, max(base_max, v_max + 3.5))
        return base_min, base_max

    def cambiar_serie_visual(self):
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
        if es_humedad:
            y_min, y_max = self.rango_y_humedad_suelo()
            self.plot_widget.setYRange(y_min, y_max, padding=0.0)
        elif config["rango"] is not None:
            self.plot_widget.setYRange(*config["rango"], padding=0.0)
        else:
            self.plot_widget.setYRange(0.0, 50.0, padding=0.0)
        self.cursor_texto.hide()

    def set_pausa(self, activo: bool):
        self._pausa_grafica = bool(activo)
        self.btn_pausa.blockSignals(True)
        self.btn_pausa.setChecked(self._pausa_grafica)
        self.btn_pausa.setText("Reanudar" if self._pausa_grafica else "Pausar")
        self.btn_pausa.blockSignals(False)
        self.pausa_cambiada.emit(self._pausa_grafica)
        if not self._pausa_grafica:
            self.refrescar_grafica(force=True)

    def limpiar_grafica(self):
        for serie in self._series.values():
            serie.clear()
        self._puntos_visibles = []
        self.cursor_texto.hide()
        self.curva.setData([], [])
        self.lbl_ultimo_dato.setText("Último dato: —")
        self.limpieza_solicitada.emit()
        self.bitacora_evento.emit("Series de la gráfica limpiadas.", "SISTEMA", "info")
        self.notificacion.emit("Gráfica limpiada", "info")

    def refrescar_grafica(self, force: bool = False):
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

        valores = [y for _, y in puntos]
        if self._serie_actual == "humedad_suelo":
            minimo, maximo = self.rango_y_humedad_suelo(valores)
            self.plot_widget.setYRange(minimo, maximo, padding=0.0)
        elif config["rango"] is not None:
            minimo, maximo = config["rango"]
            self.plot_widget.setYRange(minimo, maximo, padding=0.0)
        else:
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
        if not self.plot_widget.sceneBoundingRect().contains(pos) or not self._puntos_visibles:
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
        if objeto is self.plot_widget.viewport() and evento.type() == QtCore.QEvent.Leave:
            self.cursor_texto.hide()
        return super().eventFilter(objeto, evento)

    def exportar_png(self):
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
            self.notificacion.emit("Gráfica exportada", "ok")
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Exportación fallida", str(error))

    def exportar_csv(self):
        ruta, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Exportar serie",
            f"serie_{self._serie_actual}_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV (*.csv)",
        )
        if not ruta:
            return
        try:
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
            self.notificacion.emit("Serie exportada a CSV", "ok")
        except OSError as error:
            QtWidgets.QMessageBox.warning(self, "Exportación fallida", str(error))
