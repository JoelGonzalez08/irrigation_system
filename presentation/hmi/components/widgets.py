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

    def __init__(self, titulo: str, valor_inicial: str, color: str, parent=None, tamano_valor: int = 20):
        super().__init__(parent)
        self.setObjectName("metricCard")
        self._color = color
        self._tamano_valor = tamano_valor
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
            f"font-size: {self._tamano_valor}px; font-weight: 800; color: {color}; font-family: {MONO_FONT_FAMILY};"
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


class BarraHumedad(QtWidgets.QWidget):
    """Barra horizontal con las zonas de humedad del suelo y un marcador del valor actual.

    Zonas: crítica (< Hc), baja (Hc–Hmin), óptima (Hmin–Hmax) y exceso (> Hmax).
    """

    def __init__(self, hc: float, h_min: float, h_max: float, parent=None):
        super().__init__(parent)
        self.hc, self.h_min, self.h_max = float(hc), float(h_min), float(h_max)
        # Escala centrada en la zona útil para que la banda óptima se distinga bien
        self.escala_min = max(0.0, self.hc - 10.0)
        self.escala_max = self.h_max + 10.0
        self.valor: Optional[float] = None
        self.setMinimumHeight(30)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def set_valor(self, valor: Optional[float]):
        self.valor = valor
        self.update()

    def _x(self, v: float, ancho: float) -> float:
        return max(0.0, min(1.0, (v - self.escala_min) / (self.escala_max - self.escala_min))) * ancho

    def paintEvent(self, _evento):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        ancho, alto_barra, y0 = float(self.width()), 10.0, 4.0
        tramos = (
            (self.escala_min, self.hc, COLORS["red"]),
            (self.hc, self.h_min, COLORS["yellow"]),
            (self.h_min, self.h_max, COLORS["green"]),
            (self.h_max, self.escala_max, COLORS["blue"]),
        )
        for ini, fin, color in tramos:
            if fin <= ini:
                continue
            c = QtGui.QColor(color)
            c.setAlpha(150)
            p.fillRect(QtCore.QRectF(self._x(ini, ancho), y0, self._x(fin, ancho) - self._x(ini, ancho), alto_barra), c)

        fuente = p.font()
        fuente.setPointSizeF(7.5)
        p.setFont(fuente)
        p.setPen(QtGui.QColor(COLORS["subtext"]))
        for v in sorted({self.hc, self.h_min, self.h_max}):
            x = self._x(v, ancho)
            p.drawText(QtCore.QRectF(x - 20, y0 + alto_barra + 1, 40, 12), QtCore.Qt.AlignCenter, f"{v:g}%")

        if self.valor is not None:
            x = self._x(self.valor, ancho)
            p.setPen(QtGui.QPen(QtGui.QColor(COLORS["text"]), 2))
            p.drawLine(QtCore.QPointF(x, y0 - 3), QtCore.QPointF(x, y0 + alto_barra + 3))
        p.end()


class PanelAccion(QtWidgets.QFrame):
    """Tarjeta que explica en lenguaje claro qué está haciendo o hará el sistema."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("metricCard")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)
        self.lbl_titulo = QtWidgets.QLabel("QUÉ ESTÁ HACIENDO EL SISTEMA")
        self.lbl_titulo.setObjectName("cardTitle")
        layout.addWidget(self.lbl_titulo)
        self.lbl_principal = QtWidgets.QLabel("Esperando datos del sensor…")
        self.lbl_principal.setWordWrap(True)
        layout.addWidget(self.lbl_principal)
        self.lbl_secundario = QtWidgets.QLabel("")
        self.lbl_secundario.setObjectName("cardDetalle")
        self.lbl_secundario.setWordWrap(True)
        layout.addWidget(self.lbl_secundario)
        layout.addStretch(1)
        self.set_texto("Esperando datos del sensor…", "", "neutral")

    def set_texto(self, principal: str, secundario: str = "", nivel: str = "neutral"):
        color = {
            "ok": COLORS["green"], "warn": COLORS["yellow"], "critical": COLORS["red"],
            "info": COLORS["blue"], "neutral": COLORS["text"],
        }.get(nivel, COLORS["text"])
        self.lbl_principal.setText(principal)
        self.lbl_principal.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {color};")
        self.lbl_secundario.setText(secundario)
        self.lbl_secundario.setVisible(bool(secundario))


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
