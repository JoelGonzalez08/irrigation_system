"""Pruebas unitarias para el Servicio MLOps y Reentrenamiento Continuo (Fase D).
Valida:
1. Rechazo ordenado ante datos históricos insuficientes.
2. Reentrenamiento exitoso con datos de campo y promoción con R2 >= umbral.
3. Hot-Reload en memoria en ModeloTasaSecado sin reiniciar procesos.
4. Rechazo de modelos candidatos con métricas degradadas.
5. Ciclo de vida del hilo de fondo (start/stop seguro).
"""
import math
import os
from datetime import datetime, timedelta, timezone
import pytest

from core.models import EventoRiego, LecturaSensor, ZonaCultivo
from core.services import MLOpsWorker
from infrastructure.persistence import RepositorioOperativo
from intelligence.drying_rate_model import ModeloTasaSecado


@pytest.fixture
def mlops_env_setup(tmp_path):
    """Configura el entorno de prueba para MLOps con base de datos temporal."""
    db_file = str(tmp_path / "operativa_mlops_test.db")
    model_file = str(tmp_path / "drying_model_mlops.joblib")
    repo = RepositorioOperativo(db_file)

    zona = ZonaCultivo(
        zona_id="ZONA-MLOPS",
        nombre_zona="Invernadero Ají Experimental",
        especie="Capsicum spp.",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        caudal_bomba_q_ml_s=25.0,
    )
    repo.guardar_o_actualizar_zona(zona)
    return repo, zona, model_file


def sembrar_telemetria_secado_diurno(repo: RepositorioOperativo, zona_id: str, horas: int = 72):
    """Genera una serie agroclimática realista con secado diurno continuo para entrenamiento (3 días completos)."""
    t_base = datetime(2026, 10, 1, 6, 0, tzinfo=timezone.utc)
    pasos = int(horas * 6)  # Pasos de 10 min (432 pasos para 72 horas)
    lecturas = []
    hum_actual = 72.0

    for i in range(pasos):
        t = t_base + timedelta(minutes=i * 10)
        hora = t.hour + t.minute / 60.0

        # Temperatura y radiación solar continua
        temp = 27.0 + 5.0 * math.sin((hora - 8.0) * math.pi / 12.0)
        if 6.0 <= hora <= 18.0:
            luz = max(0.0, math.sin((hora - 6.0) * math.pi / 12.0)) * 850.0 + 50.0
        else:
            luz = 20.0

        # Pérdida de humedad por dinámica física
        factor_luz = luz / 900.0
        factor_temp = max(0.0, (temp - 22.0) / 10.0)
        tasa_secado_hora = 0.5 + (1.3 * factor_luz) + (0.4 * factor_temp)

        hum_actual = max(38.0, hum_actual - tasa_secado_hora * (10.0 / 60.0))

        if hum_actual <= 52.0:
            hum_actual = 74.0
            repo.guardar_evento(
                EventoRiego(
                    zona_id=zona_id,
                    duracion_segundos=15,
                    volumen_ml=375.0,
                    origen="AUTO_TEST",
                    hora_inicio=t,
                )
            )

        lecturas.append(
            LecturaSensor(
                sensor_id="hum_soil",
                tipo_variable="humedad_suelo",
                valor=round(hum_actual, 2),
                unidad_medida="%",
                fecha_hora=t,
            )
        )
        lecturas.append(
            LecturaSensor(
                sensor_id="temp_amb",
                tipo_variable="temperatura",
                valor=round(temp, 2),
                unidad_medida="°C",
                fecha_hora=t,
            )
        )
        lecturas.append(
            LecturaSensor(
                sensor_id="lux_amb",
                tipo_variable="luminosidad",
                valor=round(luz, 1),
                unidad_medida="lux",
                fecha_hora=t,
            )
        )

    repo.guardar_lecturas_batch(lecturas, zona_id=zona_id)


