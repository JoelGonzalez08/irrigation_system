"""Pruebas unitarias de la Capa de Persistencia Dual y Buffer de Contingencia."""
import os
import tempfile
import pytest
from datetime import datetime, timezone, timedelta

from core.models import EventoRiego, LecturaSensor, ZonaCultivo
from infrastructure.persistence import (
    DatabaseManager,
    LocalBuffer,
    RepositorioConocimiento,
    RepositorioOperativo,
)


@pytest.fixture
def temp_db_paths():
    """Crea rutas temporales limpias para las pruebas de bases de datos."""
    temp_dir = tempfile.mkdtemp()
    op_path = os.path.join(temp_dir, "test_operativa.db")
    con_path = os.path.join(temp_dir, "test_conocimiento.db")
    yield op_path, con_path
    # Limpieza
    for p in (op_path, con_path):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass


def test_repositorio_operativo_zonas(temp_db_paths):
    """Verifica el almacenamiento y recuperación de zonas con parámetros de la Tabla 6."""
    op_path, _ = temp_db_paths
    repo = RepositorioOperativo(op_path)

    zona = ZonaCultivo(
        nombre_zona="Zona Lechugas Hidropónicas",
        especie="Lactuca sativa",
        humedad_critica_hc=42.0,
        banda_optima_hmin=65.0,
        banda_optima_hmax=80.0,
        duracion_min_tmin=6,
        duracion_max_tmax=28,
        intervalo_min_delta_minutos=12.0,
        caudal_bomba_q_ml_s=22.5,
        coeficiente_kc=1.05
    )

    repo.guardar_o_actualizar_zona(zona)

    recuperada = repo.obtener_zona(zona.zona_id)
    assert recuperada is not None
    assert recuperada.nombre_zona == "Zona Lechugas Hidropónicas"
    assert recuperada.hc == 42.0
    assert recuperada.h_min == 65.0
    assert recuperada.h_max == 80.0
    assert recuperada.t_min == 6
    assert recuperada.t_max == 28
    assert recuperada.delta_min_minutos == 12.0
    assert recuperada.q_ml_s == 22.5
    assert recuperada.kc == 1.05

    lista = repo.listar_zonas()
    assert len(lista) == 1


def test_repositorio_operativo_lecturas_y_filtros(temp_db_paths):
    """Verifica inserción individual, batch, y filtrado temporal de lecturas."""
    op_path, _ = temp_db_paths
    repo = RepositorioOperativo(op_path)

    ahora = datetime.now(timezone.utc)
    l1 = LecturaSensor(sensor_id="SOIL-01", tipo_variable="humedad_suelo", valor=55.0, unidad_medida="%", fecha_hora=ahora - timedelta(minutes=10))
    l2 = LecturaSensor(sensor_id="SOIL-01", tipo_variable="humedad_suelo", valor=50.0, unidad_medida="%", fecha_hora=ahora - timedelta(minutes=5))
    l3 = LecturaSensor(sensor_id="SOIL-01", tipo_variable="humedad_suelo", valor=45.0, unidad_medida="%", fecha_hora=ahora)

    # Inserción individual y batch
    repo.guardar_lectura(l1, zona_id="ZONA-01")
    repo.guardar_lecturas_batch([l2, l3], zona_id="ZONA-01")

    # Lectura inválida no debe persistirse
    l_invalida = LecturaSensor(sensor_id="SOIL-01", tipo_variable="humedad_suelo", valor=-20.0, unidad_medida="%")
    repo.guardar_lectura(l_invalida, zona_id="ZONA-01")

    historico = repo.obtener_historico("SOIL-01", limite=10)
    assert len(historico) == 3
    assert historico[0]["valor"] == 55.0
    assert historico[-1]["valor"] == 45.0

    # Histórico por zona
    historico_zona = repo.obtener_historico_zona("ZONA-01", tipo_variable="humedad_suelo")
    assert len(historico_zona) == 3


