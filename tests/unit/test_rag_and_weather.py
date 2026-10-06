"""Pruebas unitarias para el motor RAG, Chunking, Embeddings y Cliente Open-Meteo (Fase 5)."""
import os
import tempfile
import pytest

from infrastructure.persistence import RepositorioConocimiento
from intelligence import (
    EmbeddingService,
    OpenMeteoClient,
    RAGEngine,
    fragmentar_texto,
)


def test_chunking_algoritmo():
    """Verifica que el algoritmo divida en fragmentos <= 1200 chars con solape."""
    # 1. Texto corto
    texto_corto = "La FAO recomienda optimizar el riego en cultivos protegidos."
    chunks_cortos = fragmentar_texto(texto_corto, max_chars=1200, overlap_chars=150)
    assert len(chunks_cortos) == 1
    assert chunks_cortos[0]["contenido"] == texto_corto

    # 2. Texto largo (más de 2500 caracteres)
    parrafo = "El coeficiente de cultivo Kc describe la transpiración vegetal. " * 30
    chunks_largos = fragmentar_texto(parrafo, max_chars=500, overlap_chars=100)
    assert len(chunks_largos) > 1
    for c in chunks_largos:
        assert len(c["contenido"]) <= 500
        assert "orden" in c
        assert "id" in c


def test_embedding_service_y_similitud():
    """Verifica la generación de vectores, normalización y similitud coseno."""
    service = EmbeddingService(dimension=128)

    # Vectorización
    v1 = service.vectorizar_texto("Evapotranspiración de referencia según FAO-56")
    v2 = service.vectorizar_texto("Evapotranspiración de referencia según FAO-56")
    v3 = service.vectorizar_texto("Motor diésel de combustión interna para tractores")

    assert len(v1) == 128
    # Mismo texto -> similitud 1.0
    sim_identica = service.similitud_coseno(v1, v2)
    assert 0.99 <= sim_identica <= 1.01

    # Textos diferentes
    sim_diferente = service.similitud_coseno(v1, v3)
    assert sim_diferente < sim_identica

    # Serialización y deserialización a BLOB
    blob = service.vector_a_blob(v1)
    v_recuperado = service.blob_a_vector(blob)
    assert len(v_recuperado) == 128
    assert abs(v1[0] - v_recuperado[0]) < 1e-5


def test_rag_engine_corpus_e_ingesta_idempotente():
    """Verifica la indexación del corpus agronómico predeterminado y la búsqueda vectorial (Sección 11.3)."""
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_conocimiento.db")
    repo = RepositorioConocimiento(db_path)
    engine = RAGEngine(repo, top_k=4, umbral_similitud=0.35)

    # 1. Cargar corpus predeterminado de markdown (FAO-56, guías de sensores y especies)
    n_cargados = engine.cargar_corpus_predeterminado()
    assert n_cargados >= 4  # Al menos los 4 documentos creados

    # 2. Idempotencia: recargar el mismo corpus no debe generar duplicados
    n_recargados = engine.cargar_corpus_predeterminado()
    assert n_recargados == 0

    # 3. Búsqueda vectorial RAG
    query = "coeficiente de cultivo Kc para tomate en media estación"
    resultados = engine.buscar_conocimiento(query, top_k=4)
    assert len(resultados) > 0
    assert len(resultados) <= 4

    # Verificar que todos cumplan el umbral mínimo de 0.35 (Sección 11.3)
    for res in resultados:
        assert res["similitud"] >= 0.35
        assert "contenido" in res
        assert "titulo" in res
        assert "fragmento_id" in res

    # 4. Formateo de contexto para el prompt con IDs de fragmentos
    contexto_str, ids_recuperados = engine.recuperar_contexto_formateado(query)
    assert len(ids_recuperados) > 0
    assert "Fragmento 1" in contexto_str

    # Limpieza
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except Exception:
            pass


def test_open_meteo_client_fallback_y_estructura():
    """Verifica que el cliente Open-Meteo retorne la estructura requerida (Sección 12)."""
    client = OpenMeteoClient(timeout_seconds=2.0)

    # Consulta (utilizará internet si está disponible o fallback seguro si no)
    datos = client.consultar_pronostico_en_vivo()
    assert "origen" in datos
    assert "et0_dia_mm" in datos
    assert "et0_proximas_6h_mm" in datos
    assert "probabilidad_lluvia_max_pct" in datos
    assert "temperatura_ext_c" in datos

    # Verificación de rangos razonables
    assert datos["et0_dia_mm"] >= 0.0
    assert 0.0 <= datos["probabilidad_lluvia_max_pct"] <= 100.0
