"""Workers asíncronos y señales PySide6 para la interfaz HMI.
Concurrencia segura: la captura de datos y las consultas al Agente RAG de Nivel 3
nunca bloquean el hilo principal de la interfaz gráfica.
"""
from typing import Any, Callable, Dict, Optional
from PySide6 import QtCore

from core.models import EventoRiego, LecturaSensor
from core.state_machine import ControladorRiego, EstadoSistema


class TelemetriaSignalBridge(QtCore.QObject):
    """Puente de señales Qt para transmitir eventos del backend y del Agente Nivel 3 hacia la GUI."""

    # Señales emitidas hacia la GUI
    telemetria_recibida = QtCore.Signal(dict)
    estado_cambiado = QtCore.Signal(str, str)
    evento_riego_registrado = QtCore.Signal(dict)
    alerta_emergencia = QtCore.Signal(str)
    # Señales del Agente RAG Nivel 3 (HITL, Consultor Operativo y Estado Cognitivo)
    solicitud_hitl = QtCore.Signal(dict)
    respuesta_consultor_rag = QtCore.Signal(dict)
    estado_agente_actualizado = QtCore.Signal(str, dict)

    def __init__(self, controlador: Optional[ControladorRiego] = None):
        super().__init__()
        self.controlador = controlador
        if self.controlador:
            self._conectar_controlador()

    def _conectar_controlador(self):
        """Engancha los callbacks del ControladorRiego a las señales de PySide6."""
        cb_estado_original = self.controlador.on_estado_changed
        cb_evento_original = self.controlador.on_evento_riego
        cb_hitl_original = getattr(self.controlador, "on_solicitud_hitl", None)

        def on_estado(nuevo_estado: EstadoSistema, detalle: str):
            if cb_estado_original:
                cb_estado_original(nuevo_estado, detalle)
            self.estado_cambiado.emit(nuevo_estado.name, detalle)
            if nuevo_estado == EstadoSistema.PARADA_EMERGENCIA:
                self.alerta_emergencia.emit(detalle)

        def on_evento(evento: EventoRiego):
            if cb_evento_original:
                cb_evento_original(evento)
            self.evento_riego_registrado.emit(evento.to_dict())

        def on_hitl(ticket_dict: dict):
            if cb_hitl_original:
                cb_hitl_original(ticket_dict)
            self.solicitud_hitl.emit(ticket_dict)

        self.controlador.on_estado_changed = on_estado
        self.controlador.on_evento_riego = on_evento
        self.controlador.on_solicitud_hitl = on_hitl

    def emitir_telemetria(self, data: dict):
        """Emite una lectura para actualizar gráficas y manómetros en la GUI."""
        self.telemetria_recibida.emit(data)

    def emitir_solicitud_hitl(self, payload_ticket: dict):
        """Notifica a la GUI que una propuesta del Agente Nivel 3 requiere confirmación humana (HITL)."""
        self.solicitud_hitl.emit(payload_ticket)

    def emitir_respuesta_consultor(self, resultado: dict):
        """Entrega el diagnóstico operativo o auditoría de fórmulas sin bloquear la GUI."""
        self.respuesta_consultor_rag.emit(resultado)


class AgenteRAGWorker(QtCore.QRunnable):
    """Worker asíncrono para ejecutar inferencia del Agente RAG o consultas del agricultor en QThreadPool."""

    def __init__(
        self,
        tarea_fn: Callable[[], Dict[str, Any]],
        bridge: TelemetriaSignalBridge,
        tipo_tarea: str = "DIAGNOSTICO_OPERATIVO",
    ):
        super().__init__()
        self.tarea_fn = tarea_fn
        self.bridge = bridge
        self.tipo_tarea = tipo_tarea

    @QtCore.Slot()
    def run(self):
        self.bridge.estado_agente_actualizado.emit("RAZONANDO_RAG", {"tipo": self.tipo_tarea})
        try:
            resultado = self.tarea_fn()
            self.bridge.emitir_respuesta_consultor(resultado)
            if resultado.get("modo_ejecucion") == "REQUIERE_APROBACION_HUMANA":
                self.bridge.emitir_solicitud_hitl(resultado)
            self.bridge.estado_agente_actualizado.emit("COMPLETADO", resultado)
        except Exception as e:
            self.bridge.estado_agente_actualizado.emit("ERROR", {"error": str(e), "tipo": self.tipo_tarea})
