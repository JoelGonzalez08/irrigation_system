"""Widgets reutilizables para el panel HMI SCADA del sistema de riego."""

from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets

try:
    from ..theme import COLORS, MONO_FONT_FAMILY
except ImportError:
    from presentation.hmi.theme import COLORS, MONO_FONT_FAMILY


def _repolish(widget: QtWidgets.QWidget):
    estilo = widget.style()
    estilo.unpolish(widget)
    estilo.polish(widget)
    widget.update()


class StatusBadge(QtWidgets.QLabel):
    """Etiqueta compacta de instrumentación con nivel visual formal."""

    def __init__(self, texto: str = "", nivel: str = "neutral", parent=None):
        super().__init__(texto, parent)
        self.setObjectName("statusBadge")
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.setMinimumHeight(26)
        self.set_nivel(texto, nivel)

    def set_nivel(self, texto: Optional[str] = None, nivel: str = "neutral"):
        if texto is not None:
            self.setText(texto)
        self.setProperty("nivel", nivel)
        _repolish(self)


class MetricCard(QtWidgets.QFrame):
    """Tarjeta de métrica con valor, pill de estado y estadísticas de sesión."""

    ESTADOS = {
        "ok": "ÓPTIMO",
        "warn": "ATENCIÓN",
        "critical": "CRÍTICO",
        "neutral": "INACTIVO",
        "offline": "SIN DATOS",
    }

    def __init__(self, titulo: str, valor_inicial: str, color: str, parent=None):
        super().__init__(parent)
        self.setObjectName("metricCard")
        self._color = color
        self.setMinimumHeight(78)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)

        cabecera = QtWidgets.QHBoxLayout()
        cabecera.setContentsMargins(0, 0, 0, 0)
        cabecera.setSpacing(6)

        self.lbl_titulo = QtWidgets.QLabel(titulo)
        self.lbl_titulo.setObjectName("cardTitle")
        cabecera.addWidget(self.lbl_titulo)
        cabecera.addStretch(1)

        self.lbl_estado = QtWidgets.QLabel("INACTIVO")
        self.lbl_estado.setObjectName("estadoPill")
        self.lbl_estado.setAlignment(QtCore.Qt.AlignCenter)
        self.lbl_estado.setProperty("estado", "neutral")
        cabecera.addWidget(self.lbl_estado)
        layout.addLayout(cabecera)

        self.lbl_valor = QtWidgets.QLabel(valor_inicial)
        self.lbl_valor.setObjectName("lblValor")
        self._aplicar_color_valor()
        layout.addWidget(self.lbl_valor)

        self.lbl_detalle = QtWidgets.QLabel("")
        self.lbl_detalle.setObjectName("cardDetalle")
        self.lbl_detalle.setWordWrap(True)
        layout.addWidget(self.lbl_detalle)

        self.lbl_stats = QtWidgets.QLabel("")
        self.lbl_stats.setObjectName("cardStats")
        layout.addWidget(self.lbl_stats)

    def _aplicar_color_valor(self, color: Optional[str] = None):
        color = color or self._color
        self.lbl_valor.setStyleSheet(
            f"font-size: 20px; font-weight: 800; color: {color}; font-family: {MONO_FONT_FAMILY};"
        )

    def actualizar_valor(self, texto: str, color: Optional[str] = None):
        self.lbl_valor.setText(texto)
        self._aplicar_color_valor(color)

    def actualizar_estado(self, estado: str, texto: Optional[str] = None):
        texto = texto or self.ESTADOS.get(estado, "INACTIVO")
        self.lbl_estado.setText(texto)
        self.lbl_estado.setProperty("estado", estado)
        _repolish(self.lbl_estado)

    def actualizar_detalle(self, texto: str):
        self.lbl_detalle.setText(texto)

    def actualizar_stats(self, texto: str):
        self.lbl_stats.setText(texto)


class KpiTile(QtWidgets.QFrame):
    """Indicador compacto de instrumentación de la franja superior."""

    def __init__(self, titulo: str, valor: str = "—", sub: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("kpiTile")
        self.setMinimumHeight(52)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(1)

        self.lbl_titulo = QtWidgets.QLabel(titulo.upper())
        self.lbl_titulo.setObjectName("kpiTitle")
        layout.addWidget(self.lbl_titulo)

        self.lbl_valor = QtWidgets.QLabel(valor)
        self.lbl_valor.setObjectName("kpiValue")
        layout.addWidget(self.lbl_valor)

        self.lbl_sub = QtWidgets.QLabel(sub)
        self.lbl_sub.setObjectName("kpiSub")
        layout.addWidget(self.lbl_sub)

    def set_valor(self, valor: str, sub: Optional[str] = None):
        self.lbl_valor.setText(valor)
        if sub is not None:
            self.lbl_sub.setText(sub)


class Banner(QtWidgets.QFrame):
    """Banda formal de aviso operativo persistente con acuse de recibo."""

    cerrado = QtCore.Signal()

    ICONOS = {
        "info": "[INFO]",
        "warn": "[PRECAUCIÓN]",
        "critical": "[ALARMA CRÍTICA]",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        self.setProperty("nivel", "info")
        self.setVisible(False)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 10, 6)
        layout.setSpacing(10)

        self.lbl_icono = QtWidgets.QLabel("[INFO]")
        self.lbl_icono.setObjectName("bannerIcon")
        layout.addWidget(self.lbl_icono)

        self.lbl_texto = QtWidgets.QLabel("")
        self.lbl_texto.setObjectName("bannerTexto")
        self.lbl_texto.setWordWrap(True)
        layout.addWidget(self.lbl_texto, 1)

        self.btn_cerrar = QtWidgets.QToolButton()
        self.btn_cerrar.setText("DESCARTAR")
        self.btn_cerrar.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.btn_cerrar.setToolTip("Reconocer y descartar aviso operativo")
        self.btn_cerrar.setStyleSheet(
            f"QToolButton {{ background: {COLORS['surface1']}; border: 1px solid {COLORS['surface2']}; "
            f"color: {COLORS['subtext']}; font-size: 10px; font-weight: 800; font-family: {MONO_FONT_FAMILY}; "
            f"padding: 3px 8px; border-radius: 3px; }}"
            f"QToolButton:hover {{ background: {COLORS['surface2']}; color: {COLORS['text']}; border-color: {COLORS['blue']}; }}"
        )
        self.btn_cerrar.clicked.connect(self._cerrar)
        layout.addWidget(self.btn_cerrar)

    def mostrar(self, texto: str, nivel: str = "info"):
        self.lbl_texto.setText(texto)
        self.lbl_icono.setText(self.ICONOS.get(nivel, "[INFO]"))
        self.setProperty("nivel", nivel)
        _repolish(self)
        self.setVisible(True)

    def ocultar(self):
        self.setVisible(False)

    def _cerrar(self):
        self.ocultar()
        self.cerrado.emit()


class Toast(QtWidgets.QLabel):
    """Notificación técnica flotante no bloqueante para confirmar acciones operativas."""

    def __init__(self, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setProperty("nivel", "info")
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.setVisible(False)

        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def mostrar(self, texto: str, nivel: str = "info", duracion_ms: int = 3200):
        self.setText(f"[SYS] {texto}")
        self.setProperty("nivel", nivel)
        _repolish(self)
        self.adjustSize()
        self.reposicionar()
        self.raise_()
        self.show()
        self._timer.start(duracion_ms)

    def reposicionar(self):
        padre = self.parentWidget()
        if not padre:
            return
        x = max(8, (padre.width() - self.width()) // 2)
        y = max(8, padre.height() - self.height() - 42)
        self.move(x, y)
