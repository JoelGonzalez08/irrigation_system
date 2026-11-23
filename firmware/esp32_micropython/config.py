# ============================================================================
# Configuración del nodo de campo (MicroPython / ESP32)
# ============================================================================

# --- Pines ---
PIN_SDA = 21               # bus I2C por defecto del ESP32 (los dos módulos I2C van aquí)
PIN_SCL = 22
PIN_ADC = 34               # sensor de suelo (ADC1, compatible con Wi-Fi)
PIN_L298N_ENA = 25         # PWM de velocidad (quitar el jumper ENA del L298N)
PIN_L298N_IN1 = 26         # dirección
PIN_L298N_IN2 = 27         # dirección
PIN_LED = 2                # LED integrado

# --- Identidad ---
ZONA_ID = "ZONA-01"
NODO_ID = "ESP32-CAMPO-01"

# --- Red (opcional) ---
# Deja WIFI_SSID = "" para trabajar solo por cable USB con la HMI (run_hmi.py --port COMx).
# Con Wi-Fi + MQTT necesitas además Mosquitto instalado en el PC.
WIFI_SSID = ""
WIFI_PASSWORD = ""
MQTT_SERVER = "192.168.1.100"   # IP del PC con Mosquitto
MQTT_PORT = 1883
MQTT_TOPIC_TELEMETRY = "sensores/1"
MQTT_TOPIC_AGRUPADO = "v1/irrigation/ESP32-CAMPO-01/telemetry"
MQTT_TOPICS_COMANDO = (
    "v1/irrigation/ESP32-CAMPO-01/command",
    "v1/irrigation/ZONA-01/command",
    "v1/irrigation/1/command",
)

# --- Sonda de suelo (Ecuación F01) ---
# Medido con la placa real: read_u16 = 50000 al aire y 21000 en agua (/16 -> 12 bits)
RS_AIRE_SECO = 3125.0       # ADC en aire seco (0 %)
RH_AGUA_SATURACION = 1312.0 # ADC en agua (100 %)
MUESTRAS_ADC = 16           # C02: mediana de ráfaga
GUARDA_ADC_POST_BOMBA_MS = 10000  # C15

# --- Tiempos ---
INTERVALO_MUESTREO_MS = 5000
INTERVALO_REINTENTO_RED_MS = 15000
LIMITE_MAX_RIEGO_MS = 60000  # interlock: máximo 60 s continuos

# --- Motor JGA25-370 12 V / 200 rpm + L298N (modelo en lazo abierto, sin encoder) ---
V_FUENTE = 12.0             # tensión que alimenta el L298N
CAIDA_L298N = 2.0           # caída de los Darlington del L298N (F34)
V_NOMINAL_MOTOR = 12.0
RPM_VACIO_NOMINAL = 200.0   # rpm sin carga a 12 V
FACTOR_CARGA = 0.85         # rpm con bomba / rpm sin carga (calibrar contando vueltas)
V_ARRANQUE = 1.5            # tensión mínima para que gire con carga
ML_POR_REVOLUCION = 0.0     # mL por vuelta si la bomba es peristáltica (0 = desconocido)

PWM_FRECUENCIA_HZ = 2000    # el L298N es lento: 1–5 kHz
POTENCIA_DEFECTO = 100      # % si el comando no indica potencia
POTENCIA_MINIMA = 25        # % por debajo no arranca con carga
KICK_MS = 150               # pulso al 100 % para vencer la fricción estática
