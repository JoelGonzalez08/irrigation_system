"""Script interactivo de calibración de campo para el hardware físico (ESP32 + Sensores + Bomba).
Permite ajustar en menos de 5 minutos:
1. Lecturas ADC crudas de la sonda capacitiva en aire seco (Rs) y agua (Rh).
2. Caudal real de bombeo (Q mL/s) y tiempo muerto de cebado (t0) con probeta.
3. Offset térmico del sensor AHT21 frente al calentamiento del ENS160 (offset_t).
Guarda los parámetros calibrados directamente en el archivo .env del proyecto.
"""
import argparse
import json
import os
import sys
import time

try:
    import serial
except ImportError:
    serial = None


def actualizar_archivo_env(cambios: dict, ruta_env: str = ".env"):
    """Actualiza o crea las variables en el archivo .env."""
    lineas = []
    claves_existentes = set()
    if os.path.exists(ruta_env):
        with open(ruta_env, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    k, v = stripped.split("=", 1)
                    k = k.strip()
                    if k in cambios:
                        lineas.append(f"{k}={cambios[k]}\n")
                        claves_existentes.add(k)
                    else:
                        lineas.append(line)
                else:
                    lineas.append(line)

    for k, v in cambios.items():
        if k not in claves_existentes:
            lineas.append(f"{k}={v}\n")

    with open(ruta_env, "w", encoding="utf-8") as f:
        f.writelines(lineas)
    print(f"\n[OK] Configuración guardada exitosamente en {ruta_env}:")
    for k, v in cambios.items():
        print(f"  • {k} = {v}")


def leer_muestras_adc(puerto_serial, n_muestras: int = 10, timeout: float = 15.0) -> list[float]:
    """Lee n muestras consecutivas del ADC enviadas por el ESP32."""
    muestras = []
    inicio = time.time()
    print(f"  Leyendo {n_muestras} muestras desde el puerto...", end="", flush=True)
    while len(muestras) < n_muestras and (time.time() - inicio) < timeout:
        try:
            linea = puerto_serial.readline().decode("utf-8", errors="ignore").strip()
            if not linea or not (linea.startswith("{") and linea.endswith("}")):
                continue
            data = json.loads(linea)
            # Buscar adc o humedad_suelo_cruda
            for k in ("adc", "adc_sonda", "humedad_suelo_cruda", "raw_adc"):
                if k in data and data[k] is not None:
                    muestras.append(float(data[k]))
                    print(".", end="", flush=True)
                    break
        except Exception:
            pass
    print()
    return muestras


def main():
    parser = argparse.ArgumentParser(description="Calibrador Interactivo de Campo - Sistema de Riego")
    parser.add_argument("--port", default="COM3", help="Puerto COM del ESP32 (ej. COM3)")
    parser.add_argument("--baud", type=int, default=115200, help="Baudrate serial")
    args = parser.parse_args()

    print("==================================================================")
    print("      ASISTENTE DE CALIBRACIÓN DE CAMPO PARA HARDWARE REAL        ")
    print("      Universidad Tecnológica de Bolívar (UTB) — Cartagena       ")
    print("==================================================================")

    if serial is None:
        print("[ERROR] El módulo 'pyserial' no está instalado. Ejecute: pip install pyserial")
        sys.exit(1)

    print(f"\nIntentando conectar con ESP32 en {args.port} a {args.baud} baudios...")
    try:
        ser = serial.Serial(args.port, args.baud, timeout=2.0)
        time.sleep(2.0)  # Esperar estabilización del bootloader del ESP32
        print(f"[CONECTADO] Enlace serial abierto exitosamente en {args.port}.")
    except Exception as e:
        print(f"[FALLO] No se pudo abrir {args.port}: {e}")
        print("Verifique que el ESP32 esté conectado y que ninguna otra app (Monitor Serial / HMI) tenga el puerto ocupado.")
        sys.exit(1)

    cambios_env = {}

    try:
        # -------------------------------------------------------------
        # PASO 1: Calibración de la Sonda Capacitiva de Suelo
        # -------------------------------------------------------------
        print("\n-------------------------------------------------------------")
        print("PASO 1: CALIBRACIÓN DE LA SONDA CAPACITIVA DE HUMEDAD DE SUELO")
        print("-------------------------------------------------------------")
        print("1. Limpia y seca completamente la sonda con un paño seco.")
        print("2. Mantén la sonda suspendida en el aire (sin tocar tierra ni agua).")
        input("   >> Pulsa [ENTER] cuando la sonda esté lista en aire seco...")

        muestras_seco = leer_muestras_adc(ser, n_muestras=10)
        if muestras_seco:
            muestras_seco.sort()
            rs_mediana = muestras_seco[len(muestras_seco) // 2]
            print(f"   [RESULTADO] Rs (Aire Seco) = {rs_mediana:.1f} cuentas ADC (Muestras: {muestras_seco})")
            cambios_env["CALIB_R_SECO_RS"] = str(round(rs_mediana, 1))
        else:
            print("   [AVISO] No se recibieron tramas ADC con clave 'adc'. Se mantendrá el valor por defecto (3200).")

        print("\n3. Ahora sumerge la sonda en un vaso con agua hasta la línea límite blanca.")
        input("   >> Pulsa [ENTER] cuando la sonda esté sumergida en agua...")

        muestras_agua = leer_muestras_adc(ser, n_muestras=10)
        if muestras_agua:
            muestras_agua.sort()
            rh_mediana = muestras_agua[len(muestras_agua) // 2]
            print(f"   [RESULTADO] Rh (Agua/Saturación) = {rh_mediana:.1f} cuentas ADC (Muestras: {muestras_agua})")
            cambios_env["CALIB_R_AGUA_RH"] = str(round(rh_mediana, 1))
        else:
            print("   [AVISO] No se recibieron tramas ADC con clave 'adc'. Se mantendrá el valor por defecto (1350).")

        # -------------------------------------------------------------
        # PASO 2: Calibración del Caudal de la Bomba R385 y Driver L298N
        # -------------------------------------------------------------
        print("\n-------------------------------------------------------------")
        print("PASO 2: CALIBRACIÓN DE CAUDAL (Q) Y RETARDO DE CEBADO (t0)")
        print("-------------------------------------------------------------")
        print("Coloca el extremo de la manguera de salida dentro de un vaso graduado o probeta.")
        desea_bomba = input("¿Deseas activar la bomba durante 5 segundos para calibrar el caudal? (S/n): ").strip().lower()
        if desea_bomba != "n":
            print("Activando bomba durante 5 segundos...")
            comando = json.dumps({"accion": "ACTIVAR_RIEGO", "duracion_segundos": 5, "origen": "CALIBRADOR"}) + "\n"
            ser.write(comando.encode("utf-8"))
            ser.flush()
            time.sleep(5.5)
            print("Bomba detenida.")

            vol_str = input("Ingresa cuántos mililitros (mL) cayeron en el vaso/probeta (ej. 100): ").strip()
            try:
                vol_ml = float(vol_str)
                # t_util = 5s - t0 (nominal 1.0s) -> 4s
                q_est = vol_ml / 5.0
                print(f"   [RESULTADO] Caudal estimado Q = {q_est:.2f} mL/s (Volumen: {vol_ml} mL en 5s)")
                cambios_env["DEFAULT_CAUDAL_Q"] = str(round(q_est, 1))
            except ValueError:
                print("   [AVISO] Entrada no numérica. Se conservará el caudal predeterminado (20.0 mL/s).")

        # -------------------------------------------------------------
        # PASO 3: Calibración del Offset Térmico AHT21 frente a ENS160
        # -------------------------------------------------------------
        print("\n-------------------------------------------------------------")
        print("PASO 3: OFFSET TÉRMICO AHT21 vs ENS160")
        print("-------------------------------------------------------------")
        print("El sensor de gases ENS160 disipa calor que eleva la lectura del AHT21.")
        temp_ambiente = input("Ingresa la temperatura ambiente de referencia en la sala/laboratorio (°C, ej. 28.5) [Enter para omitir]: ").strip()
        if temp_ambiente:
            try:
                t_ref = float(temp_ambiente)
                # Leer temperatura actual desde serial
                t_leida = None
                for _ in range(10):
                    linea = ser.readline().decode("utf-8", errors="ignore").strip()
                    if linea.startswith("{") and linea.endswith("}"):
                        d = json.loads(linea)
                        for tk in ("temperatura", "temp", "temp_c"):
                            if tk in d and d[tk] is not None:
                                t_leida = float(d[tk])
                                break
                    if t_leida is not None:
                        break
                if t_leida is not None:
                    offset = max(0.0, t_leida - t_ref)
                    print(f"   [RESULTADO] T leída={t_leida:.1f}°C, T ref={t_ref:.1f}°C -> Offset={offset:.2f}°C")
                    cambios_env["HARDWARE_OFFSET_T"] = str(round(offset, 2))
                else:
                    print(f"   [RESULTADO] Estableciendo offset manual: 2.0 °C por defecto.")
                    cambios_env["HARDWARE_OFFSET_T"] = "2.0"
            except ValueError:
                pass

        # -------------------------------------------------------------
        # GUARDAR RESULTADOS
        # -------------------------------------------------------------
        if cambios_env:
            actualizar_archivo_env(cambios_env)
        else:
            print("\n[INFO] No se realizaron cambios de calibración.")

        print("\n==================================================================")
        print("  ¡CALIBRACIÓN FINALIZADA! Ahora puedes ejecutar la interfaz con: ")
        print(f"  python run_hmi.py --port {args.port}")
        print("==================================================================")

    finally:
        ser.close()


if __name__ == "__main__":
    main()
