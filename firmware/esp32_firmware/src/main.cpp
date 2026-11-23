/**
 * ============================================================================
 * Sistema IoT de Riego Predictivo para Cultivos Bajo Cubierta
 * Firmware del Microcontrolador ESP32 (Capa de Hardware y Campo)
 *
 * Hardware de la estación final:
 *   - Sonda capacitiva de humedad de suelo v1.2 ........ GPIO 34 (ADC1_CH6)
 *   - Combo AHT21 (0x38) + ENS160 (0x53/0x52) .......... I2C  SDA 21 / SCL 22
 *   - Luxómetro VEML7700 (0x10) ........................ I2C  SDA 21 / SCL 22
 *   - Driver L298N (canal A) + motor JGA25-370 (bomba) . ENA 25 (PWM), IN1 26, IN2 27
 *
 * El motor se usa SIN encoder: las RPM se estiman en lazo abierto con el
 * modelo de motor DC de imán permanente (ver sección "MODELO DEL MOTOR").
 *
 * Funcionalidades:
 *   - Adquisición no bloqueante con millis()
 *   - Mediana de ráfaga de 16 muestras ADC (C02) y guarda post-bombeo (C15)
 *   - Compensación T/HR del ENS160 con el AHT21
 *   - Transmisión M2M vía Wi-Fi + MQTT, espejo por Serial USB (115200 bps)
 *   - Arranque con "kick" y temporizador de seguridad autónomo de la bomba
 * ============================================================================
 */

#include <Arduino.h>
#include <WiFi.h>
#include <Wire.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Adafruit_AHTX0.h>
#include <Adafruit_VEML7700.h>

// ============================================================================
// PINOUT
// ============================================================================
#define PIN_SDA            21   // Bus I2C por defecto del ESP32 (AHT21+ENS160 y VEML7700)
#define PIN_SCL            22
#define PIN_ADC            34   // Sonda capacitiva de suelo (solo entrada, ADC1 -> compatible con Wi-Fi)
#define PIN_L298N_ENA      25   // PWM de velocidad (quitar el jumper ENA del L298N)
#define PIN_L298N_IN1      26   // Dirección
#define PIN_L298N_IN2      27   // Dirección
#define PIN_LED_ESTADO      2   // LED integrado

// ============================================================================
// CALIBRACIÓN SONDA DE SUELO (Ecuación F01)
// ============================================================================
const float RS_AIRE_SECO        = 3200.0; // Lectura ADC en aire seco (0 %)
const float RH_AGUA_SATURACION  = 1350.0; // Lectura ADC en agua (100 %)
const int   MUESTRAS_ADC        = 16;     // C02: mediana de ráfaga
const unsigned long GUARDA_ADC_POST_BOMBA_MS = 10000; // C15

// ============================================================================
// MODELO DEL MOTOR JGA25-370 + L298N (lazo abierto, sin encoder)
// ----------------------------------------------------------------------------
// Motor DC de imán permanente:  V = k·ω + I·R  ->  con carga (par) constante,
// la velocidad es lineal con la tensión aplicada a partir de una tensión
// mínima que vence la fricción / el par de la bomba:
//
//   V_eff = duty · (V_FUENTE − CAIDA_L298N)                       (F34)
//   rpm   = RPM_VACIO_NOMINAL · FACTOR_CARGA ·
//           (V_eff − V_ARRANQUE) / (V_NOMINAL − V_ARRANQUE)        si V_eff > V_ARRANQUE
//
// AJUSTA estas constantes a TU variante (la reductora cambia todo):
//   - RPM_VACIO_NOMINAL: la que dice la etiqueta/compra (ej. 12V 130RPM, 280RPM...).
//   - FACTOR_CARGA: rpm con bomba / rpm en vacío. Mídelo una vez con un
//     tacómetro o contando vueltas del eje 10 s a 100 % y ajusta.
//   - V_ARRANQUE: sube el PWM poco a poco desde 0 y anota a qué tensión
//     empieza a girar con la bomba cargada.
// ============================================================================
const float V_FUENTE            = 12.0;   // Tensión de la fuente que alimenta el L298N (12V)
const float CAIDA_L298N         = 2.0;    // Caída de los Darlington del L298N (F34)
const float V_NOMINAL_MOTOR     = 12.0;   // Tensión nominal del JGA25-370
const float RPM_VACIO_NOMINAL   = 200.0;  // JGA25-370 variante 12V / 200 rpm sin carga
const float FACTOR_CARGA        = 0.85;   // rpm con carga / rpm sin carga
const float V_ARRANQUE          = 1.5;    // Tensión mínima para que gire con carga
const float ML_POR_REVOLUCION   = 0.0;    // Si la bomba es peristáltica: mL por vuelta del eje (0 = desconocido)

