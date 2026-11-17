"""Entidades formales del Diagrama de Clases UML del Sistema de Riego IoT.

Implementa las clases de dominio especificadas en el modelo orientado a objetos:
- NodoESP32: Microcontrolador de campo que agrega sensores y actuadores.
- Prediccion: Resultado formal del motor predictivo con evaluación de umbral de riesgo.
- FuenteDocumentalExterna: Abstracción de fuentes externas (Open-Meteo, corpus FAO-56).
- Usuario y Tecnico: Jerarquía de actores con operaciones de supervisión, parametrización y calibración.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from .actuador import Actuador
from .lectura import LecturaSensor
from .sensor import Sensor, SensorHumedadSuelo
from .zona_cultivo import ZonaCultivo


class NodoESP32:
    """Representa el nodo microcontrolador ESP32 en campo según el Diagrama de Clases UML."""

    def __init__(
        self,
        ip: str = "192.168.1.100",
        estado_conexion: str = "CONECTADO",
        nodo_id: Optional[str] = None,
        zona_id: str = "ZONA-01",
    ):
        self.id: UUID = uuid4()
        self.nodo_id: str = nodo_id or f"ESP32-{str(self.id)[:8]}"
        self.ip: str = ip
        self.estado_conexion: str = estado_conexion
        self.zona_id: str = zona_id
        self.sensores: Dict[str, Sensor] = {}
        self.actuadores: Dict[str, Actuador] = {}

    def agregar_sensor(self, sensor: Sensor) -> None:
        """Asocia un sensor físico al nodo ESP32."""
        self.sensores[sensor.sensor_id] = sensor

    def agregar_actuador(self, actuador: Actuador) -> None:
        """Asocia un actuador físico (relé/bomba) al nodo ESP32."""
        self.actuadores[actuador.actuador_id] = actuador

    def leer_sensores(self, valores_crudos: Optional[Dict[str, float]] = None) -> List[LecturaSensor]:
        """Lee todos los sensores asociados al nodo y retorna la lista de LecturaSensor."""
        lecturas: List[LecturaSensor] = []
        crudos = valores_crudos or {}
        for sid, sensor in self.sensores.items():
            if sid in crudos:
                lectura = sensor.registrar_lectura(float(crudos[sid]))
                lecturas.append(lectura)
            elif sensor.tipo in crudos:
                lectura = sensor.registrar_lectura(float(crudos[sensor.tipo]))
                lecturas.append(lectura)
            elif sensor.ultima_lectura is not None:
                lecturas.append(sensor.ultima_lectura)
        return lecturas

    def leerSensores(self, valores_crudos: Optional[Dict[str, float]] = None) -> List[LecturaSensor]:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.leer_sensores(valores_crudos=valores_crudos)

    def ejecutar_comando(self, comando: str, duracion_segundos: int = 10) -> bool:
        """Ejecuta un comando de control sobre los actuadores del nodo ('ACTIVAR_RIEGO', 'DETENER_RIEGO')."""
        cmd = comando.strip().upper()
        if not self.actuadores:
            return False

        exito_global = True
        for actuador in self.actuadores.values():
            if cmd in ("ACTIVAR_RIEGO", "REGAR", "ENCENDER"):
                exito_global = actuador.activar(duracion_segundos) and exito_global
            elif cmd in ("DETENER_RIEGO", "APAGAR"):
                exito_global = actuador.desactivar() and exito_global
            else:
                return False
        return exito_global

    def ejecutarComando(self, comando: str, duracion_segundos: int = 10) -> bool:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.ejecutar_comando(comando=comando, duracion_segundos=duracion_segundos)

    def enviar_telemetria(self, valores_crudos: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
        """Empaqueta las lecturas actuales de los sensores en una trama JSON estándar M2M."""
        lecturas = self.leer_sensores(valores_crudos=valores_crudos)
        bomba_activa = any(a.estado_actual for a in self.actuadores.values())
        payload: Dict[str, Any] = {
            "nodo_id": self.nodo_id,
            "zona_id": self.zona_id,
            "ip": self.ip,
            "estado_conexion": self.estado_conexion,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "bomba_activa": bomba_activa,
        }
        for lec in lecturas:
            payload[lec.tipo_variable] = lec.valor
        return payload

    def enviarTelemetria(self, valores_crudos: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.enviar_telemetria(valores_crudos=valores_crudos)


@dataclass(frozen=True)
class Prediccion:
    """Entidad formal del Diagrama de Clases UML que encapsula un pronóstico agroclimático/hídrico."""
    humedad_estimada: float
    probabilidad_lluvia: float
    confianza: float
    recomendacion_accion: str
    zona_id: str = "ZONA-01"
    id: UUID = field(default_factory=uuid4)
    fecha_generacion: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    fragmentos_citados: Tuple[str, ...] = field(default_factory=tuple)

    def supera_umbral_riesgo(
        self,
        umbral_confianza: float = 0.70,
        umbral_humedad_critica: float = 15.0,
        umbral_lluvia_bloqueo_pct: float = 70.0,
    ) -> bool:
        """Evalúa si la predicción supera el umbral de riesgo hídrico para justificar riego preventivo."""
        prob_pct = self.probabilidad_lluvia * 100.0 if self.probabilidad_lluvia <= 1.0 else self.probabilidad_lluvia
        if self.confianza < umbral_confianza:
            return False
        if prob_pct >= umbral_lluvia_bloqueo_pct:
            return False
        return self.humedad_estimada <= umbral_humedad_critica

    def SuperaUmbralRiesgo(
        self,
        umbral_confianza: float = 0.70,
        umbral_humedad_critica: float = 15.0,
        umbral_lluvia_bloqueo_pct: float = 70.0,
    ) -> bool:
        """Método formal exacto del Diagrama de Clases UML."""
        return self.supera_umbral_riesgo(
            umbral_confianza=umbral_confianza,
            umbral_humedad_critica=umbral_humedad_critica,
            umbral_lluvia_bloqueo_pct=umbral_lluvia_bloqueo_pct,
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serializa la predicción a diccionario."""
        return {
            "id": str(self.id),
            "zona_id": self.zona_id,
            "fecha_generacion": self.fecha_generacion.isoformat(),
            "humedad_estimada": self.humedad_estimada,
            "probabilidad_lluvia": self.probabilidad_lluvia,
            "confianza": self.confianza,
            "recomendacion_accion": self.recomendacion_accion,
            "fragmentos_citados": list(self.fragmentos_citados),
        }