def test_repositorio_operativo_eventos_y_minutos_ultimo_riego(temp_db_paths):
    """Verifica el cálculo de minutos transcurridos desde el último riego (Sección 8.3)."""
    op_path, _ = temp_db_paths
    repo = RepositorioOperativo(op_path)

    zona_id = "ZONA-ALBAHACA-01"
    # Sin riegos previos
    assert repo.minutos_desde_ultimo_riego(zona_id) > 1000.0

    # Registrar evento de hace 20 minutos
    tiempo_hace_20m = datetime.now(timezone.utc) - timedelta(minutes=20)
    evento = EventoRiego(
        zona_id=zona_id,
        duracion_segundos=15,
        volumen_ml=300.0,
        origen="AUTO_UMBRAL",
        hora_inicio=tiempo_hace_20m,
        exitoso=True
    )
    repo.guardar_evento(evento)

    minutos = repo.minutos_desde_ultimo_riego(zona_id)
    # Debe ser aproximadamente 20 minutos (margen de tolerancia 1 min)
    assert 19.0 <= minutos <= 21.0

    # Auditoría de decisiones
    repo.guardar_decision_auditoria({
        "zona_id": zona_id,
        "requiere_riego": True,
        "duracion_segundos": 15,
        "volumen_ml": 300.0,
        "estrategia": "PREDICTIVA_RAG",
        "motivo": "Anticipación según FAO-56",
        "fragmentos_citados": ["frag-01", "frag-02"],
        "confianza": 0.95
    })


def test_repositorio_conocimiento_idempotencia_y_embeddings(temp_db_paths):
    """Verifica la ingesta idempotente y el almacenamiento de fragmentos con embeddings."""
    _, con_path = temp_db_paths
    repo = RepositorioConocimiento(con_path)

    url_fuente = "https://www.fao.org/4/x0490s/x0490s00.htm"
    contenido = "El método Penman-Monteith de la FAO requiere variables térmicas, lumínicas y de viento."

    # 1. Ingesta inicial -> debe reportar modificación (True)
    doc_id, modificado = repo.guardar_documento_idempotente(
        titulo="FAO-56 Evapotranspiración",
        url_o_fuente=url_fuente,
        contenido_texto=contenido
    )
    assert modificado is True

    # 2. Ingesta repetida idéntica -> no debe reportar modificación (False)
    _, modificado_repetido = repo.guardar_documento_idempotente(
        titulo="FAO-56 Evapotranspiración",
        url_o_fuente=url_fuente,
        contenido_texto=contenido
    )
    assert modificado_repetido is False

    # 3. Guardar fragmento y vector embedding
    repo.guardar_fragmentos_batch(doc_id, [
        {"id": "frag-test-01", "contenido": contenido, "orden": 0, "meta": {"capitulo": 3}}
    ])
    repo.guardar_embedding("frag-test-01", modelo="BGE-M3", vector=[0.12, 0.45, -0.32, 0.88])

    fragmentos = repo.obtener_todos_los_fragmentos()
    assert len(fragmentos) == 1
    assert fragmentos[0]["id"] == "frag-test-01"
    assert fragmentos[0]["titulo"] == "FAO-56 Evapotranspiración"


def test_local_buffer_contingencia_y_flush(temp_db_paths):
    """Verifica que el LocalBuffer retenga lecturas/eventos y los vacíe al recuperar SQLite."""
    op_path, _ = temp_db_paths
    repo = RepositorioOperativo(op_path)
    buffer = LocalBuffer(capacidad_maxima=100)

    # Encolar 3 lecturas y 1 evento en el buffer
    for i in range(3):
        lec = LecturaSensor(sensor_id=f"S-{i}", tipo_variable="humedad_suelo", valor=40.0 + i, unidad_medida="%")
        buffer.encolar_lectura(lec, zona_id="ZONA-TEST")

    ev = EventoRiego(zona_id="ZONA-TEST", duracion_segundos=10, volumen_ml=250.0, origen="MANUAL")
    buffer.encolar_evento(ev)

    assert buffer.total_elementos == 4

    # Ejecutar flush hacia el repositorio operativo
    n_lecturas, n_eventos = buffer.flush(repo)
    assert n_lecturas == 3
    assert n_eventos == 1
    assert buffer.total_elementos == 0

    # Comprobar que efectivamente existen en la base de datos
    historico = repo.obtener_historico_zona("ZONA-TEST")
    assert len(historico) == 3
