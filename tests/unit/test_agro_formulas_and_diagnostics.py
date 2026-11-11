"""Pruebas unitarias exhaustivas para el catálogo de fórmulas (F01 a F34),
validación determinista, matriz de estados por etapa, contrato JSON para el LLM (diagnosticar)
y estrategia autónoma Nivel 2 conforme a 'Variables y fórmulas para riego IOT.md'.
"""
from datetime import datetime, timedelta, timezone
import os
import tempfile
import pytest

from core.models import AJI, ALBAHACA, PIMENTON, LecturaSensor, ZonaCultivo
from core.services import (
    ETAPAS,
    LAT_CARTAGENA,
    LUX_MAX_VEML,
    RANGOS_PLAUSIBLES,
    TEMP_PIMENTON,
    PerfilSustrato,
    adc_a_theta,
    ajustar_bomba,
    calidad_sonda_unica,
    coherencia_sondas,
    corregir_aht21,
    decidir_nivel2,
    diagnosticar,
    ejecutar_ciclo_principal,
    es_dia,
    es_kpa,
    es_valida,
    estado_suelo_relativo,
    estado_temp_pimenton,
    estimar_offset_t,
    et0_hargreaves,
    etc_cultivo,
    invocar_agente_nivel3,
    lectura_suelo_permitida,
    luminosidad_saturada,
    luz_valida,
    mediana_muestras_adc,
    obtener_etapa,
    pendiente_secado,
    procesar_ciclo,
    pulsos_con_arranque,
    ra_mj_m2_dia,
    ra_mm,
    respuesta_esperada_pct_100ml,
    tasa_esperada_pct_h,
    tasa_secado_media_pct_h,
    tasa_secado_pct_h,
    validar_propuesta_agente,
    volumen_pulso_ml,
    vpd_kpa,
    zona_desde_sustrato,
)
from core.state_machine import ControladorRiego
from core.strategies import ContextoEvaluacion, EstrategiaPredictiva, EstrategiaUmbralFijo
from infrastructure.persistence import RepositorioDatos


def test_tarea1_zonas_canonicas_y_formulas_base():
    """Verifica la parametrización de Zona 1 (Ají) y Zona 2 (Albahaca) en Suelo Franco-Arenoso (Sandy Loam, Saxton & Rawls 2006)
    con theta_FC=0.18 (-33 kPa), theta_WP=0.08 (-1500 kPa) y las fórmulas F03, F04, F05, F28, F29, F30.
    """
    # Zona 1: Ají (Capsicum spp.), Zr=0.20 m, p=0.30, theta_FC=18%, theta_WP=8%
    assert AJI.especie == "Capsicum"
    assert AJI.theta_fc == pytest.approx(0.18, abs=1e-4)
    assert AJI.theta_wp == pytest.approx(0.08, abs=1e-4)
    assert AJI.zr_m == 0.20
    assert AJI.p == 0.30
    assert AJI.ib_mm_h == pytest.approx(25.0, abs=1e-3)
    assert AJI.taw_mm == pytest.approx(20.0, abs=1e-3)
    assert AJI.raw_mm == pytest.approx(6.0, abs=1e-3)
    assert AJI.theta_umbral_pct == pytest.approx(15.0, abs=1e-3)
    assert AJI.dr_mm(15.0) == pytest.approx(6.0, abs=1e-3)

    # Volumen bruto en el umbral (Dr = RAW = 6 mm): 6 * 0.07 / 0.90 * 1000 = 466.67 mL -> 2 pulsos de 11.67 s
    v_aji = AJI.volumen_ml(AJI.raw_mm)
    pulsos_aji = AJI.pulsos_s(v_aji)
    assert v_aji == pytest.approx(466.67, abs=0.1)
    assert len(pulsos_aji) == 2
    assert pulsos_aji[0] == pytest.approx(11.67, abs=0.1)
    assert all(AJI.t_min <= p <= AJI.t_max for p in pulsos_aji)

    # Zona 2: Albahaca (Ocimum basilicum), Zr=0.15 m, p=0.25, theta_FC=18%, theta_WP=8%
    assert ALBAHACA.especie == "Ocimum"
    assert ALBAHACA.theta_fc == pytest.approx(0.18, abs=1e-4)
    assert ALBAHACA.theta_wp == pytest.approx(0.08, abs=1e-4)
    assert ALBAHACA.zr_m == 0.15
    assert ALBAHACA.p == 0.25
    assert ALBAHACA.taw_mm == pytest.approx(15.0, abs=1e-3)
    assert ALBAHACA.raw_mm == pytest.approx(3.75, abs=1e-3)
    assert ALBAHACA.theta_umbral_pct == pytest.approx(15.5, abs=1e-3)
    assert ALBAHACA.dr_mm(15.5) == pytest.approx(3.75, abs=1e-3)

    # Volumen bruto en el umbral para Albahaca (Dr = RAW = 3.75 mm): 3.75 * 0.07 / 0.90 * 1000 = 291.67 mL -> 2 pulsos
    v_alb = ALBAHACA.volumen_ml(ALBAHACA.raw_mm)
    pulsos_alb = ALBAHACA.pulsos_s(v_alb)
    assert v_alb == pytest.approx(291.67, abs=0.1)
    assert len(pulsos_alb) == 2
    assert all(ALBAHACA.t_min <= p <= ALBAHACA.t_max for p in pulsos_alb)

    # F30: Respuesta esperada por cada 100 mL (0.64% en ají y 0.86% en albahaca)
    assert respuesta_esperada_pct_100ml(AJI) == pytest.approx(0.6428, abs=0.01)
    assert respuesta_esperada_pct_100ml(ALBAHACA) == pytest.approx(0.8571, abs=0.01)


