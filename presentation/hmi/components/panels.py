"""Paneles laterales e inferiores reutilizables de la HMI SCADA (Control y Bitácora)."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any, List, Optional

from PySide6 import QtCore, QtGui, QtWidgets

try:
    from ..theme import COLORS
except ImportError:
    from presentation.hmi.theme import COLORS


NIVELES_LOG = {
    "info": COLORS["subtext"],
    "ok": COLORS["green"],
    "warn": COLORS["yellow"],
    "error": COLORS["red"],
    "critical": COLORS["red"],
}


class ControlPanelWidget(QtWidgets.QGroupBox):
    """Panel derecho de operación manual, estrategia y parada de emergencia."""

    def __init__(self, zona: Any, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__("Operación y mando", parent)
        self.zona = zona
        self.setMinimumWidth(260)
        self._construir_ui()

    @staticmethod
    def _formatear_volumen(volumen_ml: float) -> str:
        if volumen_ml >= 1000.0:
            return f"{volumen_ml / 1000.0:.2f} L"
        return f"{volumen_ml:.0f} ml"

    def _construir_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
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
        self.actualizar_volumen_estimado()

        self.btn_regar_manual = QtWidgets.QPushButton("Activar Riego Manual")
        self.btn_regar_manual.setEnabled(False)
        self.btn_regar_manual.setMinimumHeight(32)
        self.btn_regar_manual.setToolTip("Requiere modo manual y confirmación")
        controles.addWidget(self.btn_regar_manual)

        self.btn_detener_riego = QtWidgets.QPushButton("Detener Riego")
        self.btn_detener_riego.setObjectName("btnSecundario")
        self.btn_detener_riego.setEnabled(False)
        self.btn_detener_riego.setMinimumHeight(32)
        self.btn_detener_riego.setToolTip("Cortar el riego manual en curso")
        controles.addWidget(self.btn_detener_riego)

        sep_hid = QtWidgets.QFrame()
        sep_hid.setFrameShape(QtWidgets.QFrame.HLine)
        sep_hid.setStyleSheet(f"color: {COLORS['surface1']}; margin-top: 4px;")
        controles.addWidget(sep_hid)

        lbl_ficha = QtWidgets.QLabel(
            f"<div style='color:{COLORS['subtext']}; font-size:10px; line-height:1.45;'>"
            f"<b style='color:{COLORS['blue']};'>FICHA HIDRÁULICA ACTIVA</b><br>"
            f"• Suelo: Franco-Arenoso<br>"
            f"• &theta;<sub>FC</sub>={self.zona.theta_fc*100:.0f}% · &theta;<sub>WP</sub>={self.zona.theta_wp*100:.0f}% · H<sub>c</sub>={self.zona.hc:.0f}%<br>"
            f"• TAW={self.zona.taw_mm:.0f} mm · RAW={self.zona.raw_mm:.0f} mm<br>"
            f"• I<sub>b</sub>={self.zona.ib_mm_h:.0f} mm/h · &Delta;<sub>min</sub>={self.zona.delta_min_min:.1f} min<br>"
            f"• Caudal Q={self.zona.q_ml_s:.0f} mL/s · t<sub>0</sub>=1.5 s"
            f"</div>"
        )
        lbl_ficha.setWordWrap(True)
        controles.addWidget(lbl_ficha)

        controles.addStretch(1)
        scroll.setWidget(contenido)
        layout.addWidget(scroll, 1)

        self.btn_emergencia = QtWidgets.QPushButton("PARADA DE EMERGENCIA [E-STOP]")
        self.btn_emergencia.setObjectName("btnEmergencia")
        self.btn_emergencia.setMinimumHeight(38)
        self.btn_emergencia.setToolTip("Detiene la bomba de inmediato y bloquea el sistema")
        layout.addWidget(self.btn_emergencia)

        self.btn_reset_emergencia = QtWidgets.QPushButton("Restablecer Parada")
        self.btn_reset_emergencia.setObjectName("btnReset")
        self.btn_reset_emergencia.setEnabled(False)
        self.btn_reset_emergencia.setMinimumHeight(32)
        self.btn_reset_emergencia.setToolTip("Disponible únicamente tras una parada de emergencia")
        layout.addWidget(self.btn_reset_emergencia)

    def actualizar_volumen_estimado(self):
        duracion = self.spin_duracion_manual.value()
        volumen = self.zona.calcular_volumen(duracion)
        self.lbl_volumen_estimado.setText(
            f"Volumen estimado: {self._formatear_volumen(volumen)}"
        )


class BitacoraPanelWidget(QtWidgets.QGroupBox):
    """Panel inferior colapsable de bitácora de eventos con filtrado y exportación."""

    notificacion = QtCore.Signal(str, str)
    visibilidad_cambiada = QtCore.Signal(bool)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__("Bitácora de eventos", parent)
        self._altura_log = 120
        self._bitacora_visible = True
        self._log_entries: List[dict] = []
        self.setMaximumHeight(self._altura_log)
        self._construir_ui()
        self._conectar_eventos()

    def _construir_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(4)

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

    def _conectar_eventos(self):
        self.combo_filtro_log.currentIndexChanged.connect(self.render_log)
        self.chk_autoscroll.toggled.connect(self.render_log)
        self.btn_colapsar_log.clicked.connect(self.toggle)
        self.btn_copiar_log.clicked.connect(self.copiar)
        self.btn_limpiar_log.clicked.connect(self.limpiar)
        self.btn_exportar_log.clicked.connect(self.exportar)

    def log_mensaje(self, mensaje: str, categoria: str = "SISTEMA", nivel: str = "info"):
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
        self.render_log()

    def render_log(self):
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

    def toggle(self):
        self.set_visible_log(not self._bitacora_visible)

    def set_visible_log(self, visible: bool):
        self._bitacora_visible = bool(visible)
        self.txt_log.setVisible(self._bitacora_visible)
        self.setMaximumHeight(self._altura_log if self._bitacora_visible else 72)
        self.btn_colapsar_log.setText("Ocultar" if self._bitacora_visible else "Mostrar")
        self.visibilidad_cambiada.emit(self._bitacora_visible)

    def copiar(self):
        QtWidgets.QApplication.clipboard().setText(self.txt_log.toPlainText())
        self.notificacion.emit("Bitácora copiada al portapapeles", "ok")

    def limpiar(self):
        self._log_entries.clear()
        self.render_log()
        self.notificacion.emit("Bitácora limpiada", "info")

    def exportar(self):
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
            self.notificacion.emit("Bitácora exportada", "ok")
        except OSError as error:
            QtWidgets.QMessageBox.warning(self, "Exportación fallida", str(error))
