# ============================================================================
# Sistema IoT de Riego Predictivo - Nodo de campo ESP32 (MicroPython)
#
#   Sonda capacitiva de suelo ............ GPIO 34 (ADC1)
#   AHT21 + ENS160 / VEML7700 ............ I2C SDA 21 / SCL 22
#   L298N + JGA25-370 (sin encoder) ...... ENA 25 (PWM), IN1 26, IN2 27
#
# Telemetría cada 5 s por MQTT y por USB (print), mismos JSON que espera el
# servidor (serial_client.py / mqtt_client.py). Comandos por MQTT o por una
# línea JSON enviada al puerto USB.
# ============================================================================
import gc
import json
import select
import sys
import time

import network
from machine import ADC, I2C, Pin, reset

import config as C
from motor_l298n import Bomba, potencia_para_rpm, rpm_estimadas

try:
    from umqtt.simple import MQTTClient
except ImportError:
    MQTTClient = None
    print("[ESP32] umqtt.simple no disponible: solo modo serial. Instálalo con mip.install('umqtt.simple')")


# ---------------------------------------------------------------------------
# Hardware
# ---------------------------------------------------------------------------
bomba = Bomba()  # primero: deja el motor parado

adc = ADC(Pin(C.PIN_ADC))
adc.atten(ADC.ATTN_11DB)  # rango 0–3.3 V
try:
    adc.width(ADC.WIDTH_12BIT)
except AttributeError:
    pass

i2c = I2C(0, sda=Pin(C.PIN_SDA), scl=Pin(C.PIN_SCL), freq=100000)
print("[I2C] Dispositivos:", [hex(a) for a in i2c.scan()])


def _iniciar(nombre, fabrica):
    try:
        s = fabrica()
        print("[I2C] %s OK" % nombre)
        return s
    except Exception as e:
        print("[I2C] %s NO disponible: %s" % (nombre, e))
        return None


from aht21 import AHT21
from ens160 import ENS160
from veml7700 import VEML7700

aht = _iniciar("AHT21", lambda: AHT21(i2c))
ens = _iniciar("ENS160 (datos válidos tras ~3 min)", lambda: ENS160(i2c))
veml = _iniciar("VEML7700", lambda: VEML7700(i2c))

print("[MOTOR] JGA25-370 %.0f rpm @%.0fV, V_eff máx %.1f V -> ~%.1f rpm estimadas al 100%%"
      % (C.RPM_VACIO_NOMINAL, C.V_NOMINAL_MOTOR, C.V_FUENTE - C.CAIDA_L298N, rpm_estimadas(100)))


# ---------------------------------------------------------------------------
# Sonda de suelo
# ---------------------------------------------------------------------------
def humedad_suelo(adc_raw):
    """Ecuación F01: H = clip(100·(Rs − R)/(Rs − Rh), 0, 100)."""
    den = C.RS_AIRE_SECO - C.RH_AGUA_SATURACION
    if den == 0:
        return 0.0
    return min(100.0, max(0.0, 100.0 * (C.RS_AIRE_SECO - adc_raw) / den))