def test_tarea1_valores_referencia_octubre_24_cartagena():
    """Verifica con exactitud los valores de referencia de la Sección 3 para J=297 (24 de octubre)."""
    j = 297  # 24 de octubre
    tmax, tmin = 32.0, 25.0

    # F17: Ra = 34.14 MJ m^-2 d^-1 y Ra_mm = 13.93 mm/d (conversión obligatoria x 0.408)
    ra_mj = ra_mj_m2_dia(LAT_CARTAGENA, j)
    ra_lamina = ra_mm(LAT_CARTAGENA, j)
    assert ra_mj == pytest.approx(34.14, abs=0.05)
    assert ra_lamina == pytest.approx(13.93, abs=0.05)

    # F18: ET0 Hargreaves = 3.92 mm/d
    et0 = et0_hargreaves(tmax, tmin, ra_lamina, k_cubierta=1.0)
    assert et0 == pytest.approx(3.92, abs=0.03)

    # F20: ETc ají (mid, Kc=1.05) = 4.12 mm/d y albahaca (madurez, Kc=0.59) = 2.32 mm/d
    etc_aji = etc_cultivo(1.05, et0)
    etc_alb = etc_cultivo(0.59, et0)
    assert etc_aji == pytest.approx(4.12, abs=0.03)
    assert etc_alb == pytest.approx(2.32, abs=0.03)

    # F21: Tasa media ají = 0.0858 %/h y albahaca = 0.0643 %/h
    r_med_aji = tasa_secado_media_pct_h(etc_aji, AJI.zr_m)
    r_med_alb = tasa_secado_media_pct_h(etc_alb, ALBAHACA.zr_m)
    assert r_med_aji == pytest.approx(0.0858, abs=0.001)
    assert r_med_alb == pytest.approx(0.0643, abs=0.001)

    # F22: Tasa al mediodía en ají (~0.275 - 0.277 %/h)
    r_mediodia_aji = tasa_secado_pct_h(etc_aji, AJI.zr_m, 12.0, LAT_CARTAGENA, j)
    assert r_mediodia_aji == pytest.approx(0.276, abs=0.005)

    # F12: VPD con 28.5 °C y 75 % HR = 0.97 kPa
    vpd_ref = vpd_kpa(28.5, 75.0)
    assert vpd_ref == pytest.approx(0.97, abs=0.01)