const uint32_t PWM_FRECUENCIA_HZ  = 2000; // El L298N es bipolar y lento: 1–5 kHz va bien
const uint8_t  PWM_RESOLUCION     = 8;    // 0..255
const uint8_t  PWM_CANAL          = 0;    // Solo para el core Arduino-ESP32 2.x
const uint8_t  POTENCIA_DEFECTO   = 100;  // % de PWM si el comando no especifica
const uint8_t  POTENCIA_MINIMA    = 25;   // Por debajo el motor no arranca con carga
const unsigned long KICK_MS       = 150;  // Pulso al 100 % para vencer la fricción estática

// ============================================================================
// IDENTIDAD Y RED
// ============================================================================
const char* ZONA_ID             = "ZONA-01";
const char* NODO_ID             = "ESP32-CAMPO-01";

const char* WIFI_SSID           = "WIFI_CULTIVO";   // <-- CAMBIAR
const char* WIFI_PASSWORD       = "password123";    // <-- CAMBIAR
const char* MQTT_SERVER         = "192.168.1.100";  // <-- CAMBIAR: IP del PC con Mosquitto
const int   MQTT_PORT           = 1883;
const char* MQTT_TOPIC_TELEMETRY = "sensores/1";
const char* MQTT_TOPIC_AGRUPADO  = "v1/irrigation/ESP32-CAMPO-01/telemetry";
const char* MQTT_TOPIC_COMMAND   = "v1/irrigation/ESP32-CAMPO-01/command";
const char* MQTT_TOPIC_CMD_ZONA  = "v1/irrigation/ZONA-01/command";
const char* MQTT_TOPIC_CMD_ZONA1 = "v1/irrigation/1/command";

// ============================================================================
// OBJETOS Y ESTADO
// ============================================================================
WiFiClient espClient;
PubSubClient mqttClient(espClient);
Adafruit_AHTX0 aht;
Adafruit_VEML7700 veml;

bool ahtOk = false;
bool vemlOk = false;
bool ens160Ok = false;
uint8_t ens160Addr = 0x53;

unsigned long ultimoMuestreoMillis = 0;
const unsigned long INTERVALO_MUESTREO_MS = 5000;
unsigned long ultimoIntentoRedMillis = 0;
const unsigned long INTERVALO_REINTENTO_RED_MS = 15000;

// Bomba
bool bombaActiva = false;
unsigned long inicioRiegoMillis = 0;
unsigned long tiempoFinRiego = 0;
unsigned long finKickMillis = 0;
unsigned long ultimoApagadoMillis = 0;
bool kickEnCurso = false;
uint8_t potenciaObjetivoPct = 0;
float revolucionesAcumuladas = 0.0;   // Integración de las rpm estimadas del último riego
unsigned long ultimaIntegracionMillis = 0;
const unsigned long LIMITE_MAX_SEGURIDAD_MS = 60000; // 60 s máximo continuo

// ============================================================================
// DECLARACIONES
// ============================================================================
void conectarWifi(bool bloqueante);
void conectarMqtt();
void callbackMqtt(char* topic, byte* payload, unsigned int length);
float calcularHumedadSuelo(int adcRaw);
int leerAdcMediana();
void realizarMuestreoYPublicar();
void procesarComando(const String& jsonComando);
void encenderBomba(unsigned int duracionSegundos, uint8_t potenciaPct);
void apagarBomba();
void aplicarPwm(uint8_t pct);
float rpmEstimadas(uint8_t potenciaPct);
uint8_t potenciaParaRpm(float rpm);
void integrarRevoluciones();

bool ens160Begin();
void ens160Compensar(float tempC, float hr);
bool ens160Leer(uint8_t& aqi, uint16_t& tvoc, uint16_t& eco2, uint8_t& validez);

