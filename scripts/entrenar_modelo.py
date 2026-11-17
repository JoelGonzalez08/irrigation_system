r"""Script utilitario para entrenar y evaluar el Modelo Numérico de Secado (Gradient Boosting).
Ejecución:
    .venv\Scripts\python scripts/entrenar_modelo.py
"""
import math
import os
import sys
from datetime import datetime, timedelta, timezone

# Asegurar path del proyecto
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config import settings
from core.models import EventoRiego, LecturaSensor, ZonaCultivo
from core.services import AnalisisHistorico
from infrastructure.persistence import RepositorioOperativo
from intelligence.drying_rate_model import FEATURE_NAMES, ModeloTasaSecado


def generar_datos_sinteticos_si_es_necesario(repo: RepositorioOperativo, zona_id: str, forzar: bool = False):
    """Verifica si existen datos suficientes; de lo contrario genera una serie realista de 72 horas."""
    if not forzar:
        historico = repo.obtener_historico_zona(zona_id, limite=300)
        if len(historico) >= 300:
            print(f"[Datos] Utilizando telemetría existente en base de datos ({len(historico)} lecturas).")
            return

    print("[Datos] Generando serie agroclimatica diurna continua de 72 horas (3 dias completos)...")
    # Limpiar lecturas anteriores de la zona si se fuerza regeneración
    conn = repo._get_connection()
    with conn:
        conn.execute("DELETE FROM lecturas_sensor WHERE zona_id = ?;", (zona_id,))
        conn.execute("DELETE FROM eventos_riego WHERE zona_id = ?;", (zona_id,))

    t_base = datetime(2026, 10, 1, 6, 0, tzinfo=timezone.utc)
    lecturas = []
    eventos = []

    hum_actual = 72.0

    # 72 horas con pasos de 10 min = 432 pasos
    for i in range(432):
        t = t_base + timedelta(minutes=i * 10)
        hora_float = (t.hour + t.minute / 60.0)

        # Temperatura ambiental: 22°C a 32°C (pico a las 14:00)
        temp = 27.0 + 5.0 * math.sin((hora_float - 8.0) * math.pi / 12.0)

        # Radiación solar
        if 6.0 <= hora_float <= 18.0:
            luz = max(0.0, math.sin((hora_float - 6.0) * math.pi / 12.0)) * 850.0 + 50.0
        else:
            luz = 20.0

        # Dinámica de secado físico (%/h)
        factor_luz = luz / 900.0
        factor_temp = max(0.0, (temp - 22.0) / 10.0)
        tasa_secado_hora = 0.5 + (1.3 * factor_luz) + (0.4 * factor_temp)

        # Pérdida en 10 minutos
        delta_perdida = tasa_secado_hora * (10.0 / 60.0)
        hum_actual = max(38.0, hum_actual - delta_perdida)

        # Simular riego automático cuando cae a 52%
        if hum_actual <= 52.0:
            hum_actual = 74.0
            ev = EventoRiego(
                zona_id=zona_id,
                duracion_segundos=15,
                volumen_ml=375.0,
                origen="SIM_RIEGO",
                hora_inicio=t
            )
            eventos.append(ev)

        lecturas.append(LecturaSensor(
            sensor_id="s_hum",
            valor=round(hum_actual, 2),
            unidad_medida="%",
            tipo_variable="humedad_suelo",
            fecha_hora=t
        ))
        lecturas.append(LecturaSensor(
            sensor_id="s_temp",
            valor=round(temp, 2),
            unidad_medida="°C",
            tipo_variable="temperatura",
            fecha_hora=t
        ))
        lecturas.append(LecturaSensor(
            sensor_id="s_lux",
            valor=round(luz, 1),
            unidad_medida="lux",
            tipo_variable="luminosidad",
            fecha_hora=t
        ))

    repo.guardar_lecturas_batch(lecturas, zona_id)
    for ev in eventos:
        repo.guardar_evento(ev)
    print(f"[Datos] Se guardaron {len(lecturas)} lecturas y {len(eventos)} eventos de riego.")



