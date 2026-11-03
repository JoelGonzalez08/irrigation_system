"""Panel HMI en PySide6 y PyQtGraph para supervisión y control del cultivo en tiempo real.
Licenciamiento comercialmente compatible LGPLv3 (The Qt Company).
"""
import os
import sys

# Garantizar que el directorio raíz del proyecto esté en el PYTHONPATH
_raiz_proyecto = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if _raiz_proyecto not in sys.path:
    sys.path.insert(0, _raiz_proyecto)

from collections import deque
from datetime import datetime
from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from config import settings
from core.models import ZonaCultivo
from core.services import AnalisisHistorico
from core.state_machine import ControladorRiego, EstadoSistema
from core.strategies import (
    EstrategiaPredictiva,
    EstrategiaProgramadaHorario,
    EstrategiaUmbralFija,
)
from infrastructure.persistence import RepositorioConocimiento, RepositorioOperativo
from intelligence import (
    AgentePredictivoRAG,
    ArnesHerramientasAgente,
    ModeloTasaSecado,
    OpenMeteoClient,
    RAGEngine,
)

try:
    from .workers import TelemetriaSignalBridge
except ImportError:
    from presentation.hmi.workers import TelemetriaSignalBridge

# Configuración visual de PyQtGraph (Dark Mode)
pg.setConfigOption("background", "#1e1e2e")
pg.setConfigOption("foreground", "#cdd6f4")
pg.setConfigOption("antialias", True)


def construir_estrategia_predictiva_integrada(
    repositorio: Optional[RepositorioOperativo] = None
) -> EstrategiaPredictiva:
    """Construye una EstrategiaPredictiva conectada al AgentePredictivoRAG si existe repositorio."""
    if repositorio is None:
        return EstrategiaPredictiva()

    try:
        repo_con = RepositorioConocimiento(
            db_path=settings.DB_CONOCIMIENTO_PATH,
            enable_wal=settings.SQLITE_ENABLE_WAL
        )
        rag = RAGEngine(repo_con)
        rag.cargar_corpus_predeterminado()

        analisis = AnalisisHistorico(repositorio)
        modelo_secado = ModeloTasaSecado()
        weather = OpenMeteoClient()

        arnes = ArnesHerramientasAgente(
            rag_engine=rag,
            analisis_historico=analisis,
            modelo_tasa_secado=modelo_secado,
            weather_client=weather
        )
        agente = AgentePredictivoRAG(
            arnes_herramientas=arnes,
            repositorio_operativo=repositorio
        )
        return EstrategiaPredictiva(agente_predictivo=agente)
    except Exception:
        return EstrategiaPredictiva()