def test_tarea2_filtros_validacion_determinista_y_anomalias_db():
    """Verifica esValida() en LecturaSensor y el guardado de anomalías en RepositorioDatos (Tarea 2 y Sección 5.4)."""
    # 1. ADC capacitivo: válido [800, 3800]
    lec_adc_ok = LecturaSensor(sensor_id="S1", valor=2100.0, unidad_medida="cuentas", tipo_variable="adc")
    assert lec_adc_ok.esValida()[0] is True

    lec_adc_bajo = LecturaSensor(sensor_id="S1", valor=650.0, unidad_medida="cuentas", tipo_variable="adc")
    assert lec_adc_bajo.esValida()[0] is False

    lec_adc_alto = LecturaSensor(sensor_id="S1", valor=3950.0, unidad_medida="cuentas", tipo_variable="adc")
    assert lec_adc_alto.esValida()[0] is False

    # 2. Tolerancia entre sondas (<=5% OK, 5-12% ADVERTENCIA, >12% INVALIDA)
    assert coherencia_sondas(30.0, 33.0) == "OK"
    assert coherencia_sondas(30.0, 38.0) == "ADVERTENCIA"
    assert coherencia_sondas(30.0, 44.0) == "INVALIDA"

    lec_divergente = LecturaSensor(
        sensor_id="S-PAR", valor=30.0, valor_sonda_2=45.0, unidad_medida="%", tipo_variable="humedad_suelo"
    )
    assert lec_divergente.esValida()[0] is False

    # 3. SHT31/41: Temperatura [-10, 60] °C (plausible [10, 50] °C) y HR [5, 100]%
    assert es_valida("temperatura_aire", 28.0) is True
    assert es_valida("temperatura_aire", 55.0) is False
    assert es_valida("temperatura_sht", -5.0) is True
    assert es_valida("temperatura_sht", 65.0) is False
    assert es_valida("humedad_aire", 4.0) is False
    assert es_valida("humedad_aire", 75.0) is True

    # 4. VEML7700 (C12, C13, C22): [0, 120000] lx y marca de saturación >= 120000 lx
    assert RANGOS_PLAUSIBLES["luminosidad"] == (0.0, 120000.0)
    lec_noche = LecturaSensor(sensor_id="LUX-1", valor=0.0, unidad_medida="lx", tipo_variable="luminosidad")
    assert lec_noche.esValida()[0] is True
    assert lec_noche.esta_saturada is False

    lec_sol_directo = LecturaSensor(sensor_id="LUX-1", valor=85000.0, unidad_medida="lx", tipo_variable="luminosidad")
    assert lec_sol_directo.esValida()[0] is True
    assert lec_sol_directo.esta_saturada is False
    assert luminosidad_saturada(85000.0) is False

    lec_sat = LecturaSensor(sensor_id="LUX-1", valor=120000.0, unidad_medida="lx", tipo_variable="luminosidad")
    valida_sat, nota_sat = lec_sat.esValida()
    assert valida_sat is True
    assert nota_sat == "SATURADA"
    assert lec_sat.esta_saturada is True
    assert luminosidad_saturada(120000.0) is True

    lec_lux_inv = LecturaSensor(sensor_id="LUX-1", valor=135000.0, unidad_medida="lx", tipo_variable="luminosidad")
    assert lec_lux_inv.esValida()[0] is False

    # 5. Verificar que RepositorioDatos descarta lecturas inválidas y las registra en anomalias_lectura
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_anomalias.db")
    repo = RepositorioDatos(db_path)
    repo.guardar_lectura(lec_adc_bajo, zona_id="ZONA-AJI-01")

    assert len(repo.obtener_historico_zona("ZONA-AJI-01")) == 0
    anomalias = repo.obtener_anomalias("ZONA-AJI-01")
    assert len(anomalias) == 1
    assert "fuera de rango válido" in anomalias[0]["motivo"]