// ============================================================================
// SETUP / LOOP
// ============================================================================
void setup() {
    Serial.begin(115200);
    delay(300);
    Serial.println("\n[ESP32] Iniciando firmware de riego (L298N + JGA25-370, I2C AHT21/ENS160/VEML7700)...");

    // --- L298N: motor parado antes de cualquier otra cosa ---
    pinMode(PIN_L298N_IN1, OUTPUT);
    pinMode(PIN_L298N_IN2, OUTPUT);
    digitalWrite(PIN_L298N_IN1, LOW);
    digitalWrite(PIN_L298N_IN2, LOW);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcAttach(PIN_L298N_ENA, PWM_FRECUENCIA_HZ, PWM_RESOLUCION);
#else
    ledcSetup(PWM_CANAL, PWM_FRECUENCIA_HZ, PWM_RESOLUCION);
    ledcAttachPin(PIN_L298N_ENA, PWM_CANAL);
#endif
    aplicarPwm(0);

    pinMode(PIN_LED_ESTADO, OUTPUT);
    digitalWrite(PIN_LED_ESTADO, LOW);

    // --- ADC sonda de suelo ---
    analogReadResolution(12);
    analogSetPinAttenuation(PIN_ADC, ADC_11db); // Rango completo 0–3.3 V

    // --- Bus I2C ---
    Wire.begin(PIN_SDA, PIN_SCL);
    Wire.setClock(100000);

    ahtOk = aht.begin(&Wire);
    Serial.println(ahtOk ? "[I2C] AHT21 OK (0x38)" : "[I2C] AHT21 NO encontrado");

    vemlOk = veml.begin(&Wire);
    if (vemlOk) {
        veml.setGain(VEML7700_GAIN_1_8);
        veml.setIntegrationTime(VEML7700_IT_100MS);
    }
    Serial.println(vemlOk ? "[I2C] VEML7700 OK (0x10)" : "[I2C] VEML7700 NO encontrado");

    ens160Ok = ens160Begin();
    if (ens160Ok) {
        Serial.printf("[I2C] ENS160 OK (0x%02X) - calentando (~3 min para datos válidos)\n", ens160Addr);
    } else {
        Serial.println("[I2C] ENS160 NO encontrado");
    }

    Serial.printf("[MOTOR] Modelo: %.0f rpm vacío @%.1fV, V_eff máx=%.1fV -> %.1f rpm estimadas al 100%%\n",
                  RPM_VACIO_NOMINAL, V_NOMINAL_MOTOR, V_FUENTE - CAIDA_L298N, rpmEstimadas(100));

    // --- Red ---
    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(callbackMqtt);
    mqttClient.setBufferSize(512);
    conectarWifi(true);

    ultimoApagadoMillis = millis() - GUARDA_ADC_POST_BOMBA_MS; // Permite leer el suelo desde el arranque
    ultimoIntentoRedMillis = millis() - INTERVALO_REINTENTO_RED_MS; // Primer intento MQTT inmediato
    Serial.println("[ESP32] Hardware inicializado.");
}

void loop() {
    const unsigned long ahora = millis();

    // 1. Red (reintentos espaciados para no bloquear el control de la bomba)
    if (WiFi.status() == WL_CONNECTED) {
        if (!mqttClient.connected() && ahora - ultimoIntentoRedMillis >= INTERVALO_REINTENTO_RED_MS) {
            ultimoIntentoRedMillis = ahora;
            conectarMqtt();
        }
        mqttClient.loop();
    } else if (ahora - ultimoIntentoRedMillis >= INTERVALO_REINTENTO_RED_MS) {
        ultimoIntentoRedMillis = ahora;
        conectarWifi(false);
    }

    // 2. Comandos por Serial USB (contingencia)
    if (Serial.available()) {
        String comandoSerial = Serial.readStringUntil('\n');
        comandoSerial.trim();
        if (comandoSerial.startsWith("{") && comandoSerial.endsWith("}")) {
            procesarComando(comandoSerial);
        }
    }

    // 3. Bomba: fin del kick de arranque, integración de vueltas y corte por tiempo
    if (bombaActiva) {
        if (kickEnCurso && (long)(millis() - finKickMillis) >= 0) {
            kickEnCurso = false;
            aplicarPwm(potenciaObjetivoPct);
        }
        integrarRevoluciones();
        if ((long)(millis() - tiempoFinRiego) >= 0) {
            apagarBomba();
            Serial.println("[ESP32] Tiempo de riego cumplido. Bomba apagada automáticamente.");
        }
    }

    // 4. Telemetría
    if (millis() - ultimoMuestreoMillis >= INTERVALO_MUESTREO_MS) {
        ultimoMuestreoMillis = millis();
        realizarMuestreoYPublicar();
    }
}