class FuenteDocumentalExterna:
    """Representa una fuente externa de datos o literatura científica (Diagrama de Clases UML)."""

    def __init__(
        self,
        nombre: str,
        tipo: str = "CORPUS_AGRONOMICO",
        endpoint: str = "local://knowledge_base",
        proveedor_fn: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
        fuente_id: Optional[UUID] = None,
    ):
        self.id: UUID = fuente_id or uuid4()
        self.nombre: str = nombre
        self.tipo: str = tipo
        self.endpoint: str = endpoint
        self._proveedor_fn = proveedor_fn

    def obtener_datos(self, parametros: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Recupera datos estructurados desde el endpoint o proveedor configurado."""
        params = parametros or {}
        if self._proveedor_fn is not None:
            return self._proveedor_fn(params)
        return {
            "id": str(self.id),
            "nombre": self.nombre,
            "tipo": self.tipo,
            "endpoint": self.endpoint,
            "parametros": params,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "estado": "DISPONIBLE",
        }

    def obtenerDatos(self, parametros: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Alias camelCase conforme al Diagrama de Clases UML."""
        return self.obtener_datos(parametros=parametros)


class Usuario:
    """Actor base del sistema conforme al Diagrama de Clases y Casos de Uso UML."""

    def __init__(
        self,
        nombre: str,
        correo: str = "operador@utb.edu.co",
        rol: str = "OPERADOR",
        usuario_id: Optional[UUID] = None,
    ):
        self.id: UUID = usuario_id or uuid4()
        self.nombre: str = nombre
        self.correo: str = correo
        self.rol: str = rol

    def visualizar_metricas(self, controlador_o_estado: Any) -> Dict[str, Any]:
        """Obtiene el resumen de métricas operativas desde el ControladorRiego o diccionario de estado."""
        if hasattr(controlador_o_estado, "obtener_estado_completo"):
            return controlador_o_estado.obtener_estado_completo()
        if isinstance(controlador_o_estado, dict):
            return dict(controlador_o_estado)
        return {"usuario": self.nombre, "rol": self.rol, "estado": str(controlador_o_estado)}

    def VisualizarMetricas(self, controlador_o_estado: Any) -> Dict[str, Any]:
        """Método formal exacto del Diagrama de Clases UML."""
        return self.visualizar_metricas(controlador_o_estado)

    def configurar_parametros(self, zona: ZonaCultivo, **parametros: Any) -> ZonaCultivo:
        """Actualiza los parámetros agronómicos/hidráulicos de una ZonaCultivo."""
        for k, v in parametros.items():
            if hasattr(zona, k):
                setattr(zona, k, v)
        return zona

    def ConfigurarParametros(self, zona: ZonaCultivo, **parametros: Any) -> ZonaCultivo:
        """Método formal exacto del Diagrama de Clases UML."""
        return self.configurar_parametros(zona, **parametros)

    def activar_modo_manual(self, controlador: Any, activo: bool = True) -> None:
        """Conmuta el ControladorRiego hacia Modo Manual o Automático."""
        if hasattr(controlador, "alternar_modo"):
            controlador.alternar_modo(modo_manual=activo)

    def ActivarModoManual(self, controlador: Any, activo: bool = True) -> None:
        """Método formal exacto del Diagrama de Clases UML."""
        self.activar_modo_manual(controlador, activo=activo)


class Tecnico(Usuario):
    """Subclase especializada de Usuario con privilegios de calibración y diagnóstico técnico (UML)."""

    def __init__(
        self,
        nombre: str,
        correo: str = "tecnico@utb.edu.co",
        especialidad: str = "Instrumentación IoT y Agronomía",
        usuario_id: Optional[UUID] = None,
    ):
        super().__init__(nombre=nombre, correo=correo, rol="TECNICO", usuario_id=usuario_id)
        self.especialidad: str = especialidad

    def calibrar_sensor(
        self,
        sensor: Sensor,
        offset: float = 0.0,
        r_seco: Optional[float] = None,
        r_saturacion: Optional[float] = None,
    ) -> None:
        """Ajusta el offset de calibración y, para sensores capacitivos de suelo, las referencias (Rs, Rh)."""
        sensor.calibracion_offset = float(offset)
        if isinstance(sensor, SensorHumedadSuelo) and r_seco is not None and r_saturacion is not None:
            sensor.calibrar_referencias(r_seco=r_seco, r_saturacion=r_saturacion)

    def CalibrarSensor(
        self,
        sensor: Sensor,
        offset: float = 0.0,
        r_seco: Optional[float] = None,
        r_saturacion: Optional[float] = None,
    ) -> None:
        """Método formal exacto del Diagrama de Clases UML."""
        self.calibrar_sensor(sensor=sensor, offset=offset, r_seco=r_seco, r_saturacion=r_saturacion)

    def diagnosticar_fallo(self, controlador: Any) -> Dict[str, Any]:
        """Inspecciona el controlador para emitir un dictamen técnico de fallos y contingencias."""
        estado_info = self.visualizar_metricas(controlador)
        estado_gen = estado_info.get("estado_general", "DESCONOCIDO")
        requiere_intervencion = estado_gen in (
            "PARADA_EMERGENCIA",
            "FALLO_ACTUADOR",
            "FALLO_TELEMETRIA",
            "MODO_DEGRADADO",
            "FALLO_INICIALIZACION",
            "FALLO_PERSISTENCIA",
            "FALLO_MOTOR_PREDICTIVO",
        )
        return {
            "tecnico": self.nombre,
            "especialidad": self.especialidad,
            "estado_general": estado_gen,
            "requiere_intervencion": requiere_intervencion,
            "motivo_emergencia": estado_info.get("motivo_emergencia", ""),
            "subestado_fallo": estado_info.get("subestado_fallo"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def DiagnosticarFallo(self, controlador: Any) -> Dict[str, Any]:
        """Método formal exacto del Diagrama de Clases UML."""
        return self.diagnosticar_fallo(controlador)