def test_tareas_3_y_4_pipeline_y_contrato_json_llm_caso_ejemplo():
    """Verifica procesar_ciclo() y diagnosticar() con el caso exacto de la Sección 5 del documento:
    Ají en etapa MEDIA al mediodía (12:30) con 33.4 °C, 58 % HR, 34 500 lx y theta ~ 31.5 %.
    """
    etapa = ETAPAS[("Capsicum", "MEDIA")]
    avance = 1.0
    fecha = datetime(2026, 10, 24, 12, 30, tzinfo=timezone.utc)

    # Calibración lineal simple donde R=2000 -> 31.5%
    coef_cal = (-0.05, 131.5)
    r1, r2 = 2000.0, 2000.0  # theta1 = theta2 = 31.5%

    # Serie de 6 horas previas con secado lento (r_obs = 0.13 %/h vs esperado ~ 0.1945 %/h -> rho ~ 0.67 -> LENTA)
    serie_h = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    serie_theta = [32.28, 32.15, 32.02, 31.89, 31.76, 31.63, 31.50]

    res = procesar_ciclo(
        zona=AJI,
        kc=etapa.kc(avance),
        r1=r1,
        r2=r2,
        coef_cal=coef_cal,
        t_c=33.4,
        hr=58.0,
        lux=34500.0,
        tmax24=32.0,
        tmin24=25.0,
        fecha=fecha,
        min_desde_riego=120.0,
        serie_h=serie_h,
        serie_theta=serie_theta,
        k_cubierta=1.0,
    )
    j = fecha.timetuple().tm_yday
    h_fin = fecha.hour + (fecha.minute / 60.0)
    res["tasa_horaria_ventana"] = tasa_esperada_pct_h(res["etc"], AJI.zr_m, h_fin - 6.0, h_fin, j)

    paquete = diagnosticar(AJI, etapa, avance, res)

    assert paquete["especie"] == "Capsicum"
    assert paquete["etapa"] == "MEDIA"
    assert paquete["kc"] == 1.05
    assert paquete["estado_global"] == "MALO"
    assert set(paquete["factores_dominantes"]) == {"vpd", "temperatura"}
    assert paquete["estados"]["suelo"] == "MUY_BUENO"
    assert paquete["estados"]["vpd"] == "MALO"
    assert paquete["estados"]["temperatura"] == "ALERTA"
    assert paquete["estados"]["hr"] == "BUENO"
    assert paquete["estados"]["et0"] == "NORMAL"
    assert paquete["estados"]["t_umbral"] == "HOLGADO"
    assert paquete["estados"]["luz"] == "ADECUADA"
    assert paquete["estados"]["secado"] == "LENTA"
    assert "VPD_ALTO" in paquete["hallazgos"]
    assert "TEMPERATURA_ALERTA" in paquete["hallazgos"]
    assert paquete["decision_nivel2"] == "NO_REGAR"
    assert paquete["invoca_nivel3"] is False


def test_tarea4_compuerta_invoca_nivel3_positiva():
    """Verifica que invoca_nivel3 sea True únicamente cuando el suelo está BUENO,
    min_desde_riego >= Delta_min, theta < lim_muy_bueno y concurre anomalía o t_umbral próximo.
    """
    etapa = ETAPAS[("Capsicum", "MEDIA")]
    fecha = datetime(2026, 10, 24, 13, 0, tzinfo=timezone.utc)
    # Con coef_cal=(-0.05, 115.5) y R=2000 -> theta = 15.5% (estado BUENO en Ají franco-arenoso: 15.0 < 15.5 < 16.0)
    coef_cal = (-0.05, 115.5)

    res = procesar_ciclo(
        zona=AJI,
        kc=etapa.kc(1.0),
        r1=2000.0,
        r2=2000.0,
        coef_cal=coef_cal,
        t_c=34.0,   # ALERTA en MEDIA (>33°C) y VPD alto
        hr=50.0,
        lux=30000.0,
        tmax24=34.0,
        tmin24=25.0,
        fecha=fecha,
        min_desde_riego=45.0,  # >= 20 min
        r_hat=0.40,            # t_umbral = (15.5 - 15.0) / 0.40 = 1.25 h (INMINENTE)
    )
    paquete = diagnosticar(AJI, etapa, 1.0, res)

    assert paquete["estados"]["suelo"] == "BUENO"
    assert paquete["decision_nivel2"] == "NO_REGAR"
    assert paquete["invoca_nivel3"] is True


def test_tarea5_estrategia_umbral_fijo_autonoma_y_fraccionamiento():
    """Verifica que EstrategiaUmbralFijo opere autónomamente en Nivel 2 respetando:
    - Bloqueo determinista de saturación (theta > 40.0%)
    - Espera por infiltración (min_desde_riego < 20 min)
    - Fraccionamiento hidráulico [t_min, t_max] en el umbral de suelo franco-arenoso (15.0% ají, 15.5% albahaca)
    """
    estrategia_aji = EstrategiaUmbralFijo(zona=AJI)

    # 1. Bloqueo determinista por saturación (theta = 42.0% > 40.0%)
    dec_sat = estrategia_aji.evaluar(ContextoEvaluacion(humedad_suelo=42.0, min_desde_riego=60.0))
    assert dec_sat.requiere_riego is False
    assert dec_sat.codigo_decision == "BLOQUEO_SATURACION"

    # 2. Espera por infiltración (theta = 14.5% <= 15.0%, pero min_desde_riego = 10 min < 20 min)
    dec_esp = estrategia_aji.evaluar(ContextoEvaluacion(humedad_suelo=14.5, min_desde_riego=10.0))
    assert dec_esp.requiere_riego is False
    assert dec_esp.codigo_decision == "ESPERAR_INFILTRACION"

    # 3. Activación en el umbral (theta = 15.0%, min_desde_riego = 25 min >= 20 min)
    dec_regar = estrategia_aji.evaluar(ContextoEvaluacion(humedad_suelo=15.0, min_desde_riego=25.0))
    assert dec_regar.requiere_riego is True
    assert dec_regar.codigo_decision == "REGAR"
    assert AJI.t_min <= dec_regar.duracion_segundos <= AJI.t_max
    assert len(dec_regar.pulsos_fraccionados_s) == 2
    assert dec_regar.volumen_total_reposicion_ml == pytest.approx(466.67, abs=0.1)


