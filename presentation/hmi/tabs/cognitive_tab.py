"""Pestaña 2 de la HMI: Auditoría Cognitiva RAG, Simulación de Flujo y Gobernanza HITL."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from PySide6 import QtWidgets

try:
    from ..components.widgets import StatusBadge
    from ..report_formatter import generar_reporte_interactivo_html, resolver_fragmentos_rag
    from ..theme import COLORS, FONT_FAMILY, MONO_FONT_FAMILY
except ImportError:
    from presentation.hmi.components.widgets import StatusBadge
    from presentation.hmi.report_formatter import (
        generar_reporte_interactivo_html,
        resolver_fragmentos_rag,
    )
    from presentation.hmi.theme import COLORS, FONT_FAMILY, MONO_FONT_FAMILY


class CognitiveAuditTabWidget(QtWidgets.QWidget):
    """Encapsula consultas RAG, simulador de 4 etapas, auditoría FAO-56 y tarjetas HITL."""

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

        self._construir_ui()
        self._conectar_eventos()

    def _construir_ui(self):
        estado_inicial = self._estado_vivo_fn()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # 1. Buscador / Consultor en Lenguaje Natural
        barra_consulta = QtWidgets.QHBoxLayout()
        barra_consulta.setSpacing(8)
        self.txt_pregunta_rag = QtWidgets.QLineEdit()
        self.txt_pregunta_rag.setPlaceholderText(
            "Escriba una consulta agronómica u operativa (ej. ¿Cada cuánto regar y cuánta agua aplicar? ¿Por qué no regó?)..."
        )
        self.txt_pregunta_rag.setMinimumHeight(34)
        self.txt_pregunta_rag.setStyleSheet(
            f"QLineEdit {{ font-size: 12px; padding: 6px 12px; background-color: {COLORS['mantle']}; border: 1px solid {COLORS['surface2']}; border-radius: 5px; }}"
            f"QLineEdit:focus {{ border: 1px solid {COLORS['blue']}; background-color: {COLORS['surface']}; }}"
        )
        barra_consulta.addWidget(self.txt_pregunta_rag, 1)

        self.btn_consultar_rag = QtWidgets.QPushButton("Consultar RAG")
        self.btn_consultar_rag.setObjectName("btnPrimario")
        self.btn_consultar_rag.setMinimumHeight(34)
        self.btn_consultar_rag.setMinimumWidth(135)
        barra_consulta.addWidget(self.btn_consultar_rag)
        layout.addLayout(barra_consulta)

        # 2. Barra Interactiva de Simulación y Acciones Rápidas
        marco_sim = QtWidgets.QFrame()
        marco_sim.setObjectName("metricCard")
        marco_sim.setStyleSheet(
            f"QFrame#metricCard {{ background-color: {COLORS['mantle']}; border: 1px solid {COLORS['surface1']}; border-radius: 6px; }}"
        )
        fila_sim = QtWidgets.QHBoxLayout(marco_sim)
        fila_sim.setContentsMargins(10, 6, 10, 6)
        fila_sim.setSpacing(6)

        lbl_sim = QtWidgets.QLabel("ESCENARIO:")
        lbl_sim.setStyleSheet(f"color: {COLORS['subtext']}; font-weight: 700; font-size: 10px; letter-spacing: 0.5px;")
        fila_sim.addWidget(lbl_sim)

        self.spin_sim_humedad = QtWidgets.QDoubleSpinBox()
        self.spin_sim_humedad.setRange(5.0, 45.0)
        self.spin_sim_humedad.setSingleStep(0.5)
        self.spin_sim_humedad.setValue(14.6)
        self.spin_sim_humedad.setPrefix("θ ")
        self.spin_sim_humedad.setSuffix(" %")
        self.spin_sim_humedad.setToolTip("Humedad volumétrica del suelo a evaluar en el motor determinista")
        fila_sim.addWidget(self.spin_sim_humedad)

        self.spin_sim_temp = QtWidgets.QDoubleSpinBox()
        self.spin_sim_temp.setRange(15.0, 44.0)
        self.spin_sim_temp.setSingleStep(0.5)
        self.spin_sim_temp.setValue(31.5)
        self.spin_sim_temp.setPrefix("T ")
        self.spin_sim_temp.setSuffix(" °C")
        self.spin_sim_temp.setToolTip("Temperatura ambiente de invernadero")
        fila_sim.addWidget(self.spin_sim_temp)

        self.spin_sim_hr = QtWidgets.QDoubleSpinBox()
        self.spin_sim_hr.setRange(20.0, 95.0)
        self.spin_sim_hr.setSingleStep(2.0)
        self.spin_sim_hr.setValue(56.0)
        self.spin_sim_hr.setPrefix("HR ")
        self.spin_sim_hr.setSuffix(" %")
        self.spin_sim_hr.setToolTip("Humedad relativa del aire")
        fila_sim.addWidget(self.spin_sim_hr)

        self.combo_sim_sonda = QtWidgets.QComboBox()
        self.combo_sim_sonda.addItems(["Sonda OK", "SONDA_SOSPECHOSA (HITL)"])
        self.combo_sim_sonda.setToolTip("Simular estado instrumental de la sonda capacitiva")
        fila_sim.addWidget(self.combo_sim_sonda)

        self.btn_simular_escenario = QtWidgets.QPushButton("Simular Flujo")
        self.btn_simular_escenario.setMinimumHeight(28)
        self.btn_simular_escenario.setToolTip("Inyecta estos parámetros al motor determinista, valida fórmulas y consulta el RAG")
        fila_sim.addWidget(self.btn_simular_escenario)

        fila_sim.addStretch(1)

        self.btn_evaluar_rag_ahora = QtWidgets.QPushButton("Flujo en Vivo")
        self.btn_evaluar_rag_ahora.setMinimumHeight(28)
        self.btn_evaluar_rag_ahora.setToolTip("Ejecuta el flujo completo con la telemetría actual de campo")
        fila_sim.addWidget(self.btn_evaluar_rag_ahora)

        self.btn_prescribir_riego = QtWidgets.QPushButton("¿Cuándo y Cuánto?")
        self.btn_prescribir_riego.setObjectName("btnSecundario")
        self.btn_prescribir_riego.setMinimumHeight(28)
        self.btn_prescribir_riego.setToolTip("Prescripción agronómica de frecuencia y lámina de reposición")
        fila_sim.addWidget(self.btn_prescribir_riego)

        self.btn_auditar_formulas = QtWidgets.QPushButton("Fórmulas FAO-56")
        self.btn_auditar_formulas.setObjectName("btnSecundario")
        self.btn_auditar_formulas.setMinimumHeight(28)
        self.btn_auditar_formulas.setToolTip("Desglose matemático certificado F01-F34")
        fila_sim.addWidget(self.btn_auditar_formulas)

        layout.addWidget(marco_sim)

        # 3. Franja Compacta de Trazabilidad
        cabecera = QtWidgets.QHBoxLayout()
        cabecera.setSpacing(8)
        self.lbl_agente_estado_badge = StatusBadge("NIVEL 3 · LISTO", "info")
        self.lbl_agente_hallazgos_badge = StatusBadge("HALLAZGOS: NINGUNO", "neutral")
        self.lbl_agente_citas_badge = StatusBadge("CITAS RAG: 0", "ok")
        cabecera.addWidget(self.lbl_agente_estado_badge)
        cabecera.addWidget(self.lbl_agente_hallazgos_badge)
        cabecera.addWidget(self.lbl_agente_citas_badge)
        cabecera.addStretch(1)
        layout.addLayout(cabecera)

        # 4. Tarjeta de Gobernanza Human-In-The-Loop (HITL)
        self.card_hitl = QtWidgets.QFrame()
        self.card_hitl.setObjectName("metricCard")
        self.card_hitl.setStyleSheet(
            f"QFrame#metricCard {{ border: 2px solid {COLORS['yellow']}; background-color: {COLORS['mantle']}; border-radius: 6px; }}"
        )
        hitl_layout = QtWidgets.QVBoxLayout(self.card_hitl)
        hitl_layout.setContentsMargins(12, 8, 12, 8)
        hitl_layout.setSpacing(6)

        self.lbl_hitl_titulo = QtWidgets.QLabel("[HITL] AUTORIZACIÓN OPERATIVA REQUERIDA")
        self.lbl_hitl_titulo.setStyleSheet(f"font-weight: 800; font-size: 12px; color: {COLORS['yellow']}; font-family: {MONO_FONT_FAMILY};")
        self.lbl_hitl_detalle = QtWidgets.QLabel(
            "Sin propuestas retenidas. El sistema opera en régimen autónomo supervisado."
        )
        self.lbl_hitl_detalle.setWordWrap(True)
        hitl_layout.addWidget(self.lbl_hitl_titulo)
        hitl_layout.addWidget(self.lbl_hitl_detalle)

        hitl_btns = QtWidgets.QHBoxLayout()
        hitl_btns.setSpacing(8)
        self.btn_aprobar_hitl = QtWidgets.QPushButton("Aprobar Orden de Riego")
        self.btn_aprobar_hitl.setObjectName("btnPrimario")
        self.btn_aprobar_hitl.setMinimumHeight(30)
        self.btn_rechazar_hitl = QtWidgets.QPushButton("Rechazar Propuesta")
        self.btn_rechazar_hitl.setObjectName("btnSecundario")
        self.btn_rechazar_hitl.setMinimumHeight(30)
        hitl_btns.addWidget(self.btn_aprobar_hitl)
        hitl_btns.addWidget(self.btn_rechazar_hitl)
        hitl_btns.addStretch(1)
        hitl_layout.addLayout(hitl_btns)
        self.card_hitl.setVisible(False)
        layout.addWidget(self.card_hitl)

        # 5. Visor Interactivo de Flujo Completo
        self.txt_respuesta_rag = QtWidgets.QTextEdit()
        self.txt_respuesta_rag.setReadOnly(True)
        self.txt_respuesta_rag.setStyleSheet(
            f"QTextEdit {{ font-family: {FONT_FAMILY}; font-size: 12px; background-color: {COLORS['crust']}; "
            f"border: 1px solid {COLORS['surface1']}; border-radius: 6px; padding: 10px; }}"
        )
        self.txt_respuesta_rag.setHtml(
            generar_reporte_interactivo_html(
                zona=self.zona,
                humedad=self.zona.theta_umbral_pct,
                temperatura=estado_inicial["temperatura"],
                humedad_ambiente=estado_inicial["humedad_ambiente"],
                min_desde_riego=estado_inicial["min_desde_riego"],
                calidad_sonda="OK",
                titulo_operacion="FLUJO CIBERFÍSICO INTEGRADO · MOTOR DETERMINISTA + FÓRMULAS + RAG",
                fragmentos_rag=[],
                decision_obj=None,
            )
        )
        layout.addWidget(self.txt_respuesta_rag, 1)

    def _conectar_eventos(self):
        self.btn_consultar_rag.clicked.connect(self.consultar_rag)
        self.txt_pregunta_rag.returnPressed.connect(self.consultar_rag)
        self.btn_prescribir_riego.clicked.connect(self.prescribir_riego)
        self.btn_auditar_formulas.clicked.connect(self.auditar_formulas)
        self.btn_evaluar_rag_ahora.clicked.connect(lambda: self.ejecutar_flujo_completo(registrar_log=True))
        self.btn_simular_escenario.clicked.connect(self.simular_escenario)
        self.btn_aprobar_hitl.clicked.connect(self.aprobar_hitl)
        self.btn_rechazar_hitl.clicked.connect(self.rechazar_hitl)

    def ejecutar_flujo_completo(
        self,
        humedad_override: Optional[float] = None,
        temp_override: Optional[float] = None,
        hr_override: Optional[float] = None,
        calidad_sonda: str = "OK",
        registrar_log: bool = True,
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
        self.lbl_agente_citas_badge.set_nivel(f"CITAS RAG: {total_citas}", "ok" if total_citas else "neutral")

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
            self.lbl_agente_estado_badge.set_nivel(f"NIVEL 3 · {decision.estrategia}", nivel_badge)

        html_reporte = generar_reporte_interactivo_html(
            zona=self.zona,
            humedad=hum,
            temperatura=temp,
            humedad_ambiente=hr,
            min_desde_riego=estado["min_desde_riego"],
            calidad_sonda=calidad_sonda,
            titulo_operacion="FLUJO COMPLETO DE ANÁLISIS CIBERFÍSICO",
            fragmentos_rag=frags_detalle,
            decision_obj=decision,
        )
        self.txt_respuesta_rag.setHtml(html_reporte)
        if registrar_log:
            self._log_fn(
                f"Flujo ciberfísico evaluado (θ={hum:.1f}%, T={temp:.1f}°C, HR={hr:.0f}%, Sonda={calidad_sonda}).",
                "SISTEMA",
                "info",
            )

    def simular_escenario(self):
        hum_sim = float(self.spin_sim_humedad.value())
        temp_sim = float(self.spin_sim_temp.value())
        hr_sim = float(self.spin_sim_hr.value())
        sonda_txt = self.combo_sim_sonda.currentText()
        calidad = "ADVERTENCIA" if "SOSPECHOSA" in sonda_txt else "OK"

        self._inyectar_simulacion_fn(hum_sim, temp_sim, hr_sim, calidad)
        self.ejecutar_flujo_completo(
            humedad_override=hum_sim,
            temp_override=temp_sim,
            hr_override=hr_sim,
            calidad_sonda=calidad,
            registrar_log=True,
        )
        self._notificar_fn(f"Escenario simulado: θ={hum_sim:.1f}%, T={temp_sim:.1f}°C", "info", 3200)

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

    def prescribir_riego(self):
        agente = self._obtener_agente_fn()
        if agente is None:
            return
        ctx, _ = self._contexto_actual()
        pregunta = (
            "¿Cada cuánto se debe regar y cuánta agua se debe aplicar a este cultivo según FAO-56, "
            "la tasa de secado y las condiciones actuales de telemetría?"
        )
        self.txt_pregunta_rag.setText(pregunta)
        resultado = agente.responder_consulta_operativa(pregunta, contexto=ctx, zona=self.zona)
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
        self.lbl_agente_citas_badge.set_nivel(f"CITAS RAG: {len(citas)}", "ok" if citas else "neutral")
        self.lbl_agente_estado_badge.set_nivel("NIVEL 3 · AUDITORÍA", "info")
        html_reporte = generar_reporte_interactivo_html(
            zona=self.zona,
            humedad=hum,
            temperatura=estado["temperatura"],
            humedad_ambiente=estado["humedad_ambiente"],
            min_desde_riego=estado["min_desde_riego"],
            calidad_sonda="OK",
            titulo_operacion="Auditoría Matemática Certificada · FAO-56 & Saxton-Rawls 2006",
            resumen_formulas_extra=auditoria.get("resumen_markdown", ""),
            fragmentos_rag=frags_det,
        )
        self.txt_respuesta_rag.setHtml(html_reporte)
        self._log_fn("Auditoría matemática de fórmulas ejecutada en el panel cognitivo.", "SISTEMA", "info")

    def mostrar_respuesta_rag(self, resultado: dict):
        if not isinstance(resultado, dict):
            return
        hallazgos = resultado.get("hallazgos", [])
        citas = resultado.get("fragmentos_citados", [])
        self.lbl_agente_citas_badge.set_nivel(f"CITAS RAG: {len(citas)}", "ok" if citas else "neutral")
        if hallazgos:
            self.lbl_agente_hallazgos_badge.set_nivel(f"HALLAZGOS: {', '.join(hallazgos[:2])}", "warn")
        else:
            self.lbl_agente_hallazgos_badge.set_nivel("HALLAZGOS: NINGUNO", "neutral")

        estado = self._estado_vivo_fn()
        frags_det = resolver_fragmentos_rag(
            self._obtener_agente_fn(),
            citas,
            fragmentos_detalle=resultado.get("fragmentos_detalle"),
            consulta_fallback=str(resultado.get("pregunta", "")),
        )
        html_final = generar_reporte_interactivo_html(
            zona=self.zona,
            humedad=estado["humedad"],
            temperatura=estado["temperatura"],
            humedad_ambiente=estado["humedad_ambiente"],
            min_desde_riego=estado["min_desde_riego"],
            calidad_sonda="OK",
            titulo_operacion="DIAGNÓSTICO Y PRESCRIPCIÓN DEL CONSULTOR RAG",
            pregunta_usuario=str(resultado.get("pregunta", "")),
            explicacion_extra=str(resultado.get("explicacion", "")),
            fragmentos_rag=frags_det,
        )
        self.txt_respuesta_rag.setHtml(html_final)

    def mostrar_tarjeta_hitl(self, payload: dict):
        self._ticket_hitl_activo_id = payload.get("ticket_id")
        self.lbl_agente_estado_badge.set_nivel("NIVEL 3 · ESPERANDO HITL", "warn")
        self.lbl_hitl_detalle.setText(
            f"Ticket {self._ticket_hitl_activo_id}: {payload.get('motivo', '')} · "
            f"Propuesta: {payload.get('duracion_segundos', 0)} s ({payload.get('volumen_ml', 0.0):.1f} ml)."
        )
        self.card_hitl.setVisible(True)
        self._cambiar_a_tab_fn()
        self._notificar_fn("Se requiere aprobación humana (HITL) en Auditoría Cognitiva", "warn", 4500)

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
        self.lbl_agente_estado_badge.set_nivel("NIVEL 3 · HITL APROBADO", "ok")
        self._notificar_fn("Propuesta HITL aprobada y pulso ejecutado", "ok", 3200)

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
        self.lbl_agente_estado_badge.set_nivel("NIVEL 3 · HITL RECHAZADO", "neutral")
        self._log_fn("Ticket HITL rechazado por el operador.", "SISTEMA", "warn")
        self._notificar_fn("Propuesta HITL rechazada", "info", 3200)