def leer_adc_mediana():
    """C02: mediana de una ráfaga de muestras (rechaza picos del motor)."""
    m = []
    for _ in range(C.MUESTRAS_ADC):
        m.append(adc.read_u16() >> 4)  # read_u16 (calibrado) llevado a 12 bits
        time.sleep_us(500)
    m.sort()
    n = len(m)
    return (m[n // 2 - 1] + m[n // 2]) // 2


def r1(x):
    return round(x * 10) / 10


# ---------------------------------------------------------------------------
# Red
# ---------------------------------------------------------------------------
wlan = network.WLAN(network.STA_IF)
mqtt = None
t_ultimo_intento_red = time.ticks_add(time.ticks_ms(), -C.INTERVALO_REINTENTO_RED_MS)


def conectar_wifi(bloqueante):
    if not C.WIFI_SSID:
        return  # modo solo USB
    wlan.active(True)
    if wlan.isconnected():
        return
    try:
        wlan.connect(C.WIFI_SSID, C.WIFI_PASSWORD)
    except OSError:
        pass  # ya hay un intento en curso
    if not bloqueante:
        return
    print("[ESP32] Conectando a Wi-Fi", end="")
    for _ in range(20):
        if wlan.isconnected():
            break
        time.sleep_ms(500)
        print(".", end="")
    if wlan.isconnected():
        print(" ¡Conectado! IP:", wlan.ifconfig()[0])
    else:
        print(" Fallo Wi-Fi. Operando en modo serial.")


def conectar_mqtt():
    global mqtt
    if MQTTClient is None:
        return
    print("[ESP32] Conectando a broker MQTT %s..." % C.MQTT_SERVER)
    try:
        cli = MQTTClient(C.NODO_ID, C.MQTT_SERVER, port=C.MQTT_PORT, keepalive=60)
        cli.set_callback(lambda topic, msg: procesar_comando(msg))
        cli.connect()
        for t in C.MQTT_TOPICS_COMANDO:
            cli.subscribe(t)
        mqtt = cli
        print("[ESP32] MQTT ¡Conectado!")
    except Exception as e:
        mqtt = None
        print("[ESP32] MQTT fallo (%s). Reintento en %d s." % (e, C.INTERVALO_REINTENTO_RED_MS // 1000))


def publicar(topic, texto):
    global mqtt
    if mqtt is None:
        return
    try:
        mqtt.publish(topic, texto)
    except Exception as e:
        print("[ESP32] MQTT desconectado:", e)
        mqtt = None


# ---------------------------------------------------------------------------
# Telemetría
# ---------------------------------------------------------------------------
def muestrear_y_publicar():
    # C15: no leer el suelo con el motor girando ni durante la guarda posterior
    suelo_ok = (not bomba.activa) and time.ticks_diff(
        time.ticks_ms(), bomba.t_ultimo_apagado) >= C.GUARDA_ADC_POST_BOMBA_MS
    adc_raw = None
    hum_suelo = None
    if suelo_ok:
        adc_raw = leer_adc_mediana()
        hum_suelo = humedad_suelo(adc_raw)

    temp = hr = None
    if aht:
        try:
            temp, hr = aht.leer()
        except Exception as e:
            print("[I2C] Error AHT21:", e)

    lux = None
    if veml:
        try:
            lux = veml.leer_lux()
        except Exception as e:
            print("[I2C] Error VEML7700:", e)

    ens_datos = None
    if ens:
        try:
            if temp is not None:
                ens.compensar(temp, hr)
            aqi, tvoc, eco2, validez = ens.leer()
            if validez == 0 and 1 <= aqi <= 5:
                ens_datos = (aqi, tvoc, eco2)
        except Exception as e:
            print("[I2C] Error ENS160:", e)

    # Trama compacta (Código 1, Sección 10.1)
    if suelo_ok:
        compacta = json.dumps({
            "zona_id": C.ZONA_ID, "sensor": "humedad_suelo",
            "valor": r1(hum_suelo), "unidad": "%", "adc": adc_raw,
        })
        publicar(C.MQTT_TOPIC_TELEMETRY, compacta)
        print(compacta)

    # Trama agrupada multivariable
    d = {"nodo_id": C.NODO_ID, "zona_id": C.ZONA_ID}
    if temp is not None:
        d["temperatura"] = r1(temp)
        d["humedad_ambiente"] = r1(hr)
    if suelo_ok:
        d["humedad_suelo"] = r1(hum_suelo)
        d["adc"] = adc_raw
    if lux is not None:
        d["luminosidad"] = r1(lux)
        d["unidad_luminosidad"] = "lx"
    if ens_datos:
        d["aqi"], d["tvoc"], d["eco2"] = ens_datos
    d["bomba_activa"] = bomba.activa
    d["pwm_pct"] = bomba.potencia if bomba.activa else 0
    d["rpm_estimadas"] = r1(bomba.rpm_actuales())
    d["revoluciones_estimadas"] = r1(bomba.revoluciones)
    if C.ML_POR_REVOLUCION > 0:
        d["volumen_estimado_ml"] = r1(bomba.revoluciones * C.ML_POR_REVOLUCION)
    if wlan.isconnected():
        try:
            d["rssi_dbm"] = wlan.status("rssi")
        except Exception:
            pass
    agrupada = json.dumps(d)
    print(agrupada)
    publicar(C.MQTT_TOPIC_AGRUPADO, agrupada)


# ---------------------------------------------------------------------------
# Comandos
#   {"accion":"ACTIVAR_RIEGO","duracion_segundos":10}
#   {"accion":"ACTIVAR_RIEGO","duracion_segundos":10,"potencia_pct":70}
#   {"accion":"ACTIVAR_RIEGO","duracion_segundos":10,"rpm_objetivo":60}
#   {"accion":"DETENER_RIEGO"} | {"accion":"CALIBRAR"} | {"accion":"REINICIAR"}
# ---------------------------------------------------------------------------
def procesar_comando(texto):
    try:
        cmd = json.loads(texto)
    except ValueError:
        print("[ESP32] Comando JSON inválido:", texto)
        return
    print("[ESP32] Comando recibido:", cmd)
    accion = str(cmd.get("accion", "")).upper()
    duracion = cmd.get("duracion_segundos", 10)

    if cmd.get("rpm_objetivo") is not None:
        potencia = potencia_para_rpm(float(cmd["rpm_objetivo"]))
    elif cmd.get("potencia_pct") is not None:
        potencia = max(0, min(100, int(cmd["potencia_pct"])))
    else:
        potencia = C.POTENCIA_DEFECTO

    if accion in ("ACTIVAR_RIEGO", "REGAR"):
        bomba.encender(duracion, potencia)
    elif accion == "DETENER_RIEGO":
        bomba.apagar()
    elif accion == "CALIBRAR":
        muestrear_y_publicar()
    elif accion == "REINICIAR":
        bomba.apagar()
        time.sleep_ms(100)
        reset()


# ---------------------------------------------------------------------------
# Bucle principal
# ---------------------------------------------------------------------------
def main():
    global t_ultimo_intento_red, mqtt
    conectar_wifi(True)

    poll = select.poll()
    poll.register(sys.stdin, select.POLLIN)
    t_muestreo = time.ticks_add(time.ticks_ms(), -C.INTERVALO_MUESTREO_MS)

    while True:
        ahora = time.ticks_ms()

        # 1. Red. No se intenta reconectar con la bomba encendida: connect() bloquea
        #    y retrasaría el corte por tiempo.
        if C.WIFI_SSID and not bomba.activa and time.ticks_diff(ahora, t_ultimo_intento_red) >= C.INTERVALO_REINTENTO_RED_MS:
            if not wlan.isconnected():
                t_ultimo_intento_red = ahora
                conectar_wifi(False)
            elif mqtt is None and MQTTClient is not None:
                t_ultimo_intento_red = ahora
                conectar_mqtt()
        if mqtt is not None:
            try:
                mqtt.check_msg()
            except Exception as e:
                print("[ESP32] MQTT desconectado:", e)
                mqtt = None

        # 2. Comandos por USB
        if poll.poll(0):
            linea = sys.stdin.readline().strip()
            if linea.startswith("{") and linea.endswith("}"):
                procesar_comando(linea)

        # 3. Bomba (kick, integración de vueltas, corte por tiempo)
        bomba.actualizar()

        # 4. Telemetría
        if time.ticks_diff(ahora, t_muestreo) >= C.INTERVALO_MUESTREO_MS:
            t_muestreo = ahora
            muestrear_y_publicar()
            gc.collect()

        time.sleep_ms(20)


try:
    main()
finally:
    bomba.apagar()  # Ctrl+C, excepción o reinicio: el motor nunca queda encendido
