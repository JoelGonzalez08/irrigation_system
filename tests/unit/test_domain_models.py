"""Pruebas unitarias de las entidades de dominio (POO) actualizadas con Ecuaciones (1), (2), (3) y validación determinista."""
from datetime import datetime, timezone, timedelta
from core.models import (
    Actuador,
    EventoRiego,
    LecturaSensor,
    SensorHumedadSuelo,
    SensorLuz,
    SensorTemperatura,
    ZonaCultivo,
)


def test_lectura_sensor_validacion_determinista():
    """Verifica que LecturaSensor.es_valida() descarte valores fuera de rango físico (Tabla 5)."""
    # 1. Lectura válida dentro de rango
    lectura_ok = LecturaSensor(
        sensor_id="DHT22-01",
        tipo_variable="temperatura",
        valor=28.5,
        unidad_medida="°C"
    )
    valida, _ = lectura_ok.es_valida()
    assert valida is True

    # 2. Temperatura física imposible para DHT22 (> 80°C)
    lectura_invalida_temp = LecturaSensor(
        sensor_id="DHT22-01",
        tipo_variable="temperatura",
        valor=150.0,
        unidad_medida="°C"
    )
    valida, motivo = lectura_invalida_temp.es_valida()
    assert valida is False
    assert "fuera de rango operativo" in motivo

    # 3. Humedad negativa
    lectura_hum_negativa = LecturaSensor(
        sensor_id="SOIL-01",
        tipo_variable="humedad_suelo",
        valor=-5.0,
        unidad_medida="%"
    )
    valida, motivo = lectura_hum_negativa.es_valida()
    assert valida is False
    assert "fuera de rango válido" in motivo

    # 4. Marca de tiempo desfasada (> 300s en el pasado con validación en tiempo real activa)
    tiempo_antiguo = datetime.now(timezone.utc) - timedelta(seconds=600)
    lectura_desfasada = LecturaSensor(
        sensor_id="SOIL-01",
        tipo_variable="humedad_suelo",
        valor=45.0,
        unidad_medida="%",
        fecha_hora=tiempo_antiguo
    )
    valida, motivo = lectura_desfasada.es_valida(validar_tiempo_real=True)
    assert valida is False
    assert "Marca temporal desfasada" in motivo


def test_ecuacion_1_calibracion_sensor_humedad():
    """Verifica la Ecuación (1): H = min(100, max(0, 100 * (Rs - R) / (Rs - Rh)))."""
    rs = 3200.0  # Seco
    rh = 1200.0  # Agua / saturación
    sensor = SensorHumedadSuelo(r_seco_rs=rs, r_saturacion_rh=rh)

    # Caso en seco total (R = Rs) -> Humedad = 0%
    lectura_seco = sensor.registrar_lectura(rs)
    assert lectura_seco.valor == 0.0

    # Caso en agua total (R = Rh) -> Humedad = 100%
    lectura_agua = sensor.registrar_lectura(rh)
    assert lectura_agua.valor == 100.0

    # Caso intermedio: R = 2200 -> (3200 - 2200) / (3200 - 1200) = 1000 / 2000 = 50%
    lectura_media = sensor.registrar_lectura(2200.0)
    assert lectura_media.valor == 50.0

    # Caso fuera de límites: R > Rs (ej. 3500) -> limitado a 0%
    lectura_acotada_min = sensor.registrar_lectura(3500.0)
    assert lectura_acotada_min.valor == 0.0

    # Caso fuera de límites: R < Rh (ej. 1000) -> limitado a 100%
    lectura_acotada_max = sensor.registrar_lectura(1000.0)
    assert lectura_acotada_max.valor == 100.0