class IrrigationHMIMainWindow(QtWidgets.QMainWindow):
    """Ventana principal del Dashboard de Monitoreo y Control Ciberfísico."""

    def __init__(
        self,
        controlador: ControladorRiego,
        bridge_senales: Optional[TelemetriaSignalBridge] = None,
        repositorio: Optional[RepositorioOperativo] = None
    ):
        super().__init__()
        self.controlador = controlador
        self.bridge = bridge_senales or TelemetriaSignalBridge(controlador)
        self.repositorio = repositorio
        self.zona = controlador.zona

        # Buffers de series temporales para graficar en tiempo real (máximo 60 puntos)
        self.max_puntos_grafica = 60
        self.puntos_x = deque(maxlen=self.max_puntos_grafica)
        self.puntos_humedad = deque(maxlen=self.max_puntos_grafica)
        self._contador_tiempo = 0

        self.setWindowTitle(f"Sistema IoT de Riego Predictivo - {self.zona.nombre_zona}")
        self.resize(1100, 700)
        self.setMinimumSize(900, 600)

        self._configurar_estilos_css()
        self._construir_interfaz()
        self._conectar_senales()

    def _configurar_estilos_css(self):
        """Aplica estilos modernos en QSS (CSS de Qt)."""
        self.setStyleSheet("""
            QMainWindow { background-color: #181825; }
            QLabel { color: #cdd6f4; font-family: 'Segoe UI', Arial; }
            QGroupBox { 
                color: #89b4fa; 
                font-weight: bold; 
                border: 1px solid #313244; 
                border-radius: 8px; 
                margin-top: 12px; 
                padding-top: 14px;
                background-color: #1e1e2e;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
            QPushButton {
                background-color: #89b4fa;
                color: #11111b;
                font-weight: bold;
                border-radius: 6px;
                padding: 8px 16px;
            }
            QPushButton:hover { background-color: #b4befe; }
            QPushButton:pressed { background-color: #74c7ec; }
            QPushButton#btnEmergencia {
                background-color: #f38ba8;
                color: #11111b;
                font-size: 13px;
                font-weight: 900;
            }
            QPushButton#btnEmergencia:hover { background-color: #eba0ac; }
            QComboBox, QSpinBox {
                background-color: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 4px;
                padding: 5px;
            }
            QTextEdit {
                background-color: #11111b;
                color: #a6adc8;
                border: 1px solid #313244;
                border-radius: 6px;
                font-family: 'Consolas', monospace;
            }
        """)

    def _construir_interfaz(self):
        """Estructura los paneles y componentes de la ventana."""
        widget_central = QtWidgets.QWidget()
        self.setCentralWidget(widget_central)
        layout_principal = QtWidgets.QVBoxLayout(widget_central)
        layout_principal.setSpacing(10)

        # 1. Barra Superior de Estado y Modo
        layout_top = QtWidgets.QHBoxLayout()
        self.lbl_titulo = QtWidgets.QLabel(f"🌱 Cultivo: {self.zona.especie} ({self.zona.etapa_fenologica})")
        self.lbl_titulo.setStyleSheet("font-size: 18px; font-weight: bold; color: #a6e3a1;")

        self.lbl_modo_badge = QtWidgets.QLabel("MODO AUTOMÁTICO")
        self.lbl_modo_badge.setStyleSheet("background-color: #a6e3a1; color: #11111b; font-weight: bold; padding: 4px 10px; border-radius: 4px;")

        self.lbl_estado_fsm = QtWidgets.QLabel("ESTADO: MONITOREANDO")
        self.lbl_estado_fsm.setStyleSheet("background-color: #313244; color: #89b4fa; padding: 4px 10px; border-radius: 4px;")

        layout_top.addWidget(self.lbl_titulo)
        layout_top.addStretch()
        layout_top.addWidget(self.lbl_modo_badge)
        layout_top.addWidget(self.lbl_estado_fsm)
        layout_principal.addLayout(layout_top)

        # 2. Panel Central: Tarjetas de Métricas + Gráfica en Tiempo Real + Controles
        layout_cuerpo = QtWidgets.QHBoxLayout()

        # Columna Izquierda: Tarjetas de Telemetría
        col_metricas = QtWidgets.QVBoxLayout()

        # Tarjeta Humedad
        self.card_humedad = self._crear_tarjeta_metrica("HUMEDAD DEL SUELO", "-- %", "#89b4fa")
        col_metricas.addWidget(self.card_humedad)

        # Tarjeta Temperatura
        self.card_temperatura = self._crear_tarjeta_metrica("TEMPERATURA", "-- °C", "#fab387")
        col_metricas.addWidget(self.card_temperatura)

        # Tarjeta Humedad Ambiental
        self.card_hum_amb = self._crear_tarjeta_metrica("HUMEDAD AMBIENTE", "-- %", "#94e2d5")
        col_metricas.addWidget(self.card_hum_amb)

        # Tarjeta Estado Bomba
        self.card_bomba = self._crear_tarjeta_metrica("ESTADO DE BOMBA", "APAGADA", "#f38ba8")
        col_metricas.addWidget(self.card_bomba)

        layout_cuerpo.addLayout(col_metricas, stretch=1)

        # Columna Central: Gráfico PyQtGraph en tiempo real
        grp_grafico = QtWidgets.QGroupBox("Dinámica de Humedad del Suelo (%) vs. Umbrales Agronómicos")
        layout_grafico = QtWidgets.QVBoxLayout(grp_grafico)

        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setYRange(0, 100)
        self.plot_widget.setLabel("left", "Humedad (%)")
        self.plot_widget.setLabel("bottom", "Tiempo (Muestras)")
        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)

        # Curva de humedad
        self.curva_humedad = self.plot_widget.plot(pen=pg.mkPen(color="#89b4fa", width=2.5))

        # Líneas de referencia agronómica (Tabla 6)
        # Línea Hc (Umbral crítico en rojo)
        linea_hc = pg.InfiniteLine(pos=self.zona.hc, angle=0, pen=pg.mkPen(color="#f38ba8", width=1.5, style=QtCore.Qt.DashLine))
        self.plot_widget.addItem(linea_hc)

        # Líneas banda óptima [Hmin, Hmax] (verde)
        linea_hmin = pg.InfiniteLine(pos=self.zona.h_min, angle=0, pen=pg.mkPen(color="#a6e3a1", width=1.2, style=QtCore.Qt.DotLine))
        linea_hmax = pg.InfiniteLine(pos=self.zona.h_max, angle=0, pen=pg.mkPen(color="#a6e3a1", width=1.2, style=QtCore.Qt.DotLine))
        self.plot_widget.addItem(linea_hmin)
        self.plot_widget.addItem(linea_hmax)

        layout_grafico.addWidget(self.plot_widget)
        layout_cuerpo.addWidget(grp_grafico, stretch=3)

        # Columna Derecha: Panel de Control de Estrategias y Mando Manual
        grp_control = QtWidgets.QGroupBox("Operación y Mando")
        layout_control = QtWidgets.QVBoxLayout(grp_control)
        layout_control.setSpacing(12)

        # Selector de Modo
        self.btn_toggle_modo = QtWidgets.QPushButton("Cambiar a Modo Manual")
        layout_control.addWidget(self.btn_toggle_modo)

        # Selector de Estrategia (Strategy Pattern)
        layout_control.addWidget(QtWidgets.QLabel("Estrategia Activa:"))
        self.combo_estrategia = QtWidgets.QComboBox()
        self.combo_estrategia.addItems(["UMBRAL_FIJO", "PROGRAMADA_HORARIO", "PREDICTIVA_RAG"])
        layout_control.addWidget(self.combo_estrategia)

        # Controles Manuales
        layout_control.addWidget(QtWidgets.QLabel(f"Duración Manual ({self.zona.t_min}s - {self.zona.t_max}s):"))
        self.spin_duracion_manual = QtWidgets.QSpinBox()
        self.spin_duracion_manual.setRange(self.zona.t_min, self.zona.t_max)
        self.spin_duracion_manual.setValue(10)
        layout_control.addWidget(self.spin_duracion_manual)

        self.btn_regar_manual = QtWidgets.QPushButton("💧 Activar Riego Manual")
        self.btn_regar_manual.setEnabled(False)  # Deshabilitado en modo auto
        layout_control.addWidget(self.btn_regar_manual)

        self.btn_detener_riego = QtWidgets.QPushButton("⏹️ Detener Riego")
        self.btn_detener_riego.setEnabled(False)
        layout_control.addWidget(self.btn_detener_riego)

        layout_control.addStretch()

        # Parada de Emergencia
        self.btn_emergencia = QtWidgets.QPushButton("🚨 PARADA DE EMERGENCIA")
        self.btn_emergencia.setObjectName("btnEmergencia")
        layout_control.addWidget(self.btn_emergencia)

        self.btn_reset_emergencia = QtWidgets.QPushButton("🔄 Restablecer Parada")
        layout_control.addWidget(self.btn_reset_emergencia)

        layout_cuerpo.addWidget(grp_control, stretch=1)
        layout_principal.addLayout(layout_cuerpo, stretch=3)

        # 3. Panel Inferior: Consola de Auditoría y Eventos
        grp_log = QtWidgets.QGroupBox("Bitácora de Eventos y Auditoría del Agente RAG")
        layout_log = QtWidgets.QVBoxLayout(grp_log)
        self.txt_log = QtWidgets.QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumHeight(130)
        layout_log.addWidget(self.txt_log)
        layout_principal.addWidget(grp_log, stretch=1)

    def _crear_tarjeta_metrica(self, titulo: str, valor_inicial: str, color_hex: str) -> QtWidgets.QFrame:
        """Genera una tarjeta visual para mostrar una variable física."""
        frame = QtWidgets.QFrame()
        frame.setStyleSheet(f"background-color: #1e1e2e; border: 1px solid #313244; border-radius: 8px; padding: 6px;")
        layout = QtWidgets.QVBoxLayout(frame)
        layout.setContentsMargins(8, 8, 8, 8)

        lbl_t = QtWidgets.QLabel(titulo)
        lbl_t.setStyleSheet("font-size: 11px; font-weight: bold; color: #a6adc8;")

        lbl_v = QtWidgets.QLabel(valor_inicial)
        lbl_v.setStyleSheet(f"font-size: 20px; font-weight: 900; color: {color_hex};")
        lbl_v.setObjectName("lblValor")

        layout.addWidget(lbl_t)
        layout.addWidget(lbl_v)
        return frame

    def _conectar_senales(self):
        """Conecta eventos de widgets y señales Qt del backend."""
        # Botones de control
        self.btn_toggle_modo.clicked.connect(self._on_toggle_modo_clicked)
        self.combo_estrategia.currentIndexChanged.connect(self._on_estrategia_changed)
        self.btn_regar_manual.clicked.connect(self._on_regar_manual_clicked)
        self.btn_detener_riego.clicked.connect(self._on_detener_riego_clicked)
        self.btn_emergencia.clicked.connect(self._on_emergencia_clicked)
        self.btn_reset_emergencia.clicked.connect(self._on_reset_emergencia_clicked)

        # Señales del Worker / Puente
        self.bridge.telemetria_recibida.connect(self.actualizar_telemetria)
        self.bridge.estado_cambiado.connect(self.actualizar_estado_fsm)
        self.bridge.evento_riego_registrado.connect(self.registrar_evento_riego_gui)
        self.bridge.alerta_emergencia.connect(self.mostrar_alerta_emergencia)

    # --- SLOTS Y ACTUALIZACIÓN VISUAL ---

    @QtCore.Slot(dict)
    def actualizar_telemetria(self, data: dict):
        """Actualiza gráficos y tarjetas con datos entrantes de telemetría."""
        hum = data.get("humedad_suelo")
        temp = data.get("temperatura")
        hum_amb = data.get("humedad_ambiente")
        bomba = data.get("bomba_activa", self.controlador.actuador.estado_actual)

        if hum is not None:
            lbl = self.card_humedad.findChild(QtWidgets.QLabel, "lblValor")
            if lbl:
                lbl.setText(f"{hum:.1f} %")
                # Cambiar color según banda óptima o estrés
                if hum <= self.zona.hc:
                    lbl.setStyleSheet("font-size: 20px; font-weight: 900; color: #f38ba8;")  # Rojo
                elif self.zona.h_min <= hum <= self.zona.h_max:
                    lbl.setStyleSheet("font-size: 20px; font-weight: 900; color: #a6e3a1;")  # Verde óptimo
                else:
                    lbl.setStyleSheet("font-size: 20px; font-weight: 900; color: #f9e2af;")  # Amarillo

            # Actualizar buffer de gráfico
            self._contador_tiempo += 1
            self.puntos_x.append(self._contador_tiempo)
            self.puntos_humedad.append(hum)
            self.curva_humedad.setData(list(self.puntos_x), list(self.puntos_humedad))

        if temp is not None:
            lbl_t = self.card_temperatura.findChild(QtWidgets.QLabel, "lblValor")
            if lbl_t:
                lbl_t.setText(f"{temp:.1f} °C")

        if hum_amb is not None:
            lbl_ha = self.card_hum_amb.findChild(QtWidgets.QLabel, "lblValor")
            if lbl_ha:
                lbl_ha.setText(f"{hum_amb:.1f} %")

        # Estado visual de la bomba
        lbl_b = self.card_bomba.findChild(QtWidgets.QLabel, "lblValor")
        if lbl_b:
            if bomba:
                lbl_b.setText("ENCENDIDA 💧")
                lbl_b.setStyleSheet("font-size: 20px; font-weight: 900; color: #a6e3a1;")
            else:
                lbl_b.setText("APAGADA")
                lbl_b.setStyleSheet("font-size: 20px; font-weight: 900; color: #6c7086;")

    @QtCore.Slot(str, str)
    def actualizar_estado_fsm(self, estado_nombre: str, detalle: str):
        """Refleja los cambios de la máquina de estados en la barra superior."""
        self.lbl_estado_fsm.setText(f"ESTADO: {estado_nombre}")
        self._log_mensaje(f"[FSM] Transición a {estado_nombre}: {detalle}")

    @QtCore.Slot(dict)
    def registrar_evento_riego_gui(self, ev: dict):
        """Registra en la consola de la UI el evento de riego completado."""
        self._log_mensaje(
            f"💧 [RIEGO EJECUTADO] Origen: {ev.get('origen')} | "
            f"Duración: {ev.get('duracion_segundos')}s | "
            f"Volumen: {ev.get('volumen_ml')}ml | Motivo: {ev.get('motivo')}"
        )

    @QtCore.Slot(str)
    def mostrar_alerta_emergencia(self, motivo: str):
        """Muestra una advertencia visual inmediata si se activa la parada de emergencia."""
        self.lbl_modo_badge.setText("PARADA DE EMERGENCIA")
        self.lbl_modo_badge.setStyleSheet("background-color: #f38ba8; color: #11111b; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        self._log_mensaje(f"🚨 ¡PARADA DE EMERGENCIA ACTIVA! {motivo}")

    def _log_mensaje(self, msg: str):
        """Añade una línea con marca temporal a la bitácora inferior."""
        hora = datetime.now().strftime("%H:%M:%S")
        self.txt_log.append(f"[{hora}] {msg}")

    # --- MANEJADORES DE ACCIONES DEL OPERADOR ---

    def _on_toggle_modo_clicked(self):
        """Conmuta entre modo manual y automático."""
        nuevo_modo = not self.controlador.modo_manual
        try:
            self.controlador.alternar_modo(nuevo_modo)
            if nuevo_modo:
                self.btn_toggle_modo.setText("Cambiar a Modo Automático")
                self.lbl_modo_badge.setText("MODO MANUAL")
                self.lbl_modo_badge.setStyleSheet("background-color: #f9e2af; color: #11111b; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
                self.btn_regar_manual.setEnabled(True)
                self.btn_detener_riego.setEnabled(True)
            else:
                self.btn_toggle_modo.setText("Cambiar a Modo Manual")
                self.lbl_modo_badge.setText("MODO AUTOMÁTICO")
                self.lbl_modo_badge.setStyleSheet("background-color: #a6e3a1; color: #11111b; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
                self.btn_regar_manual.setEnabled(False)
                self.btn_detener_riego.setEnabled(False)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Error de Control", str(e))

    def _on_estrategia_changed(self, index: int):
        """Cambia dinámicamente la estrategia de riego según el patrón Strategy."""
        nombre = self.combo_estrategia.currentText()
        if nombre == "UMBRAL_FIJO":
            est = EstrategiaUmbralFija(umbral_minimo=self.zona.hc, duracion_segundos=self.zona.t_min)
        elif nombre == "PROGRAMADA_HORARIO":
            est = EstrategiaProgramadaHorario()
        else:
            est = construir_estrategia_predictiva_integrada(self.repositorio or self.controlador.repositorio)

        self.controlador.establecer_estrategia(est)
        self._log_mensaje(f"[Strategy Pattern] Estrategia activa cambiada a: {nombre}")

    def _on_regar_manual_clicked(self):
        """Ordena la activación manual de la bomba."""
        duracion = self.spin_duracion_manual.value()
        try:
            exito = self.controlador.ejecutar_ciclo_riego_manual(duracion)
            if exito:
                self._log_mensaje(f"Comando manual enviado: bomba encendida por {duracion} segundos.")
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Acción Bloqueada", str(e))

    def _on_detener_riego_clicked(self):
        """Detiene de inmediato el riego manual."""
        self.controlador.detener_riego_manual()
        self._log_mensaje("Comando manual: bomba apagada inmediatamente.")

    def _on_emergencia_clicked(self):
        """Dispara la parada de emergencia."""
        self.controlador.activar_parada_emergencia("Activada manualmente por operador desde Panel HMI.")

    def _on_reset_emergencia_clicked(self):
        """Restablece el sistema tras la emergencia."""
        self.controlador.resetear_parada_emergencia()
        self.lbl_modo_badge.setText("MODO AUTOMÁTICO")
        self.lbl_modo_badge.setStyleSheet("background-color: #a6e3a1; color: #11111b; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        self._log_mensaje("Parada de emergencia restablecida por el operador.")


def lanzar_panel_hmi(
    controlador: ControladorRiego,
    bridge_senales: Optional[TelemetriaSignalBridge] = None,
    repositorio: Optional[RepositorioOperativo] = None
):
    """Punto de entrada para ejecutar la interfaz gráfica PySide6."""
    app = QtWidgets.QApplication.instance()
    if not app:
        app = QtWidgets.QApplication(sys.argv)
    ventana = IrrigationHMIMainWindow(
        controlador=controlador,
        bridge_senales=bridge_senales,
        repositorio=repositorio
    )
    ventana.show()
    return app.exec()


if __name__ == "__main__":
    from core.models import Actuador
    from simulator.virtual_esp32 import VirtualESP32

    # 1. Asegurar bases de datos SQLite en modo WAL
    repo = RepositorioOperativo(db_path=settings.DB_OPERATIVA_PATH, enable_wal=settings.SQLITE_ENABLE_WAL)

    # 2. Configurar zona agroclimática y actuador
    zona_demo = ZonaCultivo(
        nombre_zona="Invernadero Experimental (Lechuga Bajo Cubierta)",
        especie="Lactuca sativa L.",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=30,
        intervalo_min_delta_minutos=0.5,  # 30 segundos para demostración fluida
        caudal_bomba_q_ml_s=25.0,
        zona_id="ZONA-01"
    )
    bomba_demo = Actuador(tipo="BOMBA_RIEGO", pin_hardware=26, actuador_id="ACT-BOMBA-01")
    zona_demo.agregar_actuador(bomba_demo)
    repo.guardar_o_actualizar_zona(zona_demo)

    # 3. Inicializar controlador FSM con EstrategiaPredictiva + AgentePredictivoRAG
    estrategia_demo = construir_estrategia_predictiva_integrada(repo)
    controlador_demo = ControladorRiego(
        zona_cultivo=zona_demo,
        actuador=bomba_demo,
        estrategia_inicial=estrategia_demo,
        repositorio=repo
    )
    controlador_demo.iniciar_sistema()
    bridge_demo = TelemetriaSignalBridge(controlador_demo)

    # 4. Iniciar simulación de hardware en segundo plano para alimentar la interfaz en vivo
    simulador = VirtualESP32(
        nodo_id="ESP32-VIRTUAL-01",
        zona_id="ZONA-01",
        intervalo_muestreo_segundos=2.0
    )

    def on_telemetria_llegada(data: dict):
        controlador_demo.recibir_telemetria(data)
        bridge_demo.emitir_telemetria(data)

    simulador.on_telemetry_callback = on_telemetria_llegada
    simulador.start()

    # 5. Ejecutar bucle principal de PySide6
    codigo = lanzar_panel_hmi(controlador_demo, bridge_senales=bridge_demo, repositorio=repo)
    simulador.stop()
    sys.exit(codigo)