def test_mlops_worker_datos_insuficientes(mlops_env_setup):
    """Valida que ante muestras insuficientes el worker no intente entrenar."""
    repo, zona, model_file = mlops_env_setup

    worker = MLOpsWorker(
        repositorio=repo,
        model_path=model_file,
        min_muestras_requeridas=30,
    )

    resultado = worker.ejecutar_ciclo_reentrenamiento(zona.zona_id)
    assert resultado["reentrenado"] is False
    assert resultado["promovido"] is False
    assert "insuficientes" in resultado["motivo"].lower()


def test_mlops_worker_reentrenamiento_y_promocion(mlops_env_setup):
    """Valida el ciclo de reentrenamiento, convergencia y promoción de modelo."""
    repo, zona, model_file = mlops_env_setup

    # Sembrar 48 horas de telemetría (~288 pasos de 10 min)
    sembrar_telemetria_secado_diurno(repo, zona.zona_id, horas=72)

    worker = MLOpsWorker(
        repositorio=repo,
        model_path=model_file,
        min_muestras_requeridas=30,
        umbral_min_r2=0.70,
    )

    resultado = worker.ejecutar_ciclo_reentrenamiento(zona.zona_id)
    assert resultado["reentrenado"] is True, f"Fallo reentrenamiento: {resultado}"
    assert resultado["promovido"] is True, f"Fallo promocion: {resultado}"
    assert resultado["r2_candidato"] >= 0.70
    assert os.path.exists(model_file)


def test_mlops_worker_hot_reload_en_memoria(mlops_env_setup):
    """Valida que el modelo cargado en memoria se actualice en caliente ('hot-reload')."""
    repo, zona, model_file = mlops_env_setup
    sembrar_telemetria_secado_diurno(repo, zona.zona_id, horas=72)

    modelo_activo = ModeloTasaSecado(model_file_path=None)
    assert modelo_activo.entrenado is False

    worker = MLOpsWorker(
        repositorio=repo,
        modelo_en_memoria=modelo_activo,
        model_path=model_file,
        min_muestras_requeridas=30,
        umbral_min_r2=0.70,
    )

    resultado = worker.ejecutar_ciclo_reentrenamiento(zona.zona_id)
    assert resultado["promovido"] is True

    # El modelo en memoria debe haber sido actualizado automáticamente
    assert modelo_activo.entrenado is True
    assert modelo_activo.metricas_evaluacion["r2"] >= 0.70

    # Inferencia en caliente debe usar el nuevo modelo entrenado
    prediccion = modelo_activo.predecir_tasa(
        humedad_suelo=55.0,
        temperatura=28.0,
        luminosidad=600.0,
        hora_del_dia=14.0,
        minutos_desde_ultimo_riego=120.0,
    )
    assert prediccion > 0.0


def test_mlops_worker_rechazo_modelo_degradado(mlops_env_setup):
    """Valida que un modelo con métricas inferiores al umbral sea descartado."""
    repo, zona, model_file = mlops_env_setup
    sembrar_telemetria_secado_diurno(repo, zona.zona_id, horas=72)

    # Exigir un umbral irrealmente alto (R2 >= 0.999) para forzar rechazo
    worker = MLOpsWorker(
        repositorio=repo,
        model_path=model_file,
        min_muestras_requeridas=30,
        umbral_min_r2=0.999,
    )

    resultado = worker.ejecutar_ciclo_reentrenamiento(zona.zona_id)
    assert resultado["reentrenado"] is True
    assert resultado["promovido"] is False
    assert "no alcanza el umbral" in resultado["motivo"]
    # El archivo no debe haber sido guardado/promovido
    assert not os.path.exists(model_file)


def test_mlops_worker_start_stop_thread(mlops_env_setup):
    """Valida el inicio y detención segura del hilo demonio."""
    repo, zona, model_file = mlops_env_setup

    worker = MLOpsWorker(
        repositorio=repo,
        model_path=model_file,
        intervalo_chequeo_segundos=100.0,
    )
    worker.start()
    assert worker._running is True
    assert worker._thread is not None
    assert worker._thread.is_alive()

    worker.stop()
    assert worker._running is False