// ============================================================================
// SONDA DE SUELO
// ============================================================================
/** Ecuación F01: H = clip(100 · (Rs − R) / (Rs − Rh), 0, 100) */
float calcularHumedadSuelo(int adcRaw) {
    float denominador = RS_AIRE_SECO - RH_AGUA_SATURACION;
    if (denominador == 0) return 0.0;
    float h = 100.0 * ((RS_AIRE_SECO - (float)adcRaw) / denominador);
    return constrain(h, 0.0f, 100.0f);
}

/** C02: mediana de una ráfaga de muestras para rechazar picos del motor. */
int leerAdcMediana() {
    int m[MUESTRAS_ADC];
    for (int i = 0; i < MUESTRAS_ADC; i++) {
        m[i] = analogRead(PIN_ADC);
        delayMicroseconds(500);
    }
    for (int i = 1; i < MUESTRAS_ADC; i++) { // inserción, n=16
        int v = m[i], j = i - 1;
        while (j >= 0 && m[j] > v) { m[j + 1] = m[j]; j--; }
        m[j + 1] = v;
    }
    return (m[MUESTRAS_ADC / 2 - 1] + m[MUESTRAS_ADC / 2]) / 2;
}

// ============================================================================
// TELEMETRÍA
// ============================================================================
void realizarMuestreoYPublicar() {
    // C15: no leer el suelo con el motor girando ni durante la guarda posterior
    bool sueloPermitido = !bombaActiva && (millis() - ultimoApagadoMillis >= GUARDA_ADC_POST_BOMBA_MS);
    int adcRaw = -1;
    float humedadSuelo = NAN;
    if (sueloPermitido) {
        adcRaw = leerAdcMediana();
        humedadSuelo = calcularHumedadSuelo(adcRaw);
    }

    float temp = NAN, humAmb = NAN;
    if (ahtOk) {
        sensors_event_t evHum, evTemp;
        if (aht.getEvent(&evHum, &evTemp)) {
            temp = evTemp.temperature;
            humAmb = evHum.relative_humidity;
        }
    }

    float lux = NAN;
    if (vemlOk) {
        lux = veml.readLux(VEML_LUX_AUTO);
    }

    uint8_t aqi = 0, validezEns = 3;
    uint16_t tvoc = 0, eco2 = 0;
    bool ensDatos = false;
    if (ens160Ok) {
        if (!isnan(temp) && !isnan(humAmb)) ens160Compensar(temp, humAmb);
        ensDatos = ens160Leer(aqi, tvoc, eco2, validezEns) && validezEns == 0;
    }

    // --- Trama compacta (Código 1, Sección 10.1) ---
    if (sueloPermitido) {
        JsonDocument docCompacto;
        docCompacto["zona_id"] = ZONA_ID;
        docCompacto["sensor"] = "humedad_suelo";
        docCompacto["valor"] = roundf(humedadSuelo * 10.0f) / 10.0f;
        docCompacto["unidad"] = "%";
        docCompacto["adc"] = adcRaw;
        char buf[256];
        serializeJson(docCompacto, buf, sizeof(buf));
        if (mqttClient.connected()) mqttClient.publish(MQTT_TOPIC_TELEMETRY, buf);
        Serial.println(buf);
    }

    // --- Trama agrupada multivariable ---
    JsonDocument doc;
    doc["nodo_id"] = NODO_ID;
    doc["zona_id"] = ZONA_ID;
    if (!isnan(temp))   doc["temperatura"] = roundf(temp * 10.0f) / 10.0f;
    if (!isnan(humAmb)) doc["humedad_ambiente"] = roundf(humAmb * 10.0f) / 10.0f;
    if (sueloPermitido) {
        doc["humedad_suelo"] = roundf(humedadSuelo * 10.0f) / 10.0f;
        doc["adc"] = adcRaw;
    }
    if (!isnan(lux) && lux >= 0) {
        doc["luminosidad"] = roundf(lux * 10.0f) / 10.0f;
        doc["unidad_luminosidad"] = "lx";
    }
    if (ensDatos) {
        doc["eco2"] = eco2;
        doc["tvoc"] = tvoc;
        doc["aqi"] = aqi;
    }
    doc["bomba_activa"] = bombaActiva;
    doc["pwm_pct"] = bombaActiva ? potenciaObjetivoPct : 0;
    doc["rpm_estimadas"] = roundf((bombaActiva ? rpmEstimadas(potenciaObjetivoPct) : 0.0f) * 10.0f) / 10.0f;
    doc["revoluciones_estimadas"] = roundf(revolucionesAcumuladas * 10.0f) / 10.0f;
    if (ML_POR_REVOLUCION > 0) {
        doc["volumen_estimado_ml"] = roundf(revolucionesAcumuladas * ML_POR_REVOLUCION * 10.0f) / 10.0f;
    }
    if (WiFi.status() == WL_CONNECTED) doc["rssi_dbm"] = WiFi.RSSI();

    char bufAgr[512];
    serializeJson(doc, bufAgr, sizeof(bufAgr));
    Serial.println(bufAgr);
    if (mqttClient.connected()) mqttClient.publish(MQTT_TOPIC_AGRUPADO, bufAgr);
}

