"""Implementación del Patrón GoF Repository para persistencia en SQLite (RepositorioDatos / RepositorioOperativo).
Aísla al resto del sistema de los detalles del motor de base de datos, garantizando el guardado de lecturas,
registro de anomalías (Sección 5.4) y cálculo de series temporales (D10, D17).
"""
import hashlib
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from core.models import EventoRiego, LecturaSensor, ZonaCultivo
from .database import DatabaseManager

logger = logging.getLogger("Repository")


class RepositorioOperativo:
    """Encapsula toda interacción con SQLite (operativa.db): zonas, lecturas, anomalías, series y eventos."""

    def __init__(self, db_path: str, enable_wal: bool = True):
        self.db_path = db_path
        self.enable_wal = enable_wal
        DatabaseManager.init_operativa_db(db_path, enable_wal=enable_wal)

    def _get_connection(self) -> sqlite3.Connection:
        return DatabaseManager.get_connection(self.db_path, enable_wal=self.enable_wal)

    # --- ZONAS DE CULTIVO ---

    def guardar_o_actualizar_zona(self, zona: ZonaCultivo):
        """Persiste o actualiza la parametrización de una ZonaCultivo."""
        sql = """
        INSERT INTO zonas_cultivo (
            zona_id, nombre_zona, especie, hc, h_min, h_max, t_min, t_max,
            delta_min_minutos, q_ml_s, kc, etapa_fenologica, area_m2, ultimo_riego_timestamp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(zona_id) DO UPDATE SET
            nombre_zona=excluded.nombre_zona,
            especie=excluded.especie,
            hc=excluded.hc,
            h_min=excluded.h_min,
            h_max=excluded.h_max,
            t_min=excluded.t_min,
            t_max=excluded.t_max,
            delta_min_minutos=excluded.delta_min_minutos,
            q_ml_s=excluded.q_ml_s,
            kc=excluded.kc,
            etapa_fenologica=excluded.etapa_fenologica,
            area_m2=excluded.area_m2,
            ultimo_riego_timestamp=excluded.ultimo_riego_timestamp;
        """
        ultimo_riego_str = zona.ultimo_riego_timestamp.isoformat() if zona.ultimo_riego_timestamp else None
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(sql, (
                    zona.zona_id, zona.nombre_zona, zona.especie_original, zona.hc, zona.h_min, zona.h_max,
                    zona.t_min, zona.t_max, zona.delta_min_minutos, zona.q_ml_s, zona.kc,
                    zona.etapa_fenologica, zona.area_m2, ultimo_riego_str
                ))
        finally:
            conn.close()

    def obtener_zona(self, zona_id: str) -> Optional[ZonaCultivo]:
        """Recupera una ZonaCultivo por su identificador."""
        sql = "SELECT * FROM zonas_cultivo WHERE zona_id = ?;"
        conn = self._get_connection()
        try:
            row = conn.execute(sql, (zona_id,)).fetchone()
            if not row:
                return None
            zona = ZonaCultivo(
                zona_id=row["zona_id"],
                nombre_zona=row["nombre_zona"],
                especie=row["especie"],
                humedad_critica_hc=row["hc"],
                banda_optima_hmin=row["h_min"],
                banda_optima_hmax=row["h_max"],
                duracion_min_tmin=row["t_min"],
                duracion_max_tmax=row["t_max"],
                intervalo_min_delta_minutos=row["delta_min_minutos"],
                caudal_bomba_q_ml_s=row["q_ml_s"],
                coeficiente_kc=row["kc"],
                etapa_fenologica=row["etapa_fenologica"],
                area_m2=row["area_m2"]
            )
            if row["ultimo_riego_timestamp"]:
                zona.ultimo_riego_timestamp = datetime.fromisoformat(row["ultimo_riego_timestamp"])
            return zona
        finally:
            conn.close()

    def listar_zonas(self) -> List[ZonaCultivo]:
        """Lista todas las zonas configuradas en el sistema."""
        sql = "SELECT zona_id FROM zonas_cultivo ORDER BY nombre_zona ASC;"
        conn = self._get_connection()
        try:
            rows = conn.execute(sql).fetchall()
            zonas = []
            for r in rows:
                z = self.obtener_zona(r["zona_id"])
                if z:
                    zonas.append(z)
            return zonas
        finally:
            conn.close()

    # --- LECTURAS DE SENSORES Y REGISTRO DE ANOMALÍAS (Sección 5.4) ---

    def registrar_anomalia_lectura(
        self,
        sensor_id: str,
        tipo_variable: str,
        valor: Optional[float],
        motivo: str,
        zona_id: Optional[str] = None,
        fecha_hora: Optional[datetime] = None
    ):
        """Registra en operativa.db una lectura descartada por validación determinista (Sección 5.4)."""
        sql = """
        INSERT INTO anomalias_lectura (id, sensor_id, zona_id, tipo_variable, valor, motivo, fecha_hora)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """
        ts = (fecha_hora or datetime.now(timezone.utc)).isoformat()
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(sql, (str(uuid4()), sensor_id, zona_id, tipo_variable, valor, motivo, ts))
        finally:
            conn.close()

    def obtener_anomalias(self, zona_id: Optional[str] = None, limite: int = 50) -> List[Dict[str, Any]]:
        """Recupera las anomalías de lectura registradas en operativa.db."""
        if zona_id:
            sql = "SELECT * FROM anomalias_lectura WHERE zona_id = ? ORDER BY fecha_hora DESC LIMIT ?;"
            params: Tuple[Any, ...] = (zona_id, limite)
        else:
            sql = "SELECT * FROM anomalias_lectura ORDER BY fecha_hora DESC LIMIT ?;"
            params = (limite,)
        conn = self._get_connection()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def guardar_lectura(self, lectura: LecturaSensor, zona_id: Optional[str] = None):
        """Almacena una medición puntual tras comprobar esValida(). Si es inválida, la descarta y registra anomalía."""
        valida, motivo = lectura.esValida()
        if not valida:
            logger.warning(f"Lectura inválida descartada y registrada como anomalía: {motivo} ({lectura.to_dict()})")
            self.registrar_anomalia_lectura(
                sensor_id=lectura.sensor_id,
                tipo_variable=lectura.tipo_variable,
                valor=lectura.valor,
                motivo=motivo,
                zona_id=zona_id,
                fecha_hora=lectura.fecha_hora
            )
            return

        sql = """
        INSERT INTO lecturas_sensor (id, sensor_id, zona_id, tipo_variable, valor, unidad_medida, fecha_hora)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(sql, (
                    str(lectura.id),
                    lectura.sensor_id,
                    zona_id,
                    lectura.tipo_variable,
                    lectura.valor,
                    lectura.unidad_medida,
                    lectura.fecha_hora.isoformat()
                ))
        finally:
            conn.close()

    def guardar_lecturas_batch(self, lecturas: List[LecturaSensor], zona_id: Optional[str] = None):
        """Inserta un lote de lecturas válidas dentro de una única transacción atómica."""
        if not lecturas:
            return

        datos = []
        for l in lecturas:
            valida, motivo = l.esValida()
            if valida:
                datos.append((
                    str(l.id), l.sensor_id, zona_id, l.tipo_variable,
                    l.valor, l.unidad_medida, l.fecha_hora.isoformat()
                ))
            else:
                self.registrar_anomalia_lectura(
                    sensor_id=l.sensor_id,
                    tipo_variable=l.tipo_variable,
                    valor=l.valor,
                    motivo=motivo,
                    zona_id=zona_id,
                    fecha_hora=l.fecha_hora
                )

        if not datos:
            return

        sql = """
        INSERT INTO lecturas_sensor (id, sensor_id, zona_id, tipo_variable, valor, unidad_medida, fecha_hora)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """
        conn = self._get_connection()
        try:
            with conn:
                conn.executemany(sql, datos)
        finally:
            conn.close()

    def obtener_historico(
        self,
        sensor_id: str,
        limite: int = 100,
        fecha_inicio: Optional[datetime] = None,
        fecha_fin: Optional[datetime] = None
    ) -> List[Dict[str, Any]]:
        """Recupera la serie temporal de un sensor específico con filtro temporal opcional."""
        query = "SELECT * FROM lecturas_sensor WHERE sensor_id = ?"
        params: List[Any] = [sensor_id]

        if fecha_inicio:
            query += " AND fecha_hora >= ?"
            params.append(fecha_inicio.isoformat())
        if fecha_fin:
            query += " AND fecha_hora <= ?"
            params.append(fecha_fin.isoformat())

        query += " ORDER BY fecha_hora DESC LIMIT ?;"
        params.append(limite)

        conn = self._get_connection()
        try:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in reversed(rows)]
        finally:
            conn.close()

    def obtener_historico_zona(
        self,
        zona_id: str,
        tipo_variable: Optional[str] = None,
        limite: int = 500
    ) -> List[Dict[str, Any]]:
        """Recupera lecturas agrupadas por zona de cultivo para el análisis de series temporales."""
        query = "SELECT * FROM lecturas_sensor WHERE zona_id = ?"
        params: List[Any] = [zona_id]

        if tipo_variable:
            query += " AND tipo_variable = ?"
            params.append(tipo_variable)

        query += " ORDER BY fecha_hora DESC LIMIT ?;"
        params.append(limite)

        conn = self._get_connection()
        try:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in reversed(rows)]
        finally:
            conn.close()

    def obtener_extremos_temperatura_24h(
        self,
        zona_id: str,
        hasta: Optional[datetime] = None,
        default_tmax: float = 32.0,
        default_tmin: float = 25.0
    ) -> Tuple[float, float, float]:
        """D10: Calcula (Tmax, Tmin, Tmed) en la ventana de 24 h previas para Hargreaves-Samani."""
        fin = hasta or datetime.now(timezone.utc)
        inicio = fin - timedelta(hours=24)
        sql = """
        SELECT MIN(valor) AS tmin, MAX(valor) AS tmax
        FROM lecturas_sensor
        WHERE zona_id = ?
          AND tipo_variable IN ('temperatura', 'temperatura_aire', 'temperatura_sht')
          AND fecha_hora >= ? AND fecha_hora <= ?;
        """
        conn = self._get_connection()
        try:
            row = conn.execute(sql, (zona_id, inicio.isoformat(), fin.isoformat())).fetchone()
            if row and row["tmax"] is not None and row["tmin"] is not None:
                tmax = float(row["tmax"])
                tmin = float(row["tmin"])
                if tmax <= tmin:
                    tmax = tmin + 1.0
                return tmax, tmin, (tmax + tmin) / 2.0
            return default_tmax, default_tmin, (default_tmax + default_tmin) / 2.0
        finally:
            conn.close()

    def obtener_serie_secado_6h(
        self,
        zona_id: str,
        hasta: Optional[datetime] = None,
        ventana_horas: float = 6.0
    ) -> Tuple[List[float], List[float]]:
        """D17 / F23: Devuelve (t_horas_relativas, theta_pct) en ventana de 6 h sin riegos."""
        fin = hasta or datetime.now(timezone.utc)
        inicio = fin - timedelta(hours=ventana_horas)

        # Verificar si hubo eventos de riego dentro de la ventana; si hubo, recortar después del último riego + 20 min
        eventos = self.obtener_eventos_riego(zona_id, limite=20)
        for ev in eventos:
            t_ev = datetime.fromisoformat(ev["fecha_hora"])
            if t_ev.tzinfo is None:
                t_ev = t_ev.replace(tzinfo=timezone.utc)
            if inicio <= t_ev <= fin:
                inicio = max(inicio, t_ev + timedelta(minutes=20))

        sql = """
        SELECT fecha_hora, valor
        FROM lecturas_sensor
        WHERE zona_id = ?
          AND tipo_variable = 'humedad_suelo'
          AND fecha_hora >= ? AND fecha_hora <= ?
        ORDER BY fecha_hora ASC;
        """
        conn = self._get_connection()
        try:
            rows = conn.execute(sql, (zona_id, inicio.isoformat(), fin.isoformat())).fetchall()
            if not rows:
                return [], []
            t0 = datetime.fromisoformat(rows[0]["fecha_hora"])
            if t0.tzinfo is None:
                t0 = t0.replace(tzinfo=timezone.utc)
            t_horas: List[float] = []
            thetas: List[float] = []
            for r in rows:
                ti = datetime.fromisoformat(r["fecha_hora"])
                if ti.tzinfo is None:
                    ti = ti.replace(tzinfo=timezone.utc)
                t_horas.append((ti - t0).total_seconds() / 3600.0)
                thetas.append(float(r["valor"]))
            return t_horas, thetas
        finally:
            conn.close()

    # --- EVENTOS DE RIEGO ---

    def guardar_evento(self, evento: EventoRiego):
        """Registra un evento de riego ejecutado y actualiza la marca de último riego en la zona."""
        sql_evento = """
        INSERT INTO eventos_riego (id, zona_id, duracion_segundos, volumen_ml, origen, fecha_hora, exitoso, motivo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """
        sql_actualizar_zona = """
        UPDATE zonas_cultivo SET ultimo_riego_timestamp = ? WHERE zona_id = ?;
        """
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(sql_evento, (
                    str(evento.id),
                    evento.zona_id,
                    evento.duracion_segundos,
                    evento.volumen_ml,
                    evento.origen,
                    evento.hora_inicio.isoformat(),
                    1 if evento.exitoso else 0,
                    evento.motivo
                ))
                conn.execute(sql_actualizar_zona, (evento.hora_inicio.isoformat(), evento.zona_id))
        finally:
            conn.close()

    def obtener_eventos_riego(self, zona_id: str, limite: int = 50) -> List[Dict[str, Any]]:
        """Recupera los últimos eventos de riego de una zona."""
        sql = "SELECT * FROM eventos_riego WHERE zona_id = ? ORDER BY fecha_hora DESC LIMIT ?;"
        conn = self._get_connection()
        try:
            rows = conn.execute(sql, (zona_id, limite)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def minutos_desde_ultimo_riego(self, zona_id: str) -> float:
        """Calcula el tiempo transcurrido en minutos desde el último riego registrado."""
        sql = "SELECT fecha_hora FROM eventos_riego WHERE zona_id = ? AND exitoso = 1 ORDER BY fecha_hora DESC LIMIT 1;"
        conn = self._get_connection()
        try:
            row = conn.execute(sql, (zona_id,)).fetchone()
            if not row:
                return 999999.0

            ultimo_dt = datetime.fromisoformat(row["fecha_hora"])
            if ultimo_dt.tzinfo is None:
                ultimo_dt = ultimo_dt.replace(tzinfo=timezone.utc)
            ahora = datetime.now(timezone.utc)
            minutos = (ahora - ultimo_dt).total_seconds() / 60.0
            return max(0.0, minutos)
        finally:
            conn.close()

    # --- AUDITORÍA DE DECISIONES DEL AGENTE ---

    def guardar_decision_auditoria(self, decision_info: Dict[str, Any]):
        """Persiste una propuesta de decisión del agente con sus fragmentos citados para auditoría."""
        sql = """
        INSERT INTO decisiones_auditoria (
            id, zona_id, fecha_hora, requiere_riego, duracion_segundos, volumen_ml,
            estrategia, motivo, fragmentos_citados, confianza
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        fragmentos_str = json.dumps(decision_info.get("fragmentos_citados", []))
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(sql, (
                    decision_info.get("id", str(uuid4())),
                    decision_info.get("zona_id", "DESCONOCIDA"),
                    decision_info.get("fecha_hora", datetime.now(timezone.utc).isoformat()),
                    1 if decision_info.get("requiere_riego", False) else 0,
                    decision_info.get("duracion_segundos", 0),
                    decision_info.get("volumen_ml", 0.0),
                    decision_info.get("estrategia", "PREDICTIVA"),
                    decision_info.get("motivo", ""),
                    fragmentos_str,
                    decision_info.get("confianza", 1.0)
                ))
        finally:
            conn.close()


# Alias formal requerido por la arquitectura POO (Restricción 1.1: RepositorioDatos)
RepositorioDatos = RepositorioOperativo


class RepositorioConocimiento:
    """Encapsula el acceso a la base de datos de conocimiento agronómico (conocimiento.db)."""

    def __init__(self, db_path: str, enable_wal: bool = True):
        self.db_path = db_path
        self.enable_wal = enable_wal
        DatabaseManager.init_conocimiento_db(db_path, enable_wal=enable_wal)

    def _get_connection(self) -> sqlite3.Connection:
        return DatabaseManager.get_connection(self.db_path, enable_wal=self.enable_wal)

    def guardar_documento_idempotente(self, titulo: str, url_o_fuente: str, contenido_texto: str) -> Tuple[str, bool]:
        """Ingesta idempotente de un documento agronómico."""
        hash_calc = hashlib.sha256(contenido_texto.encode("utf-8")).hexdigest()
        conn = self._get_connection()
        try:
            row = conn.execute("SELECT id, hash_contenido FROM documento_fuente WHERE url_o_fuente = ?;", (url_o_fuente,)).fetchone()
            if row:
                doc_id = row["id"]
                if row["hash_contenido"] == hash_calc:
                    return doc_id, False
                else:
                    with conn:
                        conn.execute("DELETE FROM documento_fuente WHERE id = ?;", (doc_id,))
                        conn.execute(
                            "INSERT INTO documento_fuente (id, titulo, url_o_fuente, hash_contenido, fecha_ingesta) VALUES (?, ?, ?, ?, ?);",
                            (doc_id, titulo, url_o_fuente, hash_calc, datetime.now(timezone.utc).isoformat())
                        )
                    return doc_id, True

            doc_id = str(uuid4())
            with conn:
                conn.execute(
                    "INSERT INTO documento_fuente (id, titulo, url_o_fuente, hash_contenido, fecha_ingesta) VALUES (?, ?, ?, ?, ?);",
                    (doc_id, titulo, url_o_fuente, hash_calc, datetime.now(timezone.utc).isoformat())
                )
            return doc_id, True
        finally:
            conn.close()

    def guardar_fragmentos_batch(self, documento_id: str, fragmentos: List[Dict[str, Any]]):
        """Guarda un conjunto de fragmentos de texto asociados a un documento."""
        sql = """
        INSERT INTO fragmento (id, documento_id, contenido, orden, meta_json)
        VALUES (?, ?, ?, ?, ?);
        """
        datos = [
            (
                f.get("id", str(uuid4())),
                documento_id,
                f["contenido"],
                f["orden"],
                json.dumps(f.get("meta", {}))
            )
            for f in fragmentos
        ]
        conn = self._get_connection()
        try:
            with conn:
                conn.executemany(sql, datos)
        finally:
            conn.close()

    def guardar_embedding(self, fragmento_id: str, modelo: str, vector: List[float]):
        """Almacena el vector embedding de un fragmento como BLOB binario."""
        import struct
        blob = struct.pack(f"{len(vector)}f", *vector)
        sql = """
        INSERT INTO embedding (id, fragmento_id, modelo, dimension, vector_blob)
        VALUES (?, ?, ?, ?, ?);
        """
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(sql, (str(uuid4()), fragmento_id, modelo, len(vector), blob))
        finally:
            conn.close()

    def guardar_embeddings_batch(self, fragmentos: List[Dict[str, Any]], vectores: List[List[float]], modelo: str):
        """Almacena en lote todos los vectores embedding en una única transacción SQLite."""
        import struct
        sql = """
        INSERT INTO embedding (id, fragmento_id, modelo, dimension, vector_blob)
        VALUES (?, ?, ?, ?, ?);
        """
        datos = [
            (
                str(uuid4()),
                frag["id"],
                modelo,
                len(vec),
                struct.pack(f"{len(vec)}f", *vec),
            )
            for frag, vec in zip(fragmentos, vectores)
        ]
        conn = self._get_connection()
        try:
            with conn:
                conn.executemany(sql, datos)
        finally:
            conn.close()

    def obtener_todos_los_fragmentos(self) -> List[Dict[str, Any]]:
        """Recupera todos los fragmentos con su metadata y contenido para el buscador RAG."""
        sql = """
        SELECT f.id, f.documento_id, f.contenido, f.orden, f.meta_json, d.titulo, d.url_o_fuente
        FROM fragmento f
        JOIN documento_fuente d ON f.documento_id = d.id
        ORDER BY d.titulo ASC, f.orden ASC;
        """
        conn = self._get_connection()
        try:
            rows = conn.execute(sql).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
