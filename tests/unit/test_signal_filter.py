"""Pruebas unitarias para el Servicio de Filtrado Digital y Compensación Edafológica (Fase A).
Valida:
1. CompensadorTermico (deriva térmica con beta = 0.18 %/°C).
2. DetectorAnomaliasHampel (supresión de picos espurios y aceptación de saltos con bomba).
3. FiltroKalman1D (reducción de varianza de ruido gaussiano > 70% y dinámica rápida con riego).
4. FiltroEdafolico (pipeline integrado).
5. Integración con ControladorRiego y M2MBridge.
"""
import numpy as np
import pytest

from core.models import Actuador, LecturaSensor, ZonaCultivo
from core.services import (
    CompensadorTermico,
    DetectorAnomaliasHampel,
    FiltroEdafolico,
    FiltroKalman1D,
)
from core.state_machine import ControladorRiego, EstadoSistema
from core.strategies import EstrategiaUmbralFija
from infrastructure.communication import M2MBridge
from infrastructure.persistence import LocalBuffer, RepositorioOperativo


def test_compensador_termico_lineal():
    """Valida la corrección de la constante dieléctrica en función de la temperatura."""
    comp = CompensadorTermico(beta_coef=0.18, temp_referencia_c=25.0)

    # 1. A temperatura de referencia (25°C), no hay desviación
    assert comp.compensar(50.0, 25.0) == 50.0

    # 2. A 35°C (+10°C de delta), la lectura dieléctrica se sobreestima; la corrección resta 1.8%
    # H_comp = 50.0 - 0.18 * 10 = 48.2%
    assert comp.compensar(50.0, 35.0) == 48.2

    # 3. A 15°C (-10°C de delta), la lectura se subestima; la corrección suma 1.8%
    # H_comp = 50.0 - 0.18 * (-10) = 51.8%
    assert comp.compensar(50.0, 15.0) == 51.8

    # 4. Límites físicos [0.0, 100.0]
    assert comp.compensar(105.0, 25.0) == 100.0
    assert comp.compensar(-5.0, 25.0) == 0.0


def test_detector_hampel_outliers_y_saltos():
    """Valida la detección de picos espurios y la discriminación de pulsos reales de riego."""
    hampel = DetectorAnomaliasHampel(tamano_ventana=7, umbral_sigmas=3.0, salto_maximo=15.0)

    # Historial estable alrededor de 50%
    valores_estables = [50.0, 50.2, 49.8, 50.1, 49.9]
    for v in valores_estables:
        val_limpio, outlier = hampel.procesar(v, permitir_salto_positivo=False)
        assert outlier is False
        assert val_limpio == v

    # 1. Pico espurio brusco hacia arriba sin bomba activa (+25%) -> debe ser descartado
    val_limpio, outlier = hampel.procesar(75.0, permitir_salto_positivo=False)
    assert outlier is True
    assert 49.5 <= val_limpio <= 50.5  # Sustituido por la mediana

    # 2. Caída espuria brusca hacia abajo (-30%) -> descartada
    val_limpio, outlier = hampel.procesar(20.0, permitir_salto_positivo=False)
    assert outlier is True
    assert 49.5 <= val_limpio <= 50.5

    # 3. Pulso de hidratación legítimo con bomba activa (+14%) -> debe ser aceptado
    val_limpio, outlier = hampel.procesar(64.0, permitir_salto_positivo=True)
    assert outlier is False
    assert val_limpio == 64.0


def test_filtro_kalman_convergencia_y_reduccion_ruido():
    """Valida que el filtro de Kalman 1D reduzca la varianza del ruido del ADC > 70%."""
    np.random.seed(42)
    kalman = FiltroKalman1D(q_proceso=0.02, r_medicion=2.0)

    # Nivel real de humedad en desecación lenta
    n_muestras = 120
    t = np.linspace(0, 10, n_muestras)
    verdad_terreno = 65.0 - 0.5 * t  # Dinámica lenta de 65% a 60%

    # Medición contaminada con ruido blanco gaussiano (sigma = 1.8)
    ruido_adc = np.random.normal(0, 1.8, n_muestras)
    mediciones_crudas = verdad_terreno + ruido_adc

    estimaciones_kalman = []
    for med in mediciones_crudas:
        est = kalman.actualizar(float(med), delta_rapido_esperado=False)
        estimaciones_kalman.append(est)

    # Calcular varianzas del error respecto a la verdad de terreno (descartando primeras 10 muestras de arranque)
    error_crudo = mediciones_crudas[10:] - verdad_terreno[10:]
    error_kalman = np.array(estimaciones_kalman[10:]) - verdad_terreno[10:]

    var_cruda = np.var(error_crudo)
    var_kalman = np.var(error_kalman)

    reduccion_porcentual = (1.0 - (var_kalman / var_cruda)) * 100.0

    # Debe reducir la varianza del ruido en al menos un 70%
    assert reduccion_porcentual >= 70.0, f"Reducción lograda: {reduccion_porcentual:.1f}%"


