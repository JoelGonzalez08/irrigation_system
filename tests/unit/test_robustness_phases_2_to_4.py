"""Suite integral de pruebas para verificar las correcciones y mejoras de robustez (Fases 2, 3 y 4).

Cubre:
- Fase 2: Exportación CSV real (BUG-01), Outbox LocalBuffer + M2MBridge (BUG-02, BUG-03),
  esquemas MQTT y QoS 1 (BUG-04), comandos de calibración/simulador (BUG-05).
- Fase 3: Clases y métodos formales del Diagrama de Clases UML (NodoESP32, Prediccion,
  FuenteDocumentalExterna, Usuario, Tecnico, aliases camelCase), matriz de transiciones FSM,
  estados FALLO_INICIALIZACION / SubestadoFallo (F1, F2, F4) / FALLO_MOTOR_PREDICTIVO,
  modo fail-closed en recibir_telemetria, tope diario E12, verificación post-riego E13 (F30),
  agregación por mediana E4, tendencias OLS multiventana E6 y caché TTL Open-Meteo E9.
- Fase 4: Seguridad en CORS de FastAPI, AuthService con variables de entorno y hmac.compare_digest,
  integridad criptográfica SHA-256 en ModeloTasaSecado y perfil de Pimentón en Suelo Franco-Arenoso
  en ValidadorCuasiexperimental.
"""
import os
from datetime import datetime, time as dt_time, timedelta, timezone
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from core.models import (
    Actuador,
    EventoRiego,
    FuenteDocumentalExterna,
    LecturaSensor,
    NodoESP32,
    Prediccion,
    SensorHumedadSuelo,
    SensorLuz,
    SensorTemperatura,
    Tecnico,
    Usuario,
    ZonaCultivo,
)
from core.services import AnalisisHistorico, ValidadorCuasiexperimental
from core.state_machine import (
    ControladorRiego,
    EstadoSistema,
    InvalidStateTransitionError,
    SubestadoAutomatico,
    SubestadoFallo,
    es_transicion_valida,
)
from core.strategies import ContextoEvaluacion, DecisionRiego, EstrategiaPredictiva, EstrategiaProgramadaHorario
from infrastructure.communication.m2m_bridge import M2MBridge
from infrastructure.communication.message_schemas import TelemetriaAgrupadaSchema, TelemetriaCompactaSchema
from infrastructure.persistence import LocalBuffer, RepositorioOperativo
from intelligence.drying_rate_model import FEATURE_NAMES, ModeloTasaSecado
from intelligence.weather_client import OpenMeteoClient
from presentation.api.server import crear_api_app
from presentation.hmi.components.login import AuthService
from scripts.exportar_csv import exportar_telemetria_csv
from simulator.virtual_esp32 import VirtualESP32


def test_fase2_exportar_csv_esquema_real(tmp_path):
    """BUG-01: Verifica que exportar_telemetria_csv consulte lecturas_sensor y eventos_riego sin OperationalError."""
    db_file = str(tmp_path / "operativa_test.db")
    csv_out = str(tmp_path / "salida.csv")
    repo = RepositorioOperativo(db_file)

    ahora = datetime.now(timezone.utc)
    repo.guardar_lectura(
        LecturaSensor(
            sensor_id="SOIL-01",
            tipo_variable="humedad_suelo",
            valor=16.4,
            unidad_medida="%",
            fecha_hora=ahora,
        ),
        zona_id="ZONA-01",
    )
    repo.guardar_evento(
        EventoRiego(
            zona_id="ZONA-01",
            duracion_segundos=8,
            volumen_ml=160.0,
            origen="AUTO_PREDICTIVO",
            hora_inicio=ahora,
            exitoso=True,
            motivo="Pulso de prueba CSV",
        )
    )

    exportar_telemetria_csv(db_path=db_file, salida_csv=csv_out)
    assert os.path.exists(csv_out)
    eventos_csv = csv_out.replace(".csv", "_eventos_riego.csv")
    assert os.path.exists(eventos_csv)

    contenido_lec = open(csv_out, encoding="utf-8").read()
    contenido_ev = open(eventos_csv, encoding="utf-8").read()
    assert "SOIL-01" in contenido_lec
    assert "16.4" in contenido_lec
    assert "AUTO_PREDICTIVO" in contenido_ev
    assert "Pulso de prueba CSV" in contenido_ev