// ============================================================================
// COMANDOS
// ============================================================================
void callbackMqtt(char* topic, byte* payload, unsigned int length) {
    String mensaje;
    mensaje.reserve(length);
    for (unsigned int i = 0; i < length; i++) mensaje += (char)payload[i];
    Serial.print("[ESP32] Comando MQTT recibido: ");
    Serial.println(mensaje);
    procesarComando(mensaje);
}

/**
 * {"accion":"ACTIVAR_RIEGO","duracion_segundos":10}
 * {"accion":"ACTIVAR_RIEGO","duracion_segundos":10,"potencia_pct":70}
 * {"accion":"ACTIVAR_RIEGO","duracion_segundos":10,"rpm_objetivo":60}
 * {"accion":"DETENER_RIEGO"} | {"accion":"CALIBRAR"} | {"accion":"REINICIAR"}
 */
void procesarComando(const String& jsonComando) {
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, jsonComando);
    if (error) {
        Serial.print("[ESP32] Error parseando comando JSON: ");
        Serial.println(error.c_str());
        return;
    }

    String accion = doc["accion"] | "";
    unsigned int duracion = doc["duracion_segundos"] | 10;

    uint8_t potencia = POTENCIA_DEFECTO;
    if (!doc["rpm_objetivo"].isNull()) {
        potencia = potenciaParaRpm(doc["rpm_objetivo"].as<float>());
    } else if (!doc["potencia_pct"].isNull()) {
        potencia = (uint8_t)constrain(doc["potencia_pct"].as<int>(), 0, 100);
    }

    if (accion.equalsIgnoreCase("ACTIVAR_RIEGO") || accion.equalsIgnoreCase("REGAR")) {
        encenderBomba(duracion, potencia);
    } else if (accion.equalsIgnoreCase("DETENER_RIEGO")) {
        apagarBomba();
    } else if (accion.equalsIgnoreCase("CALIBRAR")) {
        realizarMuestreoYPublicar();
    } else if (accion.equalsIgnoreCase("REINICIAR")) {
        apagarBomba();
        delay(100);
        ESP.restart();
    }
}

// ============================================================================
// MOTOR / BOMBA (L298N canal A)
// ============================================================================
void aplicarPwm(uint8_t pct) {
    const uint32_t maxDuty = (1UL << PWM_RESOLUCION) - 1;
    uint32_t duty = (uint32_t)pct * maxDuty / 100UL;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcWrite(PIN_L298N_ENA, duty);
#else
    ledcWrite(PWM_CANAL, duty);
#endif
}

/** Modelo en lazo abierto: rpm estimadas en el eje de salida para un % de PWM. */
float rpmEstimadas(uint8_t potenciaPct) {
    float vEff = (potenciaPct / 100.0f) * (V_FUENTE - CAIDA_L298N);
    if (vEff <= V_ARRANQUE) return 0.0f;
    float rpm = RPM_VACIO_NOMINAL * FACTOR_CARGA * (vEff - V_ARRANQUE) / (V_NOMINAL_MOTOR - V_ARRANQUE);
    return max(0.0f, rpm);
}