def test_filtro_edafolico_pipeline_completo():
    """Valida el pipeline integrado (Hampel -> Compensador -> Kalman)."""
    filtro = FiltroEdafolico(
        beta_termico=0.18,
        temp_referencia=25.0,
        q_kalman=0.05,
        r_kalman=1.8,
        tamano_ventana_hampel=7,
    )

    # 1. Alimentar muestras iniciales estables a 25°C
    for _ in range(5):
        val, outlier = filtro.filtrar_lectura(humedad_raw=55.0, temperatura_c=25.0, bomba_activa=False)
        assert outlier is False

    # 2. Entrada con temperatura alta (35°C) y lectura aparente de 56.8%
    # Debido a la deriva (+1.8%), la humedad real es 55.0%
    val, outlier = filtro.filtrar_lectura(humedad_raw=56.8, temperatura_c=35.0, bomba_activa=False)
    assert outlier is False
    assert 54.0 <= val <= 56.0

    # 3. Entrada con pico espurio (+25% por EMI en el ADC)
    val, outlier = filtro.filtrar_lectura(humedad_raw=82.0, temperatura_c=25.0, bomba_activa=False)
    assert outlier is True
    # El valor filtrado no debe saltar bruscamente a 82%
    assert val < 60.0


def test_controlador_con_filtro_edafolico():
    """Valida que el ControladorRiego integre el filtrado digital ante perturbaciones espurias."""
    zona = ZonaCultivo(
        nombre_zona="Zona Test Filtrada",
        especie="Capsicum spp.",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=25,
        intervalo_min_delta_minutos=0.0,
        caudal_bomba_q_ml_s=25.0,
    )
    actuador = Actuador(limite_seguridad_segundos=15)
    estrategia = EstrategiaUmbralFija(umbral_minimo=40.0, duracion_segundos=5)

    filtro = FiltroEdafolico()
    controlador = ControladorRiego(
        zona_cultivo=zona,
        estrategia_inicial=estrategia,
        actuador=actuador,
        filtro_edafolico=filtro,
        habilitar_filtro=True,
    )
    controlador.iniciar_sistema()

    # Sembrar lecturas basales normales (50%)
    for _ in range(5):
        controlador.recibir_telemetria({"humedad_suelo": 50.0, "temperatura": 25.0})

    # Simular una caída espuria transitoria a 20.0% (pico de ruido electromagnético)
    telemetria_espuria = {"humedad_suelo": 20.0, "temperatura": 25.0}
    decision = controlador.recibir_telemetria(telemetria_espuria)

    # El filtro debió capturar el outlier
    assert telemetria_espuria["fue_outlier"] is True
    assert telemetria_espuria["humedad_suelo_filtrada"] >= 45.0
    # Por lo tanto, NO debe disparar un falso riego de emergencia
    assert decision.requiere_riego is False


def test_m2m_bridge_con_filtro_edafolico_e2e(tmp_path):
    """Valida que M2MBridge limpie los datos antes de guardarlos en SQLite."""
    db_file = str(tmp_path / "operativa_test.db")
    repo = RepositorioOperativo(db_file)
    buffer = LocalBuffer()

    zona = ZonaCultivo(
        zona_id="ZONA-FILTRO",
        nombre_zona="Zona Prueba",
        especie="Ocimum basilicum",
        humedad_critica_hc=40.0,
        duracion_min_tmin=5,
        duracion_max_tmax=20,
        intervalo_min_delta_minutos=0.0,
    )
    repo.guardar_o_actualizar_zona(zona)

    actuador = Actuador()
    controlador = ControladorRiego(zona_cultivo=zona, actuador=actuador)
    controlador.iniciar_sistema()

    filtro = FiltroEdafolico()
    bridge = M2MBridge(
        controlador=controlador,
        repositorio=repo,
        local_buffer=buffer,
        filtro_edafolico=filtro,
        habilitar_filtrado=True,
    )

    # 1. Enviar lecturas estables a 25°C
    for _ in range(5):
        lec = LecturaSensor(
            sensor_id="SOIL-01",
            tipo_variable="humedad_suelo",
            valor=52.0,
            unidad_medida="%",
        )
        bridge._handle_lectura_entrante(lec, zona_id="ZONA-FILTRO")

    # 2. Enviar outlier espurio a 15.0%
    lec_outlier = LecturaSensor(
        sensor_id="SOIL-01",
        tipo_variable="humedad_suelo",
        valor=15.0,
        unidad_medida="%",
    )
    bridge._handle_lectura_entrante(lec_outlier, zona_id="ZONA-FILTRO")

    # 3. Comprobar que en la base de datos SQLite se guardó el valor filtrado y no el pico espurio
    historico = repo.obtener_historico_zona("ZONA-FILTRO")
    ultima_lectura = historico[-1]
    assert ultima_lectura["valor"] > 45.0, f"Valor guardado: {ultima_lectura['valor']}"

    bridge.stop()