def test_fase2_local_buffer_aliases_y_m2m_acumulacion(tmp_path):
    """BUG-02 y BUG-03: Verifica contar_pendientes/sincronizar_con_repositorio y que M2MBridge no dispare con 50% ficticio."""
    db_file = str(tmp_path / "m2m_test.db")
    repo = RepositorioOperativo(db_file)
    buf = LocalBuffer()

    lec_temp = LecturaSensor(
        sensor_id="TEMP-01",
        tipo_variable="temperatura",
        valor=29.5,
        unidad_medida="°C",
    )
    buf.encolar_lectura(lec_temp, zona_id="ZONA-01")
    assert buf.contar_pendientes() == 1
    guardadas_l, guardadas_e = buf.sincronizar_con_repositorio(repo)
    assert guardadas_l == 1
    assert guardadas_e == 0
    assert buf.contar_pendientes() == 0

    zona = ZonaCultivo(nombre_zona="Zona M2M", especie="Capsicum", humedad_critica_hc=15.0)
    ctrl = ControladorRiego(zona_cultivo=zona)
    ctrl.iniciar_sistema()
    bridge = M2MBridge(controlador=ctrl, repositorio=repo, local_buffer=buf)

    # 1. Llega solo temperatura -> No debe invocar recibir_telemetria ni inventar 50% de humedad
    with patch.object(ctrl, "recibir_telemetria", wraps=ctrl.recibir_telemetria) as spy_recibir:
        bridge._handle_lectura_entrante(lec_temp, "ZONA-01")
        assert spy_recibir.call_count == 0

        # 2. Ahora llega humedad_suelo -> Debe invocar recibir_telemetria con temperatura y humedad_suelo acumuladas
        lec_hum = LecturaSensor(
            sensor_id="SOIL-01",
            tipo_variable="humedad_suelo",
            valor=16.2,
            unidad_medida="%",
        )
        bridge._handle_lectura_entrante(lec_hum, "ZONA-01")
        assert spy_recibir.call_count == 1
        arg_telemetria = spy_recibir.call_args[0][0]
        assert arg_telemetria["temperatura"] == 29.5
        assert "humedad_suelo" in arg_telemetria


def test_fase2_esquemas_adc_y_comandos_simulador():
    """BUG-04 y BUG-05: Verifica soporte de adc en esquemas Pydantic y comandos REGAR/REINICIAR en VirtualESP32."""
    compacto = TelemetriaCompactaSchema.model_validate(
        {"zona_id": "ZONA-01", "sensor": "humedad_suelo", "valor": 15.8, "unidad": "%", "adc": 2650}
    )
    assert compacto.adc == 2650.0

    agrupado = TelemetriaAgrupadaSchema.model_validate(
        {"nodo_id": "ESP32-01", "zona_id": "ZONA-01", "humedad_suelo": 15.8, "adc": 2650}
    )
    assert agrupado.adc == 2650.0

    sim = VirtualESP32()
    res_regar = sim.recibir_comando({"accion": "REGAR", "duracion_segundos": 5})
    assert res_regar["estado"] == "OK"
    assert sim.bomba_activa is True

    res_reiniciar = sim.recibir_comando({"accion": "REINICIAR"})
    assert res_reiniciar["estado"] == "OK"
    assert sim.bomba_activa is False