def main():
    print("=================================================================")
    print("  ENTRENAMIENTO Y EVALUACION DEL MODELO NUMERICO DE SECADO")
    print("  Algoritmo: GradientBoostingRegressor (Scikit-Learn)")
    print("=================================================================\n")

    # 1. Base de datos
    repo = RepositorioOperativo(db_path=settings.DB_OPERATIVA_PATH, enable_wal=settings.SQLITE_ENABLE_WAL)
    zona_id = "ZONA-01"

    zona_existente = repo.obtener_zona(zona_id)
    if not zona_existente:
        zona = ZonaCultivo(
            "Invernadero Experimental Pimentón (Capsicum annuum)",
            "Capsicum annuum",
            zona_id=zona_id,
        )
        repo.guardar_o_actualizar_zona(zona)

    # 2. Asegurar datos (o forzar si se pasa el argumento o si la BD tiene datos antiguos)
    forzar = "--forzar" in sys.argv
    generar_datos_sinteticos_si_es_necesario(repo, zona_id, forzar=forzar)

    # 3. Preparar dataset
    analisis = AnalisisHistorico(repo)
    dataset = analisis.preparar_dataset_modelo_numerico(zona_id)

    # Si la varianza en el conjunto de prueba es nula o baja, forzar regeneración
    if dataset.empty or len(dataset) < 50:
        generar_datos_sinteticos_si_es_necesario(repo, zona_id, forzar=True)
        dataset = analisis.preparar_dataset_modelo_numerico(zona_id)


    if dataset.empty or len(dataset) < 15:

        print("[Error] Dataset insuficiente para entrenar.")
        return

    print(f"[Dataset] Muestras cronologicas preparadas: {len(dataset)} pasos de 10 min.")
    print(f"[Dataset] Variables de entrada: {FEATURE_NAMES}")
    print(f"[Dataset] Variable objetivo: caida_humedad_1h (%/hora)")

    # 4. Entrenar con partición estrictamente temporal (80% train / 20% test sin shuffle)
    modelo = ModeloTasaSecado(model_file_path="data/drying_model.joblib")
    metricas = modelo.entrenar(dataset, ratio_train=0.8)

    mse = metricas["mse"]
    rmse = math.sqrt(mse)
    r2 = metricas["r2"]
    n_test = int(len(dataset) * 0.2)

    # 5. Métricas Formales
    print("\n-----------------------------------------------------------------")
    print("  METRICAS FORMALES DE EVALUACION (EN CONJUNTO DE PRUEBA TEST)")
    print("-----------------------------------------------------------------")
    print(f"  * Muestras de Evaluacion (20% futuro) : {n_test} muestras")
    print(f"  * MSE (Error Cuadratico Medio)        : {mse:.4f}")
    print(f"  * RMSE (Error Tipico de Desecacion)   : {rmse:.4f} % de humedad / hora")
    print(f"  * R2 (Coeficiente de Determinacion)   : {r2:.4f} ({r2 * 100:.1f}% varianza explicada)")

    if r2 >= 0.70:
        diagnostico = "EXCELENTE (Alta fidelidad en la proyeccion de desecacion)"
    elif r2 >= 0.40:
        diagnostico = "ACEPTABLE (Captura adecuadamente la dinamica solar)"
    else:
        diagnostico = "REGULAR (Requiere mayor volumen historico)"
    print(f"  * Diagnostico de Calidad             : {diagnostico}")

    # 6. Importancia de Variables
    print("\n-----------------------------------------------------------------")
    print("  IMPORTANCIA RELATIVA DE CARACTERISTICAS (FEATURE IMPORTANCE)")
    print("-----------------------------------------------------------------")
    importancias = modelo.modelo.feature_importances_
    for nombre, imp in sorted(zip(FEATURE_NAMES, importancias), key=lambda x: x[1], reverse=True):
        barra = "=" * int(imp * 25)
        print(f"  * {nombre:26s}: {imp * 100:5.1f}%  [{barra:<25}]")

    # 7. Inferencia en Escenarios Contrastados
    print("\n-----------------------------------------------------------------")
    print("  PRUEBA DE INFERENCIA EN ESCENARIOS AGRONOMICOS")
    print("-----------------------------------------------------------------")
    # Escenario 1: Mediodía cálido y radiante
    tasa_dia = modelo.predecir_tasa(60.0, 31.5, 820.0, 13.5, 120.0)
    tiempo_dia = modelo.predecir_tiempo_al_umbral(60.0, 40.0, 31.5, 820.0, 13.5, 120.0)

    # Escenario 2: Medianoche fresca y oscura
    tasa_noche = modelo.predecir_tasa(60.0, 23.0, 20.0, 23.0, 600.0)
    tiempo_noche = modelo.predecir_tiempo_al_umbral(60.0, 40.0, 23.0, 20.0, 23.0, 600.0)

    print(f"  [13:30 Mediodia 31.5 C / 820 lux] : Tasa r = {tasa_dia:.2f}%/h | Tiempo a Hc (40%): {tiempo_dia:.0f} min")
    print(f"  [23:00 Noche     23.0 C /  20 lux] : Tasa r = {tasa_noche:.2f}%/h | Tiempo a Hc (40%): {tiempo_noche:.0f} min")

    print("\n=================================================================")
    print(f"  Modelo serializado exitosamente en: {modelo.model_path}")
    print("=================================================================\n")


if __name__ == "__main__":
    main()
