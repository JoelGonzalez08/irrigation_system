"""Pestaña "Asistente" de la HMI: preguntas al asistente RAG, aprobación HITL y simulación de escenarios.

Diseño: primero la pregunta y la respuesta en lenguaje claro; el detalle técnico
(fórmulas FAO-56, diagnóstico y fuentes) y el simulador de escenarios quedan plegados.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from PySide6 import QtCore, QtWidgets

try:
    from ..components.widgets import StatusBadge
    from ..report_formatter import generar_reporte_interactivo_html, resolver_fragmentos_rag
    from ..theme import COLORS, FONT_FAMILY
except ImportError:
    from presentation.hmi.components.widgets import StatusBadge
    from presentation.hmi.report_formatter import (
        generar_reporte_interactivo_html,
        resolver_fragmentos_rag,
    )
    from presentation.hmi.theme import COLORS, FONT_FAMILY


PREGUNTA_POR_QUE = "¿Por qué no regó el sistema?"
PREGUNTA_CUANDO_CUANTO = (
    "¿Cada cuánto se debe regar y cuánta agua se debe aplicar a este cultivo según FAO-56, "
    "la tasa de secado y las condiciones actuales de telemetría?"
)

# Texto técnico de la insignia de estado -> frase para el operador
_ESTADOS_LEGIBLES = (
    ("ESPERANDO HITL", "Esperando tu aprobación"),
    ("HITL APROBADO", "Riego aprobado"),
    ("HITL RECHAZADO", "Propuesta rechazada"),
    ("AUDITORÍA", "Cálculos mostrados"),
    ("LISTO", "Listo para responder"),
)


class CognitiveAuditTabWidget(QtWidgets.QWidget):
    """Consultas al asistente, evaluación del estado actual, tarjeta HITL y simulador de escenarios."""

    def __init__(
        self,
        zona: Any,
        estado_vivo_fn: Callable[[], Dict[str, Any]],
        obtener_agente_fn: Callable[[], Optional[Any]],
        inyectar_simulacion_fn: Callable[[float, float, float, str], None],
        ejecutar_actuador_hitl_fn: Callable[[int], None],
        cambiar_a_tab_fn: Callable[[], None],
        notificar_fn: Callable[[str, str, int], None],
        log_fn: Callable[[str, str, str], None],
        parent: Optional[QtWidgets.QWidget] = None,
    ):
        super().__init__(parent)
        self.zona = zona
        self._estado_vivo_fn = estado_vivo_fn
        self._obtener_agente_fn = obtener_agente_fn
        self._inyectar_simulacion_fn = inyectar_simulacion_fn
        self._ejecutar_actuador_hitl_fn = ejecutar_actuador_hitl_fn
        self._cambiar_a_tab_fn = cambiar_a_tab_fn
        self._notificar_fn = notificar_fn
        self._log_fn = log_fn
        self._ticket_hitl_activo_id: Optional[str] = None
        self._ultimo_reporte: Optional[Dict[str, Any]] = None
        self._detalle_forzado = False

        self._construir_ui()
        self._conectar_eventos()

    # ------------------------------------------------------------------ UI
    def _construir_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)

        # 1. Pregunta
        barra_consulta = QtWidgets.QHBoxLayout()
        barra_consulta.setSpacing(8)
        self.txt_pregunta_rag = QtWidgets.QLineEdit()
        self.txt_pregunta_rag.setPlaceholderText("Escribe tu pregunta sobre el riego o el cultivo…")
        self.txt_pregunta_rag.setMinimumHeight(36)
        self.txt_pregunta_rag.setStyleSheet(
            f"QLineEdit {{ font-size: 13px; padding: 6px 12px; background-color: {COLORS['mantle']}; "
            f"border: 1px solid {COLORS['surface2']}; border-radius: 6px; }}"
            f"QLineEdit:focus {{ border: 1px solid {COLORS['blue']}; background-color: {COLORS['surface']}; }}"
        )
        barra_consulta.addWidget(self.txt_pregunta_rag, 1)

        self.btn_consultar_rag = QtWidgets.QPushButton("Preguntar")
        self.btn_consultar_rag.setObjectName("btnPrimario")
        self.btn_consultar_rag.setMinimumHeight(36)
        self.btn_consultar_rag.setMinimumWidth(110)
        barra_consulta.addWidget(self.btn_consultar_rag)
        layout.addLayout(barra_consulta)

        # 2. Sugerencias (sustituyen a la antigua barra de botones técnicos)
        fila_chips = QtWidgets.QHBoxLayout()
        fila_chips.setSpacing(6)
        lbl_sug = QtWidgets.QLabel("Prueba:")
        lbl_sug.setObjectName("cardDetalle")
        fila_chips.addWidget(lbl_sug)

        def _chip(texto: str, ayuda: str) -> QtWidgets.QPushButton:
            b = QtWidgets.QPushButton(texto)
            b.setObjectName("chip")
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setToolTip(ayuda)
            fila_chips.addWidget(b)
            return b

        self.btn_evaluar_rag_ahora = _chip("¿Debo regar ahora?", "Evalúa el estado actual con las lecturas del sensor")
        self.btn_prescribir_riego = _chip("¿Cuándo y cuánto regar?", "Frecuencia y cantidad de agua según FAO-56")
        self.btn_por_que = _chip("¿Por qué no regó?", "Explica la última decisión del sistema")
        self.btn_auditar_formulas = _chip("Ver los cálculos", "Muestra las fórmulas FAO-56 con los datos actuales")
        fila_chips.addStretch(1)
        layout.addLayout(fila_chips)

        # 3. Aprobación humana (HITL): solo visible cuando el asistente la pide
        self.card_hitl = QtWidgets.QFrame()
        self.card_hitl.setObjectName("metricCard")
        self.card_hitl.setStyleSheet(
            f"QFrame#metricCard {{ border: 2px solid {COLORS['yellow']}; background-color: {COLORS['mantle']}; border-radius: 6px; }}"
        )
        hitl_layout = QtWidgets.QVBoxLayout(self.card_hitl)
        hitl_layout.setContentsMargins(14, 10, 14, 10)
        hitl_layout.setSpacing(6)
        self.lbl_hitl_titulo = QtWidgets.QLabel("El asistente propone regar y necesita tu aprobación")
        self.lbl_hitl_titulo.setStyleSheet(f"font-weight: 800; font-size: 13px; color: {COLORS['yellow']};")
        self.lbl_hitl_detalle = QtWidgets.QLabel("")
        self.lbl_hitl_detalle.setWordWrap(True)
        hitl_layout.addWidget(self.lbl_hitl_titulo)
        hitl_layout.addWidget(self.lbl_hitl_detalle)
        hitl_btns = QtWidgets.QHBoxLayout()
        hitl_btns.setSpacing(8)
        self.btn_aprobar_hitl = QtWidgets.QPushButton("Aprobar riego")
        self.btn_aprobar_hitl.setObjectName("btnPrimario")
        self.btn_aprobar_hitl.setMinimumHeight(32)
        self.btn_rechazar_hitl = QtWidgets.QPushButton("Rechazar")
        self.btn_rechazar_hitl.setObjectName("btnSecundario")
        self.btn_rechazar_hitl.setMinimumHeight(32)
        hitl_btns.addWidget(self.btn_aprobar_hitl)
        hitl_btns.addWidget(self.btn_rechazar_hitl)
        hitl_btns.addStretch(1)
        hitl_layout.addLayout(hitl_btns)
        self.card_hitl.setVisible(False)
        layout.addWidget(self.card_hitl)

        # 4. Respuesta
        self.txt_respuesta_rag = QtWidgets.QTextEdit()
        self.txt_respuesta_rag.setReadOnly(True)
        self.txt_respuesta_rag.setStyleSheet(
            f"QTextEdit {{ font-family: {FONT_FAMILY}; font-size: 12px; background-color: {COLORS['crust']}; "
            f"border: 1px solid {COLORS['surface1']}; border-radius: 6px; padding: 12px; }}"
        )
        self.txt_respuesta_rag.setHtml(self._html_bienvenida())
        layout.addWidget(self.txt_respuesta_rag, 1)

        # 5. Pie: estado del asistente + opciones plegables
        pie = QtWidgets.QHBoxLayout()
        pie.setSpacing(10)
        self.lbl_estado_agente = QtWidgets.QLabel("")
        self.lbl_estado_agente.setObjectName("cardDetalle")
        pie.addWidget(self.lbl_estado_agente, 1)

        self.chk_detalle_tecnico = QtWidgets.QCheckBox("Mostrar detalle técnico")
        self.chk_detalle_tecnico.setToolTip("Diagnóstico completo, fórmulas FAO-56 y fuentes consultadas")
        pie.addWidget(self.chk_detalle_tecnico)

        self.btn_toggle_simulador = QtWidgets.QPushButton("Probar un escenario")
        self.btn_toggle_simulador.setObjectName("btnGhost")
        self.btn_toggle_simulador.setCheckable(True)
        self.btn_toggle_simulador.setToolTip("Evalúa valores hipotéticos de humedad y clima")
        pie.addWidget(self.btn_toggle_simulador)
        layout.addLayout(pie)

        # 6. Simulador de escenarios (plegado)
        self.marco_sim = QtWidgets.QFrame()
        self.marco_sim.setObjectName("metricCard")
        fila_sim = QtWidgets.QHBoxLayout(self.marco_sim)
        fila_sim.setContentsMargins(10, 6, 10, 6)
        fila_sim.setSpacing(8)

        def _campo(etiqueta: str, widget: QtWidgets.QWidget):
            widget.setMaximumWidth(170 if isinstance(widget, QtWidgets.QComboBox) else 105)
            lbl = QtWidgets.QLabel(etiqueta)
            lbl.setObjectName("cardDetalle")
            fila_sim.addWidget(lbl)
            fila_sim.addWidget(widget)

        self.spin_sim_humedad = QtWidgets.QDoubleSpinBox()
        self.spin_sim_humedad.setRange(5.0, 45.0)
        self.spin_sim_humedad.setSingleStep(0.5)
        self.spin_sim_humedad.setValue(14.6)
        self.spin_sim_humedad.setSuffix(" %")
        _campo("Suelo", self.spin_sim_humedad)

        self.spin_sim_temp = QtWidgets.QDoubleSpinBox()
        self.spin_sim_temp.setRange(15.0, 44.0)
        self.spin_sim_temp.setSingleStep(0.5)
        self.spin_sim_temp.setValue(31.5)
        self.spin_sim_temp.setSuffix(" °C")
        _campo("Temperatura", self.spin_sim_temp)

        self.spin_sim_hr = QtWidgets.QDoubleSpinBox()
        self.spin_sim_hr.setRange(20.0, 95.0)
        self.spin_sim_hr.setSingleStep(2.0)
        self.spin_sim_hr.setValue(56.0)
        self.spin_sim_hr.setSuffix(" %")
        _campo("Aire", self.spin_sim_hr)

        self.combo_sim_sonda = QtWidgets.QComboBox()
        self.combo_sim_sonda.addItem("Normal", "OK")
        self.combo_sim_sonda.addItem("Sospechosa (pide aprobación)", "ADVERTENCIA")
        _campo("Sonda", self.combo_sim_sonda)

        fila_sim.addStretch(1)
        self.btn_simular_escenario = QtWidgets.QPushButton("Evaluar")
        self.btn_simular_escenario.setMinimumHeight(28)
        self.btn_simular_escenario.setToolTip("Evalúa estos valores sin tocar el riego real")
        fila_sim.addWidget(self.btn_simular_escenario)
        self.marco_sim.setVisible(False)
        layout.addWidget(self.marco_sim)

        # Insignias técnicas: se conservan como estado interno (API y pruebas) pero no se muestran;
        # el pie resume su contenido en lenguaje claro.
        self.lbl_agente_estado_badge = StatusBadge("NIVEL 3 · LISTO", "info", self)
        self.lbl_agente_hallazgos_badge = StatusBadge("HALLAZGOS: NINGUNO", "neutral", self)
        self.lbl_agente_citas_badge = StatusBadge("CITAS RAG: 0", "ok", self)
        for badge in (self.lbl_agente_estado_badge, self.lbl_agente_hallazgos_badge, self.lbl_agente_citas_badge):
            badge.setVisible(False)
        self._refrescar_estado_agente()

    def _conectar_eventos(self):
        self.btn_consultar_rag.clicked.connect(self.consultar_rag)
        self.txt_pregunta_rag.returnPressed.connect(self.consultar_rag)
        self.btn_prescribir_riego.clicked.connect(self.prescribir_riego)
        self.btn_auditar_formulas.clicked.connect(self.auditar_formulas)
        self.btn_evaluar_rag_ahora.clicked.connect(lambda: self.ejecutar_flujo_completo(registrar_log=True))
        self.btn_por_que.clicked.connect(self.preguntar_por_que)
        self.btn_simular_escenario.clicked.connect(self.simular_escenario)
        self.btn_aprobar_hitl.clicked.connect(self.aprobar_hitl)
        self.btn_rechazar_hitl.clicked.connect(self.rechazar_hitl)
        self.chk_detalle_tecnico.toggled.connect(lambda _: self._renderizar_reporte())
        self.btn_toggle_simulador.toggled.connect(self.marco_sim.setVisible)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _html_bienvenida() -> str:
        return (
            f"<div style='font-family:{FONT_FAMILY}; color:{COLORS['subtext']}; font-size:13px; line-height:1.6;'>"
            f"<div style='color:{COLORS['text']}; font-size:15px; font-weight:700;'>Hola, ¿en qué te ayudo?</div>"
            f"Escribe una pregunta o elige una sugerencia de arriba. El asistente usa las lecturas actuales "
            f"del sensor y la guía FAO-56 para decirte <b>si hace falta regar, cuándo y cuánta agua</b>."
            f"</div>"
        )

    def _set_badge(self, badge: StatusBadge, texto: str, nivel: str):
        badge.set_nivel(texto, nivel)
        self._refrescar_estado_agente()

    def _refrescar_estado_agente(self):
        """Resume las insignias técnicas en una línea legible."""
        estado_txt = self.lbl_agente_estado_badge.text()
        estado = "Última evaluación lista"
        for clave, legible in _ESTADOS_LEGIBLES:
            if clave in estado_txt:
                estado = legible
                break
        partes = [estado]
        citas = self.lbl_agente_citas_badge.text().replace("CITAS RAG:", "").strip()
        if citas.isdigit() and int(citas) > 0:
            partes.append(f"{citas} fuente{'s' if int(citas) != 1 else ''} consultada{'s' if int(citas) != 1 else ''}")
        hallazgos = self.lbl_agente_hallazgos_badge.text().replace("HALLAZGOS:", "").strip()
        if hallazgos and hallazgos != "NINGUNO":
            partes.append(f"Atención: {hallazgos.replace('_', ' ').lower()}")
        self.lbl_estado_agente.setText("  ·  ".join(partes))

    def _mostrar_reporte(self, forzar_detalle: bool = False, **kwargs):
        """Guarda los parámetros del informe y lo pinta; el detalle técnico depende de la casilla."""
        self._ultimo_reporte = kwargs
        self._detalle_forzado = forzar_detalle
        self._renderizar_reporte()

    def _renderizar_reporte(self):
        if not self._ultimo_reporte:
            return
        detalle = self._detalle_forzado or self.chk_detalle_tecnico.isChecked()
        self.txt_respuesta_rag.setHtml(
            generar_reporte_interactivo_html(incluir_detalle=detalle, **self._ultimo_reporte)
        )

    # ------------------------------------------------------------ acciones
    def ejecutar_flujo_completo(
        self,
        humedad_override: Optional[float] = None,
        temp_override: Optional[float] = None,
        hr_override: Optional[float] = None,
        calidad_sonda: str = "OK",
        registrar_log: bool = True,
        titulo: str = "Evaluación con las lecturas actuales",
    ):
        agente = self._obtener_agente_fn()
        estado = self._estado_vivo_fn()
        hum = humedad_override if humedad_override is not None else estado["humedad"]
        temp = temp_override if temp_override is not None else estado["temperatura"]
        hr = hr_override if hr_override is not None else estado["humedad_ambiente"]

        citas_ids: List[str] = []
        decision = None

        if agente is not None:
            from core.strategies.base import ContextoEvaluacion

            hallazgos_sim = ["SONDA_SOSPECHOSA"] if calidad_sonda == "ADVERTENCIA" else []
            ctx = ContextoEvaluacion(
                humedad_suelo=hum,
                temperatura=temp,
                humedad_ambiente=hr,
                luminosidad=18000.0,
                calidad_lectura=calidad_sonda,
                diagnostico={"invoca_nivel3": True, "hallazgos": hallazgos_sim} if hallazgos_sim else None,
            )
            try:
                decision = agente.predecir_demanda(ctx)
                citas_ids = list(getattr(decision, "fragmentos_citados", ()))
            except Exception:
                decision = None

        frags_detalle = resolver_fragmentos_rag(agente, citas_ids)
        total_citas = max(len(citas_ids), len(frags_detalle))
        self._set_badge(self.lbl_agente_citas_badge, f"CITAS RAG: {total_citas}", "ok" if total_citas else "neutral")

        if decision is not None and getattr(decision, "modo_ejecucion", "AUTONOMO") == "REQUIERE_APROBACION_HUMANA":
            self.mostrar_tarjeta_hitl(
                {
                    "ticket_id": decision.ticket_hitl_id,
                    "motivo": decision.motivo,
                    "duracion_segundos": decision.duracion_segundos,
                    "volumen_ml": decision.volumen_ml,
                }
            )
        elif decision is not None:
            nivel_badge = "ok" if decision.requiere_riego else "info"
            self._set_badge(self.lbl_agente_estado_badge, f"NIVEL 3 · {decision.estrategia}", nivel_badge)

        self._mostrar_reporte(
            zona=self.zona,
            humedad=hum,
            temperatura=temp,
            humedad_ambiente=hr,
            min_desde_riego=estado["min_desde_riego"],
            calidad_sonda=calidad_sonda,
            titulo_operacion=titulo,
            fragmentos_rag=frags_detalle,
            decision_obj=decision,
        )
        if registrar_log:
            self._log_fn(
                f"Asistente: evaluación (θ={hum:.1f}%, T={temp:.1f}°C, HR={hr:.0f}%, sonda={calidad_sonda}).",
                "SISTEMA",
                "info",
            )

    def simular_escenario(self):
        hum_sim = float(self.spin_sim_humedad.value())
        temp_sim = float(self.spin_sim_temp.value())
        hr_sim = float(self.spin_sim_hr.value())
        calidad = str(self.combo_sim_sonda.currentData() or "OK")

        self._inyectar_simulacion_fn(hum_sim, temp_sim, hr_sim, calidad)
        self.ejecutar_flujo_completo(
            humedad_override=hum_sim,
            temp_override=temp_sim,
            hr_override=hr_sim,
            calidad_sonda=calidad,
            registrar_log=True,
            titulo=f"Escenario simulado: suelo {hum_sim:.1f} %, {temp_sim:.1f} °C, aire {hr_sim:.0f} %",
        )
        self._notificar_fn(f"Escenario evaluado: suelo {hum_sim:.1f} %, {temp_sim:.1f} °C", "info", 3200)

    def _contexto_actual(self):
        from core.strategies.base import ContextoEvaluacion

        estado = self._estado_vivo_fn()
        return ContextoEvaluacion(
            humedad_suelo=estado["humedad"],
            temperatura=estado["temperatura"],
            humedad_ambiente=estado["humedad_ambiente"],
            luminosidad=15000.0,
        ), estado

    def consultar_rag(self):
        agente = self._obtener_agente_fn()
        if agente is None:
            return
        pregunta = self.txt_pregunta_rag.text().strip() or "¿Cuál es el diagnóstico operativo actual de la bomba y el suelo?"
        ctx, _ = self._contexto_actual()
        resultado = agente.responder_consulta_operativa(pregunta, contexto=ctx, zona=self.zona)
        self.mostrar_respuesta_rag(resultado)

    def preguntar_por_que(self):
        self.txt_pregunta_rag.setText(PREGUNTA_POR_QUE)
        self.consultar_rag()

    def prescribir_riego(self):
        agente = self._obtener_agente_fn()
        if agente is None:
            return
        ctx, _ = self._contexto_actual()
        self.txt_pregunta_rag.setText("¿Cuándo y cuánta agua debo aplicar?")
        resultado = agente.responder_consulta_operativa(PREGUNTA_CUANDO_CUANTO, contexto=ctx, zona=self.zona)
        if isinstance(resultado, dict):
            resultado = {**resultado, "pregunta": "¿Cuándo y cuánta agua debo aplicar?"}
        self.mostrar_respuesta_rag(resultado)
        self._cambiar_a_tab_fn()

    def auditar_formulas(self):
        agente = self._obtener_agente_fn()
        if agente is None:
            return
        estado = self._estado_vivo_fn()
        hum = estado["humedad"]
        auditoria = agente.auditar_decision_y_formulas(humedad_actual=hum, zona=self.zona)
        citas = auditoria.get("fragmentos_citados", [])
        frags_det = resolver_fragmentos_rag(
            agente,
            citas,
            fragmentos_detalle=auditoria.get("fragmentos_detalle"),
            consulta_fallback="Saxton Rawls 2006 suelo franco arenoso TAW RAW FAO-56 ecuaciones F03 F04 F28",
        )
        self._set_badge(self.lbl_agente_citas_badge, f"CITAS RAG: {len(citas)}", "ok" if citas else "neutral")
        self._set_badge(self.lbl_agente_estado_badge, "NIVEL 3 · AUDITORÍA", "info")
        self._mostrar_reporte(
            forzar_detalle=True,
            zona=self.zona,
            humedad=hum,
            temperatura=estado["temperatura"],
            humedad_ambiente=estado["humedad_ambiente"],
            min_desde_riego=estado["min_desde_riego"],
            calidad_sonda="OK",
            titulo_operacion="Auditoría Matemática de las fórmulas FAO-56 y Saxton-Rawls",
            resumen_formulas_extra=auditoria.get("resumen_markdown", ""),
            fragmentos_rag=frags_det,
        )
        self._log_fn("Asistente: cálculos FAO-56 mostrados.", "SISTEMA", "info")

    def mostrar_respuesta_rag(self, resultado: dict):
        if not isinstance(resultado, dict):
            return
        hallazgos = resultado.get("hallazgos", [])
        citas = resultado.get("fragmentos_citados", [])
        self._set_badge(self.lbl_agente_citas_badge, f"CITAS RAG: {len(citas)}", "ok" if citas else "neutral")
        if hallazgos:
            self._set_badge(self.lbl_agente_hallazgos_badge, f"HALLAZGOS: {', '.join(hallazgos[:2])}", "warn")
        else:
            self._set_badge(self.lbl_agente_hallazgos_badge, "HALLAZGOS: NINGUNO", "neutral")

        estado = self._estado_vivo_fn()
        frags_det = resolver_fragmentos_rag(
            self._obtener_agente_fn(),
            citas,
            fragmentos_detalle=resultado.get("fragmentos_detalle"),
            consulta_fallback=str(resultado.get("pregunta", "")),
        )
        self._mostrar_reporte(
            zona=self.zona,
            humedad=estado["humedad"],
            temperatura=estado["temperatura"],
            humedad_ambiente=estado["humedad_ambiente"],
            min_desde_riego=estado["min_desde_riego"],
            calidad_sonda="OK",
            titulo_operacion="Respuesta del asistente",
            pregunta_usuario=str(resultado.get("pregunta", "")),
            explicacion_extra=str(resultado.get("explicacion", "")),
            fragmentos_rag=frags_det,
        )

    def mostrar_tarjeta_hitl(self, payload: dict):
        self._ticket_hitl_activo_id = payload.get("ticket_id")
        self._set_badge(self.lbl_agente_estado_badge, "NIVEL 3 · ESPERANDO HITL", "warn")
        self.lbl_hitl_detalle.setText(
            f"Propuesta: regar {payload.get('duracion_segundos', 0)} s "
            f"(≈ {payload.get('volumen_ml', 0.0):.0f} mL).\n"
            f"Motivo: {payload.get('motivo', '')}\n"
            f"Ticket {self._ticket_hitl_activo_id}"
        )
        self.card_hitl.setVisible(True)
        self._cambiar_a_tab_fn()
        self._notificar_fn("El asistente necesita tu aprobación para regar", "warn", 4500)

    def aprobar_hitl(self):
        agente = self._obtener_agente_fn()
        if agente is not None and self._ticket_hitl_activo_id:
            decision = agente.resolver_ticket_hitl(
                self._ticket_hitl_activo_id,
                aprobado=True,
                comentario_operador="Aprobado desde panel HMI",
            )
            if decision and decision.requiere_riego:
                self._log_fn(
                    f"Ticket HITL aprobado por operador ({decision.duracion_segundos} s).",
                    "RIEGO",
                    "ok",
                )
                self._ejecutar_actuador_hitl_fn(decision.duracion_segundos)
        self.card_hitl.setVisible(False)
        self._ticket_hitl_activo_id = None
        self._set_badge(self.lbl_agente_estado_badge, "NIVEL 3 · HITL APROBADO", "ok")
        self._notificar_fn("Riego aprobado y ejecutado", "ok", 3200)

    def rechazar_hitl(self):
        agente = self._obtener_agente_fn()
        if agente is not None and self._ticket_hitl_activo_id:
            agente.resolver_ticket_hitl(
                self._ticket_hitl_activo_id,
                aprobado=False,
                comentario_operador="Rechazado desde panel HMI",
            )
        self.card_hitl.setVisible(False)
        self._ticket_hitl_activo_id = None
        self._set_badge(self.lbl_agente_estado_badge, "NIVEL 3 · HITL RECHAZADO", "neutral")
        self._log_fn("Ticket HITL rechazado por el operador.", "SISTEMA", "warn")
        self._notificar_fn("Propuesta rechazada", "info", 3200)