def test_fase3_entidades_y_metodos_uml():
    """G-UML-01..06: Verifica las clases formales NodoESP32, Prediccion, FuenteDocumentalExterna, Usuario y Tecnico."""
    s_suelo = SensorHumedadSuelo(sensor_id="S-SUELO-1")
    s_temp = SensorTemperatura(sensor_id="S-TEMP-1")
    s_luz = SensorLuz(sensor_id="S-LUZ-1")
    bomba = Actuador(actuador_id="ACT-BOMBA-1", limite_seguridad_segundos=20)

    nodo = NodoESP32(ip="192.168.1.50", nodo_id="ESP32-CAMPO-01", zona_id="ZONA-01")
    nodo.agregar_sensor(s_suelo)
    nodo.agregar_sensor(s_temp)
    nodo.agregar_sensor(s_luz)
    nodo.agregar_actuador(bomba)

    lecturas = nodo.leerSensores({"humedad_suelo": 2400.0, "temperatura": 28.5, "luminosidad": 2048.0})
    assert len(lecturas) == 3
    assert s_suelo.leerValor() > 0.0

    assert nodo.ejecutarComando("ACTIVAR_RIEGO", duracion_segundos=6) is True
    assert bomba.obtenerEstado() is True
    telemetria = nodo.enviarTelemetria()
    assert telemetria["nodo_id"] == "ESP32-CAMPO-01"
    assert telemetria["bomba_activa"] is True
    assert "humedad_suelo" in telemetria

    # ZonaCultivo métodos UML
    zona = ZonaCultivo(nombre_zona="Zona UML", especie="Capsicum")
    zona.agregar_sensor(s_suelo)
    assert zona.obtenerHumedadPromedio() == pytest.approx(s_suelo.leerValor(), rel=1e-2)
    assert zona.evaluarCondicionHidrica(14.5) in ("ESTANDAR_UMBRAL", "MALO", "BUENO")

    # EventoRiego calcularDuracion()
    ev = EventoRiego(zona_id="ZONA-01", duracion_segundos=12, volumen_ml=240.0, origen="MANUAL")
    assert ev.calcularDuracion() == 12
    assert ev.hora_fin > ev.hora_inicio

    # Prediccion SuperaUmbralRiesgo()
    pred_riesgo = Prediccion(
        humedad_estimada=14.2,
        probabilidad_lluvia=15.0,
        confianza=0.88,
        recomendacion_accion="REGAR",
    )
    assert pred_riesgo.SuperaUmbralRiesgo(umbral_confianza=0.70, umbral_humedad_critica=15.0) is True
    pred_lluvia = Prediccion(
        humedad_estimada=14.2,
        probabilidad_lluvia=85.0,
        confianza=0.88,
        recomendacion_accion="POSPONER_POR_LLUVIA",
    )
    assert pred_lluvia.SuperaUmbralRiesgo(umbral_confianza=0.70, umbral_humedad_critica=15.0) is False

    # FuenteDocumentalExterna obtenerDatos()
    fuente = FuenteDocumentalExterna(nombre="FAO-56 Manual", tipo="CORPUS_CIENTIFICO")
    datos_fuente = fuente.obtenerDatos({"cultivo": "Capsicum"})
    assert datos_fuente["nombre"] == "FAO-56 Manual"
    assert datos_fuente["estado"] == "DISPONIBLE"

    # Usuario y Tecnico
    ctrl = ControladorRiego(zona_cultivo=zona, actuador=bomba)
    ctrl.iniciar_sistema()
    operador = Usuario(nombre="Operador UTB")
    metricas = operador.VisualizarMetricas(ctrl)
    assert metricas["estado_general"] == "MODO_AUTOMATICO"
    operador.ConfigurarParametros(zona, delta_min_minutos=25.0)
    assert zona.delta_min_minutos == 25.0
    operador.ActivarModoManual(ctrl, True)
    assert ctrl.modo_manual is True

    tecnico = Tecnico(nombre="Ing. Instrumentación")
    tecnico.CalibrarSensor(s_suelo, offset=0.5, r_seco=3100.0, r_saturacion=1400.0)
    assert s_suelo.calibracion_offset == 0.5
    assert s_suelo.r_seco == 3100.0
    diag_tec = tecnico.DiagnosticarFallo(ctrl)
    assert diag_tec["tecnico"] == "Ing. Instrumentación"
    assert diag_tec["requiere_intervencion"] is False