def test_perfil_sustrato_adaptativo():
    """Verifica el recálculo automático de umbrales con PerfilSustrato (sustrato.py)."""
    perfil = PerfilSustrato(
        nombre="turba:cascarilla",
        mezcla="70:30 v/v",
        altura_m=0.20,
        theta_fc_pct=48.0,
        theta_wp_pct=18.0,
        porosidad_total_pct=80.0,
        theta_estres_pct=38.0,
    )
    zona_adaptada = zona_desde_sustrato(AJI, perfil)

    assert zona_adaptada.theta_umbral_pct == pytest.approx(38.0, abs=0.01)
    assert zona_adaptada.taw_mm == pytest.approx(60.0, abs=0.01)
    assert zona_adaptada.raw_mm == pytest.approx(20.0, abs=0.01)
    assert zona_adaptada.theta_sat_pct == pytest.approx(70.0, abs=0.01)
    assert estado_suelo_relativo(zona_adaptada, 72.0) == "MUY_MALO_SATURACION"
    assert estado_suelo_relativo(zona_adaptada, 45.0) == "MUY_BUENO"
    assert estado_suelo_relativo(zona_adaptada, 39.0) == "BUENO"
    assert estado_suelo_relativo(zona_adaptada, 37.5) == "ESTANDAR_UMBRAL"


