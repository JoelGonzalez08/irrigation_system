"""Pruebas unitarias para AnalisisHistorico y ModeloTasaSecado (Fase 3)."""
import os
import tempfile
from datetime import datetime, timezone, timedelta
import numpy as np
import pandas as pd
import pytest

from core.models import EventoRiego, LecturaSensor, ZonaCultivo
from core.services import AnalisisHistorico
from infrastructure.persistence import RepositorioOperativo
from intelligence import ModeloTasaSecado


@pytest.fixture
def repo_con_datos_historicos():
    """Genera un repositorio temporal con 24 horas de datos sintéticos de desecación."""
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_analisis.db")
    repo = RepositorioOperativo(db_path)

    zona = ZonaCultivo(
        zona_id="ZONA-TOMATE-01",
        nombre_zona="Tomate Parcela 1",
        especie="Solanum lycopersicum",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0
    )
    repo.guardar_o_actualizar_zona(zona)

    # Generar lecturas cada 10 minutos durante 24 horas (144 puntos)
    t_base = datetime.now(timezone.utc) - timedelta(hours=24)
    hum_actual = 70.0
    lecturas = []

    for i in range(144):
        t_punto = t_base + timedelta(minutes=i * 10)
        # Secado gradual: 0.15% por cada 10 min
        hum_actual = max(35.0, hum_actual - 0.15)
        lecturas.append(LecturaSensor(
            sensor_id="SOIL-01",
            tipo_variable="humedad_suelo",
            valor=round(hum_actual, 2),
            unidad_medida="%",
            fecha_hora=t_punto
        ))
        lecturas.append(LecturaSensor(
            sensor_id="TEMP-01",
            tipo_variable="temperatura",
            valor=round(24.0 + 4.0 * np.sin(i / 10.0), 2),
            unidad_medida="°C",
            fecha_hora=t_punto
        ))
        lecturas.append(LecturaSensor(
            sensor_id="LUZ-01",
            tipo_variable="luminosidad",
            valor=round(max(0.1, np.sin(i / 10.0)), 2),
            unidad_medida="relativa",
            fecha_hora=t_punto
        ))

    repo.guardar_lecturas_batch(lecturas, zona_id="ZONA-TOMATE-01")

    # Insertar un evento de riego a las 12 horas
    t_riego = t_base + timedelta(hours=12)
    ev = EventoRiego(
        zona_id="ZONA-TOMATE-01",
        duracion_segundos=15,
        volumen_ml=300.0,
        origen="AUTO_PREDICTIVO",
        hora_inicio=t_riego
    )
    repo.guardar_evento(ev)

    yield repo, zona
    # Limpieza
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except Exception:
            pass


def test_analisis_historico_remuestreo_y_exclusion(repo_con_datos_historicos):
    """Verifica que el remuestreo a 10 min y el filtrado de perturbaciones funcionen."""
    repo, zona = repo_con_datos_historicos
    analisis = AnalisisHistorico(repo)

    # DataFrame completo remuestreado
    df = analisis.preparar_series_remuestreadas(zona.zona_id, freq="10min", ventana_exclusion_riego_min=30)
    assert not df.empty
    assert "humedad_suelo" in df.columns
    assert "temperatura" in df.columns
    assert "luminosidad" in df.columns

    # Tasa de desecación reciente (debe ser positiva: se está perdiendo agua)
    r_hat = analisis.calcular_tasa_desecacion_actual(zona.zona_id, ventana_horas=3.0)
    assert r_hat is not None
    assert r_hat > 0.05  # Tasa real alrededor de 0.9 %/hora

    # Indicador formal E (Ecuación 5)
    e = analisis.calcular_indicador_estabilidad(zona)
    assert 0.0 <= e <= 100.0


def test_analisis_historico_preparar_dataset(repo_con_datos_historicos):
    """Verifica la generación de features y variable objetivo para el modelo numérico."""
    repo, zona = repo_con_datos_historicos
    analisis = AnalisisHistorico(repo)

    dataset = analisis.preparar_dataset_modelo_numerico(zona.zona_id)
    assert not dataset.empty
    assert "humedad_suelo" in dataset.columns
    assert "temperatura" in dataset.columns
    assert "luminosidad" in dataset.columns
    assert "hora_del_dia" in dataset.columns
    assert "minutos_desde_ultimo_riego" in dataset.columns
    assert "caida_humedad_1h" in dataset.columns
    assert (dataset["caida_humedad_1h"] >= 0.0).all()


def test_modelo_tasa_secado_cold_start_y_entrenamiento(repo_con_datos_historicos):
    """Verifica la estimación en cold start, el entrenamiento con Gradient Boosting y la Ecuación 3."""
    repo, zona = repo_con_datos_historicos
    analisis = AnalisisHistorico(repo)
    dataset = analisis.preparar_dataset_modelo_numerico(zona.zona_id)

    modelo = ModeloTasaSecado(model_file_path=None)

    # 1. Antes de entrenar (Cold start) -> debe usar heurística física
    assert modelo.entrenado is False
    tasa_cold = modelo.predecir_tasa(
        humedad_suelo=55.0,
        temperatura=28.0,
        luminosidad=0.8,
        hora_del_dia=14.0,
        minutos_desde_ultimo_riego=120.0
    )
    assert tasa_cold > 0.1

    # 2. Entrenar con el dataset sintético
    metricas = modelo.entrenar(dataset, ratio_train=0.8)
    assert modelo.entrenado is True
    assert "mse" in metricas
    assert "r2" in metricas

    # 3. Predicción con modelo entrenado
    tasa_pred = modelo.predecir_tasa(
        humedad_suelo=50.0,
        temperatura=26.0,
        luminosidad=0.5,
        hora_del_dia=12.0,
        minutos_desde_ultimo_riego=90.0
    )
    assert tasa_pred > 0.0

    # 4. Ecuación (3): Cálculo de tumbral
    # Ha = 50%, Hc = 40%, r_pred ~ 0.9 %/h -> tumbral ~ ((50-40)/0.9)*60 = ~666 min
    tumbral = modelo.predecir_tiempo_al_umbral(
        humedad_actual=50.0,
        humedad_critica_hc=40.0,
        temperatura=26.0,
        luminosidad=0.5,
        hora_del_dia=12.0,
        minutos_desde_ultimo_riego=90.0
    )
    assert tumbral is not None
    assert tumbral > 0.0

    # 5. Regla del informe: si ya está en umbral o por debajo (Ha <= Hc) -> 0.0
    tumbral_critico = modelo.predecir_tiempo_al_umbral(
        humedad_actual=38.0,
        humedad_critica_hc=40.0,
        temperatura=26.0,
        luminosidad=0.5,
        hora_del_dia=12.0,
        minutos_desde_ultimo_riego=90.0
    )
    assert tumbral_critico == 0.0
