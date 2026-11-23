"""Pestaña "Estrategias" de la HMI: comparar y elegir cómo decide el sistema cuándo regar.

Cada tarjeta explica la estrategia en lenguaje claro y qué haría ahora mismo con las
lecturas actuales. Los cálculos FAO-56 quedan plegados bajo "Ver cálculos".
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional, Tuple

from PySide6 import QtCore, QtWidgets

try:
    from ..components.widgets import StatusBadge
    from ..report_formatter import generar_calculadora_hidraulica_html
    from ..theme import COLORS
except ImportError:
    from presentation.hmi.components.widgets import StatusBadge
    from presentation.hmi.report_formatter import generar_calculadora_hidraulica_html
    from presentation.hmi.theme import COLORS

HORAS_PROGRAMADAS = (6, 18)
DURACION_PROGRAMADA_S = 15


class StrategiesTabWidget(QtWidgets.QScrollArea):
    """Muestra las 3 estrategias de riego, su evaluación en vivo y la calculadora FAO-56."""

    estrategia_solicitada = QtCore.Signal(str)
    refresco_solicitado = QtCore.Signal()

    def __init__(self, zona: Any, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.zona = zona
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._construir_ui()

    def _crear_tarjeta_estrategia(
        self,
        titulo: str,
        descripcion: str,
        nombre_estrategia: str,
    ) -> Tuple[QtWidgets.QFrame, StatusBadge, QtWidgets.QLabel, QtWidgets.QPushButton]:
        card = QtWidgets.QFrame()
        card.setObjectName("metricCard")
        layout = QtWidgets.QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        cab = QtWidgets.QHBoxLayout()
        lbl_t = QtWidgets.QLabel(titulo)
        lbl_t.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {COLORS['text']};")
        badge = StatusBadge("", "neutral")
        badge.setVisible(False)
        cab.addWidget(lbl_t)
        cab.addStretch(1)
        cab.addWidget(badge)
        layout.addLayout(cab)

        desc = QtWidgets.QLabel(descripcion)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {COLORS['subtext']}; font-size: 12px;")
        layout.addWidget(desc)

        lbl_eval = QtWidgets.QLabel("")
        lbl_eval.setTextFormat(QtCore.Qt.RichText)
        lbl_eval.setWordWrap(True)
        layout.addWidget(lbl_eval)

        layout.addStretch(1)
        btn = QtWidgets.QPushButton("Usar esta estrategia")
        btn.setMinimumHeight(32)
        btn.clicked.connect(lambda: self.estrategia_solicitada.emit(nombre_estrategia))
        layout.addWidget(btn)
        return card, badge, lbl_eval, btn

    def _construir_ui(self):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        cabecera = QtWidgets.QHBoxLayout()
        lbl_intro = QtWidgets.QLabel(
            "Elige cómo decide el sistema cuándo regar. Cada tarjeta indica qué haría ahora con las lecturas actuales."
        )
        lbl_intro.setObjectName("cardDetalle")
        lbl_intro.setWordWrap(True)
        cabecera.addWidget(lbl_intro, 1)
        self.btn_refrescar_estrategias = QtWidgets.QPushButton("Actualizar")
        self.btn_refrescar_estrategias.setObjectName("btnGhost")
        self.btn_refrescar_estrategias.clicked.connect(self.refresco_solicitado.emit)
        cabecera.addWidget(self.btn_refrescar_estrategias)
        layout.addLayout(cabecera)

        fila = QtWidgets.QHBoxLayout()
        fila.setSpacing(10)
        z = self.zona
        self.card_est1, self.badge_est1, self.lbl_est1_eval, self.btn_activar_est1 = self._crear_tarjeta_estrategia(
            "Por umbral",
            f"Riega {z.t_min} s cada vez que la humedad baja de {z.hc:g} %. Simple y predecible.",
            "UMBRAL_FIJO",
        )
        self.card_est2, self.badge_est2, self.lbl_est2_eval, self.btn_activar_est2 = self._crear_tarjeta_estrategia(
            "Inteligente (predictiva)",
            f"Calcula cuánta agua le falta al suelo (FAO-56), la reparte en pulsos y espera "
            f"{z.delta_min_min:g} min entre ellos. En casos dudosos consulta a la IA y te pide aprobación.",
            "PREDICTIVA_RAG",
        )
        self.card_est3, self.badge_est3, self.lbl_est3_eval, self.btn_activar_est3 = self._crear_tarjeta_estrategia(
            "Por horario",
            f"Riega {DURACION_PROGRAMADA_S} s a las 6:00 y a las 18:00, cuando se pierde menos agua por "
            f"evaporación. No riega si el suelo ya está húmedo (≥ {z.h_max:g} %).",
            "PROGRAMADA_HORARIO",
        )
        for card in (self.card_est1, self.card_est2, self.card_est3):
            fila.addWidget(card, 1)
        layout.addLayout(fila)

        self.btn_toggle_calculos = QtWidgets.QPushButton("Ver cálculos FAO-56")
        self.btn_toggle_calculos.setObjectName("btnGhost")
        self.btn_toggle_calculos.setCheckable(True)
        fila_toggle = QtWidgets.QHBoxLayout()
        fila_toggle.addWidget(self.btn_toggle_calculos)
        fila_toggle.addStretch(1)
        layout.addLayout(fila_toggle)

        self.grupo_calc = QtWidgets.QGroupBox("Cálculos con los datos actuales (FAO-56 · Saxton-Rawls 2006)")
        l_calc = QtWidgets.QVBoxLayout(self.grupo_calc)
        l_calc.setContentsMargins(12, 10, 12, 10)
        self.txt_calculadora_hidraulica = QtWidgets.QTextEdit()
        self.txt_calculadora_hidraulica.setReadOnly(True)
        self.txt_calculadora_hidraulica.setMinimumHeight(170)
        l_calc.addWidget(self.txt_calculadora_hidraulica)
        self.grupo_calc.setVisible(False)
        self.btn_toggle_calculos.toggled.connect(self.grupo_calc.setVisible)
        layout.addWidget(self.grupo_calc)
        layout.addStretch(1)

        self.setWidget(panel)

    @staticmethod
    def _texto_ahora(texto: str, color: str) -> str:
        return f"<span style='color:{COLORS['subtext']};'>Ahora:</span> <b style='color:{color};'>{texto}</b>"

    @staticmethod
    def _proxima_ventana(ahora: datetime) -> datetime:
        for h in HORAS_PROGRAMADAS:
            candidata = ahora.replace(hour=h, minute=0, second=0, microsecond=0)
            if candidata > ahora:
                return candidata
        return (ahora + timedelta(days=1)).replace(hour=HORAS_PROGRAMADAS[0], minute=0, second=0, microsecond=0)

    def actualizar(
        self,
        nombre_activa: str,
        humedad_actual: Optional[float],
        repositorio: Optional[Any],
    ):
        z = self.zona
        hum = humedad_actual if humedad_actual is not None else z.theta_umbral_pct

        for nombre, card, badge, btn in (
            ("UMBRAL_FIJO", self.card_est1, self.badge_est1, self.btn_activar_est1),
            ("PREDICTIVA_RAG", self.card_est2, self.badge_est2, self.btn_activar_est2),
            ("PROGRAMADA_HORARIO", self.card_est3, self.badge_est3, self.btn_activar_est3),
        ):
            activa = nombre == nombre_activa
            badge.set_nivel("EN USO" if activa else "", "ok" if activa else "neutral")
            badge.setVisible(activa)
            btn.setEnabled(not activa)
            btn.setText("En uso" if activa else "Usar esta estrategia")
            card.setStyleSheet(
                f"QFrame#metricCard {{ border: 1px solid {COLORS['green'] if activa else COLORS['surface1']}; }}"
            )

        # Por umbral
        if hum <= z.hc:
            self.lbl_est1_eval.setText(self._texto_ahora(f"regaría {z.t_min} s (suelo en {hum:.1f} %)", COLORS["red"]))
        else:
            self.lbl_est1_eval.setText(
                self._texto_ahora(f"no regaría (suelo en {hum:.1f} %, mínimo {z.hc:g} %)", COLORS["green"])
            )

        # Inteligente
        dr_mm = z.dr_mm(hum)
        vol_bruto_ml = z.volumen_ml(dr_mm)
        _, vol_dosis_opt = z.calcular_dosis_optima(hum)
        from core.services.hardware import pulsos_con_arranque

        pulsos = pulsos_con_arranque(z, vol_bruto_ml if vol_bruto_ml > 0 else vol_dosis_opt, z.q_ml_s, 1.5)
        min_desde_riego = repositorio.minutos_desde_ultimo_riego(z.zona_id) if repositorio else 999.0
        restante = z.delta_min_min - min_desde_riego
        if hum > z.hc:
            texto2, color2 = f"no regaría; le faltan {vol_bruto_ml:.0f} mL para llenar el suelo", COLORS["green"]
        elif restante > 0:
            texto2, color2 = f"esperando infiltración, {restante:.0f} min para el próximo pulso", COLORS["blue"]
        else:
            texto2, color2 = f"regaría {len(pulsos)} pulso(s) de {pulsos[0]:.0f} s (≈ {vol_bruto_ml:.0f} mL)", COLORS["red"]
        self.lbl_est2_eval.setText(self._texto_ahora(texto2, color2))

        # Por horario
        proxima = self._proxima_ventana(datetime.now())
        if hum >= z.h_max:
            texto3, color3 = f"bloqueado: suelo húmedo ({hum:.1f} %)", COLORS["yellow"]
        else:
            texto3, color3 = f"próximo riego a las {proxima:%H:%M}", COLORS["text"]
        self.lbl_est3_eval.setText(self._texto_ahora(texto3, color3))

        self.txt_calculadora_hidraulica.setHtml(generar_calculadora_hidraulica_html(z, hum, pulsos, dr_mm, vol_bruto_ml))
