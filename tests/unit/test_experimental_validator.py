"""Pruebas unitarias para el Servicio de Validación Cuasiexperimental (Fase 8)."""
import json
from unittest.mock import MagicMock

import pytest

from core.models import ZonaCultivo
from core.services.experimental_validator import (
    InformeCuasiexperimental,
    MetricasCondicion,
    ValidadorCuasiexperimental,
)
from core.strategies import (
    ContextoEvaluacion,
    DecisionRiego,
    EstrategiaPredictiva,
    EstrategiaProgramadaHorario,
    EstrategiaUmbralFija,
)


@pytest.fixture
def zona_ensayo():
    """Zona de cultivo parametrizada según Tabla 6 del informe técnico."""
    return ZonaCultivo(
        nombre_zona="Parcela Experimental Lechuga",
        especie="Lactuca sativa L.",
        humedad_critica_hc=40.0,
        banda_optima_hmin=60.0,
        banda_optima_hmax=75.0,
        duracion_min_tmin=5,
        duracion_max_tmax=30,
        intervalo_min_delta_minutos=15.0,
        caudal_bomba_q_ml_s=25.0,
        coeficiente_kc=1.0,
        zona_id="EXP-LECHUGA-01"
    )


def test_simulacion_condiciones_individuales(zona_ensayo):
    """Verifica la ejecución física y el cómputo de métricas para condiciones C1, C2 y C3."""
    validador = ValidadorCuasiexperimental(zona=zona_ensayo)

    # C1: Programada horario
    c1 = EstrategiaProgramadaHorario(duracion_segundos=15)
    res_c1 = validador.simular_condicion("C1", c1, duracion_horas=24.0, paso_minutos=10.0, humedad_inicial=65.0)

    assert isinstance(res_c1, MetricasCondicion)
    assert res_c1.tiempo_total_pasos == 144  # 24 * 6
    assert len(res_c1.historial_pasos) == 144
    assert res_c1.volumen_total_ml >= 0.0
    assert res_c1.volumen_total_litros == pytest.approx(res_c1.volumen_total_ml / 1000.0, rel=1e-3)
    assert 0.0 <= res_c1.indicador_estabilidad_e <= 100.0

    # C2: Reactivo por umbral crítico Hc = 40%
    c2 = EstrategiaUmbralFija(umbral_minimo=40.0, duracion_segundos=15)
    res_c2 = validador.simular_condicion("C2", c2, duracion_horas=24.0, paso_minutos=10.0, humedad_inicial=65.0)
    assert res_c2.tiempo_total_pasos == 144
    assert 0.0 <= res_c2.porcentaje_estres <= 100.0


def test_evaluacion_comparativa_e_hipotesis_formal(zona_ensayo):
    """Verifica la contrastación científica completa y el cumplimiento de las Ecuaciones 5 y 6."""
    validador = ValidadorCuasiexperimental(zona=zona_ensayo)
    informe = validador.ejecutar_evaluacion_comparativa(
        duracion_horas=48.0,
        paso_minutos=10.0,
        humedad_inicial=65.0
    )

    assert isinstance(informe, InformeCuasiexperimental)
    assert "C1_CONVENCIONAL_HORARIO" in informe.condiciones
    assert "C2_REACTIVO_UMBRAL" in informe.condiciones
    assert "C3_PREDICTIVO_RAG" in informe.condiciones

    c1 = informe.condiciones["C1_CONVENCIONAL_HORARIO"]
    c2 = informe.condiciones["C2_REACTIVO_UMBRAL"]
    c3 = informe.condiciones["C3_PREDICTIVO_RAG"]

    # Verificar Ecuación 6: Ahorro hídrico relativo
    assert c1.ahorro_hidrico_porcentaje == 0.0  # Referencia V_ref
    esperado_ahorro_c3 = ((c1.volumen_total_ml - c3.volumen_total_ml) / c1.volumen_total_ml) * 100.0
    assert informe.ahorro_c3_vs_c1 == pytest.approx(esperado_ahorro_c3, rel=1e-2)

    # Verificar Ecuación 5: Indicador de Estabilidad E
    assert c3.indicador_estabilidad_e > c1.indicador_estabilidad_e
    assert c3.indicador_estabilidad_e >= 75.0  # Alta permanencia en banda óptima

    # Verificar mitigación de estrés hídrico
    assert c3.tiempo_en_estres == 0
    assert c3.porcentaje_estres == 0.0

    # Comprobar validación de la hipótesis
    assert informe.hipotesis_validada is True
    assert "superioridad fisiológica" in informe.conclusion_cientifica


def test_exportacion_informe_json_y_markdown(zona_ensayo, tmp_path):
    """Verifica que el informe se exporte correctamente a JSON y Markdown."""
    validador = ValidadorCuasiexperimental(zona=zona_ensayo)
    informe = validador.ejecutar_evaluacion_comparativa(
        duracion_horas=12.0,
        paso_minutos=15.0,
        humedad_inicial=65.0
    )

    # 1. Exportación JSON
    ruta_json = tmp_path / "informe_experimental.json"
    informe.exportar_json(str(ruta_json), incluir_historial_completo=False)
    assert ruta_json.exists()

    with open(ruta_json, "r", encoding="utf-8") as f:
        datos_json = json.load(f)
    assert datos_json["zona_id"] == "EXP-LECHUGA-01"
    assert "C3_PREDICTIVO_RAG" in datos_json["condiciones"]
    assert "ahorro_c3_vs_c1_pct" in datos_json

    # 2. Exportación Markdown
    md_content = informe.generar_reporte_markdown()
    assert "# Informe de Validación Cuasiexperimental" in md_content
    assert "Tabla 10" in md_content
    assert "Estabilidad Hídrica" in md_content
    assert "Ahorro Hídrico Relativo" in md_content

    ruta_md = tmp_path / "informe_experimental.md"
    informe.guardar_reporte_markdown(str(ruta_md))
    assert ruta_md.exists()
    assert len(ruta_md.read_text(encoding="utf-8")) > 500


def test_integracion_con_agente_predictivo_personalizado(zona_ensayo):
    """Verifica la inyección de un agente predictivo personalizado en la Condición 3."""
    mock_agente = MagicMock()
    # Simular que el agente predictivo devuelve riego de 10s cuando la humedad es 62%
    def mock_predecir(ctx: ContextoEvaluacion) -> DecisionRiego:
        if ctx.humedad_suelo < 63.0:
            return DecisionRiego(
                requiere_riego=True,
                duracion_segundos=10,
                volumen_ml=250.0,
                motivo="Decisión RAG Agroclimática Proactiva"
            )
        return DecisionRiego(requiere_riego=False, motivo="Humedad dentro de rango")

    mock_agente.predecir_demanda.side_effect = mock_predecir

    validador = ValidadorCuasiexperimental(zona=zona_ensayo)
    informe = validador.ejecutar_evaluacion_comparativa(
        duracion_horas=24.0,
        paso_minutos=10.0,
        humedad_inicial=65.0,
        agente_predictivo_c3=mock_agente
    )

    assert mock_agente.predecir_demanda.called
    assert informe.condiciones["C3_PREDICTIVO_RAG"].frecuencia_activaciones > 0