/** Inversa del modelo: % de PWM necesario para unas rpm objetivo (saturado a 0–100 %). */
uint8_t potenciaParaRpm(float rpm) {
    if (rpm <= 0) return 0;
    float vEff = V_ARRANQUE + rpm * (V_NOMINAL_MOTOR - V_ARRANQUE) / (RPM_VACIO_NOMINAL * FACTOR_CARGA);
    float pct = 100.0f * vEff / (V_FUENTE - CAIDA_L298N);
    if (pct > 100.0f) {
        Serial.printf("[MOTOR] %.0f rpm no alcanzables; máximo estimado %.1f rpm\n", rpm, rpmEstimadas(100));
        pct = 100.0f;
    }
    return (uint8_t)ceilf(max(pct, (float)POTENCIA_MINIMA));
}

void integrarRevoluciones() {
    unsigned long ahora = millis();
    float dtMin = (ahora - ultimaIntegracionMillis) / 60000.0f;
    ultimaIntegracionMillis = ahora;
    // Durante el kick se asume la velocidad objetivo (la inercia del reductor es pequeña).
    revolucionesAcumuladas += rpmEstimadas(potenciaObjetivoPct) * dtMin;
}

void encenderBomba(unsigned int duracionSegundos, uint8_t potenciaPct) {
    if (potenciaPct == 0) {
        apagarBomba();
        return;
    }
    potenciaPct = max(potenciaPct, POTENCIA_MINIMA);

    unsigned long duracionMs = duracionSegundos * 1000UL;
    if (duracionMs > LIMITE_MAX_SEGURIDAD_MS) duracionMs = LIMITE_MAX_SEGURIDAD_MS;

    if (!bombaActiva) {
        revolucionesAcumuladas = 0.0;
        inicioRiegoMillis = millis();
    }
    ultimaIntegracionMillis = millis();
    potenciaObjetivoPct = potenciaPct;

    // Dirección fija: IN1 = HIGH, IN2 = LOW (invertir los cables del motor si gira al revés)
    digitalWrite(PIN_L298N_IN1, HIGH);
    digitalWrite(PIN_L298N_IN2, LOW);

    // Kick: 100 % breve para vencer fricción estática, luego la potencia objetivo
    if (!bombaActiva && potenciaPct < 100) {
        aplicarPwm(100);
        kickEnCurso = true;
        finKickMillis = millis() + KICK_MS;
    } else {
        aplicarPwm(potenciaPct);
        kickEnCurso = false;
    }

    digitalWrite(PIN_LED_ESTADO, HIGH);
    bombaActiva = true;
    tiempoFinRiego = millis() + duracionMs;

    Serial.printf("[ESP32] BOMBA ACTIVADA %lu s al %u%% PWM (~%.1f rpm estimadas)\n",
                  duracionMs / 1000UL, potenciaPct, rpmEstimadas(potenciaPct));
}

void apagarBomba() {
    if (bombaActiva) integrarRevoluciones();
    aplicarPwm(0);
    digitalWrite(PIN_L298N_IN1, LOW);   // Ambos LOW = motor libre (coast)
    digitalWrite(PIN_L298N_IN2, LOW);
    digitalWrite(PIN_LED_ESTADO, LOW);
    if (bombaActiva) {
        ultimoApagadoMillis = millis();
        Serial.printf("[ESP32] BOMBA DESACTIVADA tras %.1f s (~%.1f revoluciones estimadas)\n",
                      (millis() - inicioRiegoMillis) / 1000.0f, revolucionesAcumuladas);
    }
    bombaActiva = false;
    kickEnCurso = false;
    tiempoFinRiego = 0;
}

// ============================================================================
// ENS160 (driver mínimo por registros, sin librería externa)
// ============================================================================
#define ENS160_REG_PART_ID      0x00
#define ENS160_REG_OPMODE       0x10
#define ENS160_REG_TEMP_IN      0x13
#define ENS160_REG_RH_IN        0x15
#define ENS160_REG_STATUS       0x20
#define ENS160_REG_DATA_AQI     0x21
#define ENS160_REG_DATA_TVOC    0x22
#define ENS160_REG_DATA_ECO2    0x24
#define ENS160_OPMODE_RESET     0xF0
#define ENS160_OPMODE_IDLE      0x01
#define ENS160_OPMODE_STANDARD  0x02

