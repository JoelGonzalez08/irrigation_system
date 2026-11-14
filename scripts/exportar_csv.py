"""Script utilitario para exportar las lecturas de telemetría y eventos de riego a CSV.
Permite analizar los datos experimentales de campo o adjuntarlos al informe de laboratorio.
"""
import argparse
import csv
import os
import sqlite3
import sys

from config import settings


def exportar_telemetria_csv(db_path: str = None, salida_csv: str = "data/telemetria_campo.csv"):
    ruta = db_path or settings.DB_OPERATIVA_PATH
    if not os.path.exists(ruta):
        print(f"[ERROR] No se encontró la base de datos operativa en: {ruta}")
        sys.exit(1)

    conn = sqlite3.connect(ruta)
    cursor = conn.cursor()

    # 1. Exportar lecturas de sensores
    cursor.execute("""
        SELECT fecha_hora, zona_id, sensor_id, tipo_variable, valor, unidad_medida
        FROM lecturas_sensor
        ORDER BY fecha_hora ASC
    """)
    filas = cursor.fetchall()

    os.makedirs(os.path.dirname(salida_csv) or ".", exist_ok=True)
    with open(salida_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["fecha_hora", "zona_id", "sensor_id", "tipo_variable", "valor", "unidad_medida"])
        writer.writerows(filas)

    print(f"[OK] Exportadas {len(filas)} lecturas de sensores a: {salida_csv}")

    # 2. Exportar eventos de riego
    salida_eventos = salida_csv.replace(".csv", "_eventos_riego.csv")
    cursor.execute("""
        SELECT fecha_hora, zona_id, duracion_segundos, volumen_ml, origen, exitoso, COALESCE(motivo, '')
        FROM eventos_riego
        ORDER BY fecha_hora ASC
    """)
    filas_eventos = cursor.fetchall()
    with open(salida_eventos, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["fecha_hora", "zona_id", "duracion_segundos", "volumen_ml", "origen", "exitoso", "motivo"])
        writer.writerows(filas_eventos)

    print(f"[OK] Exportados {len(filas_eventos)} eventos de riego a: {salida_eventos}")
    conn.close()


def main():
    parser = argparse.ArgumentParser(description="Exportador de telemetría a CSV")
    parser.add_argument("--db", default=None, help="Ruta a operativa.db")
    parser.add_argument("--out", default="data/telemetria_campo.csv", help="Ruta del archivo CSV de salida")
    args = parser.parse_args()

    exportar_telemetria_csv(db_path=args.db, salida_csv=args.out)


if __name__ == "__main__":
    main()
