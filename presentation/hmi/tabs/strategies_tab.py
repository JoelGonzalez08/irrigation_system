"""Pestaña 3 de la HMI: Estrategias de Control y Calculadora Hidráulica FAO-56."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional, Tuple

from PySide6 import QtCore, QtWidgets

try:
    from ..components.widgets import StatusBadge
    from ..report_formatter import generar_calculadora_hidraulica_html
    from ..theme import COLORS, MONO_FONT_FAMILY
except ImportError:
    from presentation.hmi.components.widgets import StatusBadge
    from presentation.hmi.report_formatter import generar_calculadora_hidraulica_html
    from presentation.hmi.theme import COLORS, MONO_FONT_FAMILY


class StrategiesTabWidget(QtWidgets.QScrollArea):
    """Muestra y compara en vivo las 3 estrategias GoF y la calculadora hidráulica."""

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
        badge_inicial: str,
        nivel_badge: str,
        descripcion_html: str,
        eval_inicial: str,
        texto_boton: str,
        nombre_estrategia: str,
    ) -> Tuple[QtWidgets.QFrame, StatusBadge, QtWidgets.QLabel, QtWidgets.QPushButton]:
        """Helper parametrizado para evitar duplicación en las 3 tarjetas de estrategia."""
        card = QtWidgets.QFrame()
        card.setObjectName("metricCard")
        layout = QtWidgets.QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        cab = QtWidgets.QHBoxLayout()
        lbl_t = QtWidgets.QLabel(titulo)
        lbl_t.setObjectName("cardTitle")
        badge = StatusBadge(badge_inicial, nivel_badge)
        cab.addWidget(lbl_t)
        cab.addStretch(1)
        cab.addWidget(badge)
        layout.addLayout(cab)

        desc = QtWidgets.QLabel(descripcion_html)
        desc.setTextFormat(QtCore.Qt.RichText)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {COLORS['subtext']}; font-size: 11px;")
        layout.addWidget(desc)

        lbl_eval = QtWidgets.QLabel(eval_inicial)
        lbl_eval.setTextFormat(QtCore.Qt.RichText)  # los textos usan entidades HTML (&theta;, &rarr;)
        lbl_eval.setWordWrap(True)
        lbl_eval.setStyleSheet(
            f"color: {COLORS['text']}; font-weight: 700; font-family: {MONO_FONT_FAMILY}; font-size: 11px;"
        )
        layout.addWidget(lbl_eval)

        layout.addStretch(1)
        btn = QtWidgets.QPushButton(texto_boton)
        btn.clicked.connect(lambda: self.estrategia_solicitada.emit(nombre_estrategia))
        layout.addWidget(btn)
        return card, badge, lbl_eval, btn

    def _construir_ui(self):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        cabecera = QtWidgets.QHBoxLayout()
        cabecera.setSpacing(8)
        self.lbl_estrategia_actual_panel = StatusBadge("ESTRATEGIA ACTIVA: PREDICTIVA_RAG", "info")
        self.lbl_estrategia_regla_badge = StatusBadge("COMPUERTA: NOMINAL", "ok")
        self.lbl_estrategia_accion_badge = StatusBadge("ACCIÓN: SUPERVISIÓN EN VIVO", "neutral")
        cabecera.addWidget(self.lbl_estrategia_actual_panel)
        cabecera.addWidget(self.lbl_estrategia_regla_badge)
        cabecera.addWidget(self.lbl_estrategia_accion_badge)
        cabecera.addStretch(1)

        self.btn_refrescar_estrategias = QtWidgets.QPushButton("ACTUALIZAR ANÁLISIS EN VIVO")
        self.btn_refrescar_estrategias.setObjectName("btnSecundario")
        self.btn_refrescar_estrategias.setMinimumHeight(28)
        self.btn_refrescar_estrategias.clicked.connect(self.refresco_solicitado.emit)
        cabecera.addWidget(self.btn_refrescar_estrategias)
        layout.addLayout(cabecera)

        fila_estrategias = QtWidgets.QHBoxLayout()
        fila_estrategias.setSpacing(10)

        self.card_est1, self.badge_est1, self.lbl_est1_eval, self.btn_activar_est1 = self._crear_tarjeta_estrategia(
            titulo="1. UMBRAL FIJO (REACTIVO)",
            badge_inicial="STANDBY",
            nivel_badge="neutral",
            descripcion_html=(
                "<b>Modelo:</b> Control tipo histeresis / termostato.<br>"
                f"<b>Disparo:</b> &theta; &le; H<sub>c</sub> ({self.zona.hc:.1f}%)<br>"
                f"<b>Corte:</b> &theta; &ge; H<sub>max</sub> ({self.zona.h_max:.1f}%) o timeout t<sub>max</sub> ({self.zona.t_max}s)<br>"
                f"<b>Dosis:</b> Pulso continuo fijo t<sub>min</sub> = {self.zona.t_min} s"
            ),
            eval_inicial="Evaluando condición...",
            texto_boton="ACTIVAR UMBRAL FIJO",
            nombre_estrategia="UMBRAL_FIJO",
        )
        fila_estrategias.addWidget(self.card_est1, 1)

        self.card_est2, self.badge_est2, self.lbl_est2_eval, self.btn_activar_est2 = self._crear_tarjeta_estrategia(
            titulo="2. PREDICTIVA RAG CIBERFÍSICA",
            badge_inicial="ACTIVA",
            nivel_badge="ok",
            descripcion_html=(
                "<b>Modelo:</b> Multinivel F01-F34 + Gemini RAG.<br>"
                "<b>Nivel 1:</b> Fail-safe físico de hardware y watchdog.<br>"
                f"<b>Nivel 2:</b> Lámina F<sub>28</sub>, pulsos F<sub>32</sub> por I<sub>b</sub>={self.zona.ib_mm_h:.0f} mm/h, &Delta;<sub>min</sub>={self.zona.delta_min_min:.0f} min.<br>"
                "<b>Nivel 3:</b> Razonamiento LLM, prevención de estrés y gobernanza HITL."
            ),
            eval_inicial="Evaluando compuertas multinivel...",
            texto_boton="ACTIVAR PREDICTIVA RAG",
            nombre_estrategia="PREDICTIVA_RAG",
        )
        fila_estrategias.addWidget(self.card_est2, 1)

        self.card_est3, self.badge_est3, self.lbl_est3_eval, self.btn_activar_est3 = self._crear_tarjeta_estrategia(
            titulo="3. HORARIO PROGRAMADO",
            badge_inicial="STANDBY",
            nivel_badge="neutral",
            descripcion_html=(
                "<b>Modelo:</b> Ventanas temporales fijas.<br>"
                "<b>Horarios:</b> 06:00 y 18:00 (mínima evapotranspiración improductiva FAO-56).<br>"
                f"<b>Seguridad:</b> Bloqueado si &theta; &ge; H<sub>max</sub> ({self.zona.h_max:.1f}%) para evitar hipoxia radicular.<br>"
                f"<b>Dosis:</b> 15 s ({self.zona.calcular_volumen(15):.0f} mL)"
            ),
            eval_inicial="Evaluando ventana temporal...",
            texto_boton="ACTIVAR HORARIO",
            nombre_estrategia="PROGRAMADA_HORARIO",
        )
        fila_estrategias.addWidget(self.card_est3, 1)

        layout.addLayout(fila_estrategias)

        grupo_calc = QtWidgets.QGroupBox("Calculadora hidráulica en tiempo real (Fórmulas F01-F34 / FAO-56)")
        l_calc = QtWidgets.QVBoxLayout(grupo_calc)
        l_calc.setContentsMargins(12, 10, 12, 10)
        l_calc.setSpacing(6)

        self.txt_calculadora_hidraulica = QtWidgets.QTextEdit()
        self.txt_calculadora_hidraulica.setReadOnly(True)
        self.txt_calculadora_hidraulica.setMinimumHeight(150)
        l_calc.addWidget(self.txt_calculadora_hidraulica)
        layout.addWidget(grupo_calc)

        self.setWidget(panel)

    def actualizar(
        self,
        nombre_activa: str,
        humedad_actual: Optional[float],
        repositorio: Optional[Any],
    ):
        hum = humedad_actual if humedad_actual is not None else self.zona.theta_umbral_pct
        hc = self.zona.hc
        hmax = self.zona.h_max

        self.lbl_estrategia_actual_panel.set_nivel(f"ESTRATEGIA ACTIVA: {nombre_activa}", "info")
        self.badge_est1.set_nivel("ACTIVA" if nombre_activa == "UMBRAL_FIJO" else "STANDBY", "ok" if nombre_activa == "UMBRAL_FIJO" else "neutral")
        self.badge_est2.set_nivel("ACTIVA" if nombre_activa == "PREDICTIVA_RAG" else "STANDBY", "ok" if nombre_activa == "PREDICTIVA_RAG" else "neutral")
        self.badge_est3.set_nivel("ACTIVA" if nombre_activa == "PROGRAMADA_HORARIO" else "STANDBY", "ok" if nombre_activa == "PROGRAMADA_HORARIO" else "neutral")

        if hum <= hc:
            cond_est1 = f"[DISPARADA] &theta; = {hum:.1f}% &le; Hc ({hc:.1f}%) &rarr; RIEGO REQUERIDO ({self.zona.t_min} s)"
            color_est1 = COLORS["red"]
        else:
            cond_est1 = f"[EN ESPERA] &theta; = {hum:.1f}% &gt; Hc ({hc:.1f}%) &rarr; Margen de seguridad +{hum - hc:.1f}%"
            color_est1 = COLORS["green"]
        self.lbl_est1_eval.setText(cond_est1)
        self.lbl_est1_eval.setStyleSheet(f"color: {color_est1}; font-weight: 700; font-family: {MONO_FONT_FAMILY}; font-size: 11px;")

        dr_mm = self.zona.dr_mm(hum)
        vol_bruto_ml = self.zona.volumen_ml(dr_mm)
        _, vol_dosis_opt = self.zona.calcular_dosis_optima(hum)
        from core.services.hardware import pulsos_con_arranque

        pulsos = pulsos_con_arranque(self.zona, vol_bruto_ml if vol_bruto_ml > 0 else vol_dosis_opt, self.zona.q_ml_s, 1.5)
        min_desde_riego = repositorio.minutos_desde_ultimo_riego(self.zona.zona_id) if repositorio else 999.0
        descanso_ok = min_desde_riego >= self.zona.delta_min_min

        desc_txt = (
            f"[INFILTRACIÓN OK] {min_desde_riego:.1f} min &ge; &Delta;min ({self.zona.delta_min_min:.0f} min)"
            if descanso_ok
            else f"[BLOQUEO INFILTRACIÓN] Restan {self.zona.delta_min_min - min_desde_riego:.1f} min"
        )
        self.lbl_est2_eval.setText(
            f"Déficit Dr: {dr_mm:.2f} mm | Vol: {vol_bruto_ml:.0f} mL<br>"
            f"Pulsos Ib={self.zona.ib_mm_h:.0f} mm/h: {len(pulsos)} pulso(s) {pulsos}<br>"
            f"{desc_txt}"
        )
        self.lbl_est2_eval.setStyleSheet(f"color: {COLORS['blue']}; font-weight: 700; font-family: {MONO_FONT_FAMILY}; font-size: 11px;")

        hora_ahora = datetime.now().strftime("%H:%M")
        if hum >= hmax:
            cond_est3 = f"[INHIBIDO POR SEGURIDAD] &theta;={hum:.1f}% &ge; Hmax ({hmax:.1f}%)"
            color_est3 = COLORS["yellow"]
        else:
            cond_est3 = f"[VENTANA HORARIA] Hora actual {hora_ahora} | Próxima ventana: 06:00 / 18:00 | Humedad segura (&lt;Hmax)"
            color_est3 = COLORS["subtext"]
        self.lbl_est3_eval.setText(cond_est3)
        self.lbl_est3_eval.setStyleSheet(f"color: {color_est3}; font-weight: 700; font-family: {MONO_FONT_FAMILY}; font-size: 11px;")

        self.txt_calculadora_hidraulica.setHtml(
            generar_calculadora_hidraulica_html(self.zona, hum, pulsos, dr_mm, vol_bruto_ml)
        )