def test_hardware_mitigaciones_c01_a_c26():
    """Verifica todas las mitigaciones físicas de hardware (hardware.py y cambios C01 a C26)."""
    # 1. Alias PIMENTON = AJI (C05, C22)
    assert PIMENTON is AJI
    assert PIMENTON.especie == "Capsicum"

    # 2. Autocalentamiento AHT21 junto al ENS160 (C03, C11)
    offset = estimar_offset_t([31.5, 31.8, 32.0, 31.7, 31.6], [28.5, 28.8, 29.0, 28.7, 28.6])
    assert offset == pytest.approx(3.0, abs=1e-3)

    t_real, hr_real, vpd_real = corregir_aht21(t_leida=33.0, hr_leida=50.0, offset_t=3.0)
    assert t_real == pytest.approx(30.0, abs=1e-3)
    # Conservar presión de vapor real ea hace que HR real sea mayor que HR leída cuando T_real < T_leída
    assert hr_real > 50.0
    assert vpd_real == pytest.approx(es_kpa(30.0) * (1.0 - hr_real / 100.0), abs=1e-3)

    # 3. VEML7700 y bandas térmicas día/noche de Pimentón (C12, C13, C18)
    assert luz_valida(120000.0) is True
    assert luz_valida(120001.0) is False
    assert es_dia(150.0) is True
    assert es_dia(20.0) is False

    # De día (>=100 lx): óptima [18, 27], cálida (27, 32], alerta (32, 35], crítica >35
    assert estado_temp_pimenton(25.0, lux=15000.0) == "OPTIMA"
    assert estado_temp_pimenton(29.0, lux=15000.0) == "CALIDA"
    assert estado_temp_pimenton(33.5, lux=15000.0) == "ALERTA"
    assert estado_temp_pimenton(36.0, lux=15000.0) == "CRITICA"
    # De noche (<100 lx): óptima [15, 18], cálida (18, 24], alerta (24, 27], crítica >27
    assert estado_temp_pimenton(17.0, lux=5.0) == "OPTIMA"
    assert estado_temp_pimenton(25.0, lux=5.0) == "ALERTA"
    assert estado_temp_pimenton(28.0, lux=5.0) == "CRITICA"

    # 4. Bomba R385 + L298N: retardo de cebado t0, volumen y guarda ADC (C07, C09, C10, C15)
    # Simulación de 5 pruebas con Q=16 mL/s y t0=0.8 s -> V = 16*(t - 0.8)
    tiempos = [3.0, 5.0, 8.0, 10.0, 12.0]
    volumenes = [16.0 * (t - 0.8) for t in tiempos]
    q_est, t0_est = ajustar_bomba(tiempos, volumenes)
    assert q_est == pytest.approx(16.0, abs=1e-2)
    assert t0_est == pytest.approx(0.8, abs=1e-2)
    assert volumen_pulso_ml(10.8, q_est, t0_est) == pytest.approx(160.0, abs=1e-2)

    pulsos = pulsos_con_arranque(PIMENTON, v_ml=400.0, q_ml_s=16.0, t0_s=0.8)
    assert len(pulsos) == 2
    assert all(PIMENTON.t_min_s <= p <= PIMENTON.t_max_s for p in pulsos)

    assert lectura_suelo_permitida(bomba_activa=True, s_desde_apagado=30.0) is False
    assert lectura_suelo_permitida(bomba_activa=False, s_desde_apagado=5.0) is False
    assert lectura_suelo_permitida(bomba_activa=False, s_desde_apagado=12.0) is True

    # 5. Sonda única: salto > 5%, lectura congelada >= 48 muestras (C16, C21) y contraste con balance F09
    assert calidad_sonda_unica(
        theta=30.0, theta_prev=23.0, riego_reciente=False,
        hist_12h=[], dr_med=10.0, dr_bal=10.0, raw_mm=12.0, etc_mm_dia=4.0
    ) == "INVALIDA"

    # C21: Con 47 muestras no dispara lectura congelada; con 48 muestras sí dispara ADVERTENCIA
    assert calidad_sonda_unica(
        theta=30.0, theta_prev=30.0, riego_reciente=False,
        hist_12h=[30.0] * 47, dr_med=10.0, dr_bal=10.0, raw_mm=12.0, etc_mm_dia=4.0
    ) == "OK"
    assert calidad_sonda_unica(
        theta=30.0, theta_prev=30.0, riego_reciente=False,
        hist_12h=[30.0] * 48, dr_med=10.0, dr_bal=10.0, raw_mm=12.0, etc_mm_dia=4.0
    ) == "ADVERTENCIA"

    # Contraste Dr medido vs Dr balance > 0.5 * RAW -> ADVERTENCIA
    assert calidad_sonda_unica(
        theta=30.0, theta_prev=30.2, riego_reciente=False,
        hist_12h=[30.2, 30.0], dr_med=10.0, dr_bal=2.0, raw_mm=12.0, etc_mm_dia=4.0
    ) == "ADVERTENCIA"

    # 6. Ciclo principal completo con sonda única (r2=None) y hallazgo SONDA_SOSPECHOSA (C17, C23, C24, C25)
    fecha = datetime(2026, 10, 24, 12, 30, tzinfo=timezone.utc)
    res_ciclo = ejecutar_ciclo_principal(
        r1=2000.0,
        coef_cal=(-0.05, 115.0),  # R=2000 -> theta = 15.0% (umbral suelo franco-arenoso)
        t_leida=31.0,
        hr_leida=60.0,
        offset_t=3.0,             # T_real = 28.0 °C
        lux=25000.0,
        tmax24=31.0,
        tmin24=24.0,
        fecha=fecha,
        min_desde_riego=30.0,
        bomba_activa=False,
        s_desde_apagado=60.0,
        theta_prev=15.0,
        riego_reciente=False,
        hist_12h=[15.0] * 48,     # Sonda congelada -> ADVERTENCIA -> SONDA_SOSPECHOSA
        dr_bal=6.0,
        q_medido=16.0,
        t0_medido=0.8,
        zona=PIMENTON,
    )
    assert res_ciclo["permitida_suelo"] is True
    assert res_ciclo["calidad"] == "ADVERTENCIA"
    assert "SONDA_SOSPECHOSA" in res_ciclo["diagnostico"]["hallazgos"]
    assert res_ciclo["diagnostico"]["decision_nivel2"] == "REGAR"
    assert len(res_ciclo["pulsos_s"]) >= 1
    assert all(PIMENTON.t_min_s <= p <= PIMENTON.t_max_s for p in res_ciclo["pulsos_s"])