def test_fase3_fsm_transiciones_fail_closed_e12_y_e13():
    """G-FSM-01..04, E12 y E13: Verifica matriz de transiciones, modo fail-closed, tope diario y respuesta post-riego."""
    # Matriz de transiciones
    assert es_transicion_valida(EstadoSistema.INICIALIZANDO, EstadoSistema.FALLO_INICIALIZACION) is True
    assert es_transicion_valida(EstadoSistema.APAGADO, EstadoSistema.MODO_AUTOMATICO) is False

    zona = ZonaCultivo(
        nombre_zona="Zona Guardrails",
        especie="Capsicum",
        humedad_critica_hc=15.0,
        duracion_min_tmin=5,
        duracion_max_tmax=15,
        intervalo_min_delta_minutos=0.0,
        caudal_bomba_q_ml_s=20.0,
        v_max_diario_ml=300.0,  # Tope diario pequeño para probar E12
    )
    ctrl = ControladorRiego(zona_cultivo=zona)
    ctrl.iniciar_sistema()

    # Transición prohibida debe lanzar InvalidStateTransitionError
    with pytest.raises(InvalidStateTransitionError):
        ctrl.cambiar_estado_seguro(EstadoSistema.FALLO_INICIALIZACION, "Prohibido desde MODO_AUTOMATICO")

    # Fail-closed: telemetría sin humedad_suelo ni histórico previo -> retorna None sin regar
    assert ctrl.recibir_telemetria({"temperatura": 30.0}) is None

    # Primer riego válido (5s * 20 mL/s = 100 mL <= 300 mL)
    dec1 = ctrl.recibir_telemetria({"humedad_suelo": 14.0, "temperatura": 30.0})
    assert dec1 is not None and dec1.requiere_riego is True
    assert ctrl.volumen_acumulado_hoy_ml == 100.0
    assert ctrl.humedad_pre_riego == 14.0

    # Etapa E13: siguiente lectura de suelo sin aumento (14.0% -> 14.0%) dispara alerta F2_ALERTA_SENSOR
    dec2 = ctrl.recibir_telemetria({"humedad_suelo": 14.0, "temperatura": 30.0})
    assert ctrl.ultima_verificacion_post_riego is not None
    assert ctrl.ultima_verificacion_post_riego["estado_respuesta"] == "CANALIZACION_O_SONDA_AISLADA"
    assert ctrl.subestado_fallo == SubestadoFallo.F2_ALERTA_SENSOR

    # Tercer pulso (acumulado 200 mL -> +100 mL = 300 mL <= 300 mL)
    assert dec2.requiere_riego is True
    assert ctrl.volumen_acumulado_hoy_ml == 200.0
    dec3 = ctrl.recibir_telemetria({"humedad_suelo": 14.2, "temperatura": 30.0})
    assert dec3.requiere_riego is True
    assert ctrl.volumen_acumulado_hoy_ml == 300.0

    # Cuarto pulso (300 mL + 100 mL = 400 mL > 300 mL) -> Rechazado por guardrail E12 (Tope volumétrico diario)
    dec4 = ctrl.recibir_telemetria({"humedad_suelo": 14.1, "temperatura": 30.0})
    assert dec4.requiere_riego is False
    assert "Tope volumétrico diario excedido" in dec4.motivo


def test_fase3_estrategia_programada_reversion_y_pipeline_e4_e6_e9(tmp_path):
    """Verifica reversión en EstrategiaProgramadaHorario, mediana E4, OLS multiventana E6 y caché Open-Meteo E9."""
    est = EstrategiaProgramadaHorario(hora_inicio=dt_time(6, 0), hora_fin=dt_time(6, 30), duracion_segundos=10)
    t_ventana = datetime(2026, 10, 5, 6, 10, tzinfo=timezone.utc)
    ctx = ContextoEvaluacion(humedad_suelo=14.5, hora_actual=t_ventana)

    # Evaluación sin mutar estado
    dec_pura = est.evaluar(ctx, mutar_estado=False)
    assert dec_pura.requiere_riego is True
    # Como no mutó estado, una segunda llamada sí puede activar
    dec_real = est.evaluar(ctx, mutar_estado=True)
    assert dec_real.requiere_riego is True
    # Si un guardrail rechaza el pulso, revertir_ultima_ejecucion libera la ventana
    est.revertir_ultima_ejecucion()
    dec_reintento = est.evaluar(ctx, mutar_estado=True)
    assert dec_reintento.requiere_riego is True

    # Pipeline E4 (mediana) y E6 (tendencias OLS multiventana 1h, 3h, 6h)
    repo = RepositorioOperativo(str(tmp_path / "analisis_e4_e6.db"))
    t0 = datetime(2026, 10, 5, 6, 0, tzinfo=timezone.utc)
    lecturas = []
    # 7 horas de secado lineal a razón de -0.5 %/h (de 18.0% a 14.5%)
    for i in range(43):
        ts = t0 + timedelta(minutes=i * 10)
        val = 18.0 - 0.5 * (i / 6.0)
        lecturas.append(
            LecturaSensor(
                sensor_id="SOIL-01",
                tipo_variable="humedad_suelo",
                valor=round(val, 4),
                unidad_medida="%",
                fecha_hora=ts,
            )
        )
    repo.guardar_lecturas_batch(lecturas, zona_id="ZONA-01")
    analisis = AnalisisHistorico(repo)
    tendencias = analisis.calcular_tendencias_multiventana("ZONA-01")
    assert set(tendencias.keys()) == {"1h", "3h", "6h"}
    for ventana in ("1h", "3h", "6h"):
        assert tendencias[ventana]["tasa_secado_r_hat"] == pytest.approx(0.5, abs=0.02)
        assert tendencias[ventana]["r2"] >= 0.99

    # Etapa E9: Caché TTL en OpenMeteoClient
    cliente_clima = OpenMeteoClient(cache_ttl_seconds=1800.0)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "current": {"temperature_2m": 30.2, "relative_humidity_2m": 68.0},
        "hourly": {
            "et0_fao_evapotranspiration": [0.2] * 24,
            "precipitation_probability": [15.0] * 24,
            "precipitation": [0.0] * 24,
        },
    }
    with patch("intelligence.weather_client.requests.get", return_value=mock_resp) as mock_get:
        r1 = cliente_clima.consultar_pronostico_en_vivo()
        r2 = cliente_clima.consultar_pronostico_en_vivo()
        assert r1["desde_cache"] is False
        assert r2["desde_cache"] is True
        assert mock_get.call_count == 1