static bool i2cEscribir(uint8_t addr, uint8_t reg, const uint8_t* datos, uint8_t n) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    for (uint8_t i = 0; i < n; i++) Wire.write(datos[i]);
    return Wire.endTransmission() == 0;
}

static bool i2cLeer(uint8_t addr, uint8_t reg, uint8_t* datos, uint8_t n) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(addr, n) != n) return false;
    for (uint8_t i = 0; i < n; i++) datos[i] = Wire.read();
    return true;
}

bool ens160Begin() {
    const uint8_t candidatos[] = {0x53, 0x52};
    for (uint8_t addr : candidatos) {
        uint8_t id[2];
        if (!i2cLeer(addr, ENS160_REG_PART_ID, id, 2)) continue;
        if ((id[0] | (id[1] << 8)) != 0x0160) continue;
        ens160Addr = addr;
        uint8_t modo = ENS160_OPMODE_RESET;
        i2cEscribir(addr, ENS160_REG_OPMODE, &modo, 1);
        delay(20);
        modo = ENS160_OPMODE_IDLE;
        i2cEscribir(addr, ENS160_REG_OPMODE, &modo, 1);
        delay(20);
        modo = ENS160_OPMODE_STANDARD;
        return i2cEscribir(addr, ENS160_REG_OPMODE, &modo, 1);
    }
    return false;
}

void ens160Compensar(float tempC, float hr) {
    uint16_t t = (uint16_t)((tempC + 273.15f) * 64.0f);
    uint16_t h = (uint16_t)(hr * 512.0f);
    uint8_t datos[4] = {(uint8_t)(t & 0xFF), (uint8_t)(t >> 8), (uint8_t)(h & 0xFF), (uint8_t)(h >> 8)};
    i2cEscribir(ens160Addr, ENS160_REG_TEMP_IN, datos, 4);
}

/** validez: 0 = normal, 1 = calentando, 2 = arranque inicial (1ª hora), 3 = inválido */
bool ens160Leer(uint8_t& aqi, uint16_t& tvoc, uint16_t& eco2, uint8_t& validez) {
    uint8_t status;
    if (!i2cLeer(ens160Addr, ENS160_REG_STATUS, &status, 1)) return false;
    validez = (status >> 2) & 0x03;
    uint8_t d[5];
    if (!i2cLeer(ens160Addr, ENS160_REG_DATA_AQI, d, 5)) return false;
    aqi = d[0] & 0x07;
    tvoc = d[1] | (d[2] << 8);
    eco2 = d[3] | (d[4] << 8);
    return true;
}

// ============================================================================
// RED
// ============================================================================
void conectarWifi(bool bloqueante) {
    if (WiFi.status() == WL_CONNECTED) return;
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    if (!bloqueante) return; // En el loop solo se relanza; no se bloquea el control de la bomba
    Serial.print("[ESP32] Conectando a Wi-Fi ");
    int intentos = 0;
    while (WiFi.status() != WL_CONNECTED && intentos < 10) {
        delay(500);
        Serial.print(".");
        intentos++;
    }
    if (WiFi.status() == WL_CONNECTED) {
        Serial.println(" ¡Conectado! IP: " + WiFi.localIP().toString());
    } else {
        Serial.println(" Fallo Wi-Fi. Operando en modo serial.");
    }
}

void conectarMqtt() {
    Serial.print("[ESP32] Conectando a Broker MQTT...");
    if (mqttClient.connect(NODO_ID)) {
        Serial.println(" ¡Conectado!");
        mqttClient.subscribe(MQTT_TOPIC_COMMAND);
        mqttClient.subscribe(MQTT_TOPIC_CMD_ZONA);
        mqttClient.subscribe(MQTT_TOPIC_CMD_ZONA1);
    } else {
        Serial.printf(" Fallo, rc=%d. Reintento en %lu s.\n", mqttClient.state(), INTERVALO_REINTENTO_RED_MS / 1000UL);
    }
}
