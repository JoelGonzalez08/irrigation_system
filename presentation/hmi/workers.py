"""Workers asíncronos y señales PySide6 para la interfaz HMI.
Concurrencia segura: la captura de datos nunca bloquea el hilo principal de la interfaz gráfica.
"""
from typing import Optional
from PySide6 import QtCore

from core.models import EventoRiego, LecturaSensor
from core.state_machine import ControladorRiego, EstadoSistema


class TelemetriaSignalBridge(QtCore.QObject):
    """Puente de señales Qt para transmitir eventos del backend hacia la interfaz gráfica."""
    
    # Señales emitidas hacia la GUI
    telemetria_recibida = QtCore.Signal(dict)
    estado_cambiado = QtCore.Signal(str, str)
    evento_riego_registrado = QtCore.Signal(dict)
    alerta_emergencia = QtCore.Signal(str)

    def __init__(self, controlador: Optional[ControladorRiego] = None):
        super().__init__()
        self.controlador = controlador
        if self.controlador:
            self._conectar_controlador()

    def _conectar_controlador(self):
        """Engancha los callbacks del ControladorRiego a las señales de PySide6."""
        cb_estado_original = self.controlador.on_estado_changed
        cb_evento_original = self.controlador.on_evento_riego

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

        self.controlador.on_estado_changed = on_estado
        self.controlador.on_evento_riego = on_evento

    def emitir_telemetria(self, data: dict):
        """Emite una lectura para actualizar gráficas y manómetros en la GUI."""
        self.telemetria_recibida.emit(data)