def test_fase4_seguridad_cors_auth_sha256_y_validador_pimenton(tmp_path, monkeypatch):
    """SEC-01..03 y G-DOM-01: Verifica CORS, AuthService con env vars, SHA-256 en joblib y Validador Pimentón."""
    # 1. SEC-01: CORS en FastAPI no debe usar allow_origins=["*"] con allow_credentials=True
    app = crear_api_app(repositorio=RepositorioOperativo(str(tmp_path / "cors.db")))
    cors_mw = [m for m in app.user_middleware if "CORSMiddleware" in str(m.cls)]
    assert len(cors_mw) == 1
    assert cors_mw[0].kwargs.get("allow_credentials") is False
    assert "*" not in cors_mw[0].kwargs.get("allow_origins", [])

    # 2. SEC-02: AuthService con variables de entorno y hmac.compare_digest
    monkeypatch.setenv("HMI_OPERATOR_USER", "operador_utb")
    monkeypatch.setenv("HMI_OPERATOR_PASSWORD", "ClaveSegura2026!")
    auth = AuthService()
    ok, msg = auth.validar("operador_utb", "ClaveSegura2026!")
    assert ok is True and msg == ""
    ok_bad, _ = auth.validar("operador_utb", "incorrecta")
    assert ok_bad is False

    # 3. SEC-03: Verificación SHA-256 en ModeloTasaSecado
    ruta_modelo = str(tmp_path / "modelo_secado.joblib")
    df_sintetico = pd.DataFrame(
        {
            "humedad_suelo": [17.0 - 0.1 * i for i in range(25)],
            "temperatura": [28.0 + (i % 5) for i in range(25)],
            "luminosidad": [500.0 + 10.0 * (i % 6) for i in range(25)],
            "hora_del_dia": [float(i % 24) for i in range(25)],
            "minutos_desde_ultimo_riego": [float(i * 10) for i in range(25)],
            "caida_humedad_1h": [0.35 + 0.01 * (i % 4) for i in range(25)],
        }
    )
    modelo = ModeloTasaSecado(model_file_path=ruta_modelo)
    modelo.entrenar(df_sintetico)
    assert os.path.exists(f"{ruta_modelo}.sha256")
    assert ModeloTasaSecado.verificar_hash_modelo(ruta_modelo) is True

    # Adulterar el archivo .sha256 -> Debe rechazar la carga
    with open(f"{ruta_modelo}.sha256", "w", encoding="utf-8") as f:
        f.write("0" * 64 + "  modelo_secado.joblib\n")
    assert ModeloTasaSecado.verificar_hash_modelo(ruta_modelo) is False
    modelo_adulterado = ModeloTasaSecado(model_file_path=ruta_modelo)
    assert modelo_adulterado.entrenado is False
    assert modelo_adulterado.modelo is None

    # 4. G-DOM-01: ValidadorCuasiexperimental para Pimentón en Suelo Franco-Arenoso
    validador_pim = ValidadorCuasiexperimental.para_pimenton_franco_arenoso()
    informe = validador_pim.ejecutar_evaluacion_comparativa(duracion_horas=48.0, paso_minutos=10.0)
    assert informe.especie == "Capsicum"
    assert informe.ahorro_c3_vs_c1 > 0.0
    assert informe.condiciones["C3_PREDICTIVO_RAG"].indicador_estabilidad_e > informe.condiciones["C1_CONVENCIONAL_HORARIO"].indicador_estabilidad_e
    assert informe.hipotesis_validada is True