def test_ecuaciones_2_3_y_guardrails_zona_cultivo():
    """Verifica cálculos físicos y validaciones deterministas de ZonaCultivo (Tabla 6, Eqs 2 y 3)."""
    zona = ZonaCultivo(
        nombre_zona="Parcela 1",
        especie="Tomate",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=25,
        intervalo_min_delta_minutos=10.0,
        caudal_bomba_q_ml_s=20.0
    )

    # 1. Ecuación (2): V = Q * t (20 ml/s * 10 s = 200 ml)
    assert zona.calcular_volumen(10.0) == 200.0

    # 2. Ecuación (3): tumbral = ((Ha - Hc) / r) * 60 min
    # Ha = 50%, Hc = 40%, r = 2.0 %/h -> (10 / 2.0) * 60 = 300 minutos (5 horas)
    tumbral = zona.calcular_tiempo_hasta_umbral(humedad_actual=50.0, tasa_secado_r_hora=2.0)
    assert tumbral == 300.0

    # Si r <= 0.01, regla del informe: no se proyecta secado (retorna None)
    assert zona.calcular_tiempo_hasta_umbral(humedad_actual=50.0, tasa_secado_r_hora=0.005) is None

    # 3. Guardrail determinista de duración: t_min=5, t_max=25
    valida_corta, _ = zona.validar_propuesta_riego(duracion_segundos=3)
    assert valida_corta is False

    valida_larga, _ = zona.validar_propuesta_riego(duracion_segundos=30)
    assert valida_larga is False

    valida_ok, _ = zona.validar_propuesta_riego(duracion_segundos=15)
    assert valida_ok is True

    # 4. Guardrail determinista de intervalo mínimo delta_min (10 min)
    ahora = datetime.now(timezone.utc)
    zona.registrar_riego(ahora)

    # Intentar regar 3 minutos después -> debe ser rechazado
    tres_min_despues = ahora + timedelta(minutes=3)
    puede_regar, motivo = zona.validar_propuesta_riego(15, tres_min_despues)
    assert puede_regar is False
    assert "Intervalo mínimo no cumplido" in motivo

    # 12 minutos después -> aceptado
    doce_min_despues = ahora + timedelta(minutes=12)
    puede_regar_ok, _ = zona.validar_propuesta_riego(15, doce_min_despues)
    assert puede_regar_ok is True


def test_dosificacion_optima_deficit_hidrico_fao56():
    """Verifica el cálculo formal de dosificación volumétrica por déficit hídrico (Fase B)."""
    # Maceta de albahaca de 5 Litros con bomba dosificadora de 15 mL/s
    zona_maceta = ZonaCultivo(
        nombre_zona="Maceta Albahaca Indicadora",
        especie="Ocimum basilicum",
        humedad_critica_hc=45.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=70.0,
        duracion_min_tmin=5,
        duracion_max_tmax=30,
        caudal_bomba_q_ml_s=15.0,
        volumen_sustrato_litros=5.0,
        eficiencia_riego_eta=0.90,
        humedad_objetivo_theta=65.0
    )

    # 1. Si la humedad actual está en el objetivo o por encima, no hay déficit (dosis = 0)
    duracion, vol = zona_maceta.calcular_dosis_optima(humedad_actual=68.0)
    assert duracion == 0
    assert vol == 0.0

    # 2. Déficit moderado: humedad en 58% (Delta theta = 7%)
    # V_neto = 5.0 L * 0.07 * 1000 = 350 mL
    # V_bruto = 350 / 0.90 = 388.89 mL
    # t_teorico = 388.89 / 15.0 = 25.92 s -> round = 26 s (dentro de [5, 30])
    duracion, vol = zona_maceta.calcular_dosis_optima(humedad_actual=58.0)
    assert duracion == 26
    assert vol == 26 * 15.0

    # 3. Déficit severo: humedad en 35% -> tiempo calculado excede t_max (30s)
    # Debe ser acotado deterministamente por t_max
    duracion_max, vol_max = zona_maceta.calcular_dosis_optima(humedad_actual=35.0)
    assert duracion_max == 30
    assert vol_max == 30 * 15.0

    # 4. Déficit muy leve: humedad en 64% (Delta theta = 1%)
    # V_neto = 50 mL -> V_bruto = 55.5 mL -> t = 3.7 s -> acotado inferiormente por t_min (5s)
    duracion_min, vol_min = zona_maceta.calcular_dosis_optima(humedad_actual=64.0)
    assert duracion_min == 5
    assert vol_min == 5 * 15.0

