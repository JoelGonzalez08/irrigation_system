/**
 * ============================================================================
 * Sistema IoT de Riego Predictivo para Cultivos Bajo Cubierta
 * Firmware del Microcontrolador ESP32 (Capa de Hardware y Campo)
 * 
 * Funcionalidades:
 * - Adquisición no bloqueante con millis() de sensores:
 *     * Humedad de suelo capacitivo analógico (Ecuación 1, ADC 12 bits)
 *     * Temperatura y humedad relativa del aire (DHT22)
 *     * Radiación lumínica (LDR con divisor resistivo)
 * - Transmisión M2M vía Wi-Fi y MQTT (Mosquitto)
 * - Enlace de contingencia mediante puerto Serial USB (115200 baudios)
 * - Temporizador de seguridad autónomo en hardware para corte de bomba
 * ============================================================================
 */

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <DHT.h>

// --- CONFIGURACIÓN DE PINES (PINOUT) ---
#define PIN_SENSOR_SUELO     34   // ADC1_CH6 (Sensor capacitivo)
#define PIN_SENSOR_DHT        4   // Digital (DHT22)
#define PIN_SENSOR_LDR       32   // ADC1_CH4 (Divisor de tensión LDR)
#define PIN_RELE_BOMBA       26   // Salida digital (Módulo relé / optoacoplador)
#define PIN_LED_ESTADO        2   // LED integrado indicador de estado

// --- CONSTANTES DE CALIBRACIÓN Y PARÁMETROS (Tabla 5 y Ecuación 1) ---
const float RS_AIRE_SECO        = 3200.0; // Lectura ADC en aire seco (0% humedad)
const float RH_AGUA_SATURACION  = 1350.0; // Lectura ADC en agua/saturación (100% humedad)
const char* ZONA_ID             = "ZONA-01";
const char* NODO_ID             = "ESP32-CAMPO-01";

// --- CREDENCIALES WI-FI Y BROKER MQTT ---
const char* WIFI_SSID           = "WIFI_CULTIVO";
const char* WIFI_PASSWORD       = "password123";
const char* MQTT_SERVER         = "192.168.1.100"; // IP del servidor o broker local
const int   MQTT_PORT           = 1883;
const char* MQTT_TOPIC_TELEMETRY = "sensores/1";
const char* MQTT_TOPIC_COMMAND   = "v1/irrigation/ESP32-CAMPO-01/command";
const char* MQTT_TOPIC_CMD_ZONA  = "v1/irrigation/ZONA-01/command";
const char* MQTT_TOPIC_CMD_ZONA1 = "v1/irrigation/1/command";

// --- OBJETOS DE HARDWARE Y RED ---
#define DHTTYPE DHT22
DHT dht(PIN_SENSOR_DHT, DHTTYPE);
WiFiClient espClient;
PubSubClient mqttClient(espClient);

// --- VARIABLES DE CONTROL TEMPORAL (Non-blocking millis) ---
unsigned long ultimoMuestreoMillis = 0;
const unsigned long INTERVALO_MUESTREO_MS = 5000; // Muestreo cada 5 segundos

// --- TEMPORIZADOR DE SEGURIDAD AUTÓNOMO DE LA BOMBA (INTERLOCK) ---
bool bombaActiva = false;
unsigned long tiempoFinRiego = 0;
const unsigned long LIMITE_MAX_SEGURIDAD_MS = 60000; // 60 segundos máximo continuo

// --- DECLARACIÓN DE FUNCIONES ---
void conectarWifi();
void conectarMqtt();
void callbackMqtt(char* topic, byte* payload, unsigned int length);
float calcularHumedadSuelo(int adcRaw);
void realizarMuestreoYPublicar();
void procesarComando(const String& jsonComando);
void encenderBomba(unsigned int duracionSegundos);
void apagarBomba();

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n[ESP32] Iniciando Firmware del Sistema IoT de Riego Predictivo...");

    // Configurar pines
    pinMode(PIN_RELE_BOMBA, OUTPUT);
    pinMode(PIN_LED_ESTADO, OUTPUT);
    digitalWrite(PIN_RELE_BOMBA, LOW); // Relé apagado por defecto
    digitalWrite(PIN_LED_ESTADO, LOW);

    // Inicializar sensores
    analogReadResolution(12); // ADC de 12 bits (0 a 4095)
    dht.begin();

    // Configuración MQTT
    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(callbackMqtt);

    // Conectar a red inalámbrica
    conectarWifi();
    Serial.println("[ESP32] Hardware inicializado correctamente.");
}

void loop() {
    // 1. Gestión de conexiones de red
    if (WiFi.status() == WL_CONNECTED) {
        if (!mqttClient.connected()) {
            conectarMqtt();
        }
        mqttClient.loop();
    }

    // 2. Escucha de contingencia en puerto Serial USB
    if (Serial.available()) {
        String comandoSerial = Serial.readStringUntil('\n');
        comandoSerial.trim();
        if (comandoSerial.startsWith("{") && comandoSerial.endsWith("}")) {
            procesarComando(comandoSerial);
        }
    }

    // 3. Temporizador de seguridad de corte autónomo de la bomba
    if (bombaActiva && millis() >= tiempoFinRiego) {
        apagarBomba();
        Serial.println("[ESP32] Temporizador de seguridad cumplido. Bomba apagada automáticamente.");
    }

    // 4. Ciclo de adquisición y telemetría no bloqueante
    if (millis() - ultimoMuestreoMillis >= INTERVALO_MUESTREO_MS) {
        ultimoMuestreoMillis = millis();
        realizarMuestreoYPublicar();
    }
}

/**
 * Ecuación (1): H = min(100, max(0, 100 * (Rs - R) / (Rs - Rh)))
 */
float calcularHumedadSuelo(int adcRaw) {
    float numerador = RS_AIRE_SECO - (float)adcRaw;
    float denominador = RS_AIRE_SECO - RH_AGUA_SATURACION;
    if (denominador == 0) return 0.0;

    float h = 100.0 * (numerador / denominador);
    if (h < 0.0) h = 0.0;
    if (h > 100.0) h = 100.0;
    return h;
}

void realizarMuestreoYPublicar() {
    // 1. Lecturas analógicas y digitales
    int adcRawSuelo = analogRead(PIN_SENSOR_SUELO);
    float humedadSuelo = calcularHumedadSuelo(adcRawSuelo);

    float temp = dht.readTemperature();
    float humAmbiente = dht.readHumidity();

    int adcRawLdr = analogRead(PIN_SENSOR_LDR);
    float luzNormalizada = (float)adcRawLdr / 4095.0; // Normalizado [0.0, 1.0]

    // Manejo de lecturas erróneas del DHT22
    if (isnan(temp)) temp = 25.0;
    if (isnan(humAmbiente)) humAmbiente = 60.0;

    // 2. Construir payload JSON compacto oficial (Código 1, Sección 10.1)
    StaticJsonDocument<256> docCompacto;
    docCompacto["zona_id"] = ZONA_ID;
    docCompacto["sensor"] = "humedad_suelo";
    docCompacto["valor"] = round(humedadSuelo * 10.0) / 10.0;
    docCompacto["unidad"] = "%";
    docCompacto["adc"] = adcRawSuelo;

    char bufferMqtt[256];
    serializeJson(docCompacto, bufferMqtt);

    // 3. Publicación vía MQTT
    if (mqttClient.connected()) {
        mqttClient.publish(MQTT_TOPIC_TELEMETRY, bufferMqtt);
    }

    // 4. Espejo simultáneo por puerto Serial USB (Contingencia pyserial)
    Serial.println(bufferMqtt);

    // 5. Publicar paquete agrupado complementario
    StaticJsonDocument<320> docAgrupado;
    docAgrupado["nodo_id"] = NODO_ID;
    docAgrupado["zona_id"] = ZONA_ID;
    docAgrupado["temperatura"] = round(temp * 10.0) / 10.0;
    docAgrupado["humedad_ambiente"] = round(humAmbiente * 10.0) / 10.0;
    docAgrupado["humedad_suelo"] = round(humedadSuelo * 10.0) / 10.0;
    docAgrupado["adc"] = adcRawSuelo;
    docAgrupado["luminosidad"] = round(luzNormalizada * 100.0) / 100.0;
    docAgrupado["bomba_activa"] = bombaActiva;
    docAgrupado["rssi_dbm"] = WiFi.RSSI();

    char bufferAgrupado[320];
    serializeJson(docAgrupado, bufferAgrupado);
    Serial.println(bufferAgrupado); // Espejo agrupado multivariable por Serial USB
    if (mqttClient.connected()) {
        mqttClient.publish("v1/irrigation/ESP32-CAMPO-01/telemetry", bufferAgrupado);
    }
}

void callbackMqtt(char* topic, byte* payload, unsigned int length) {
    String mensaje = "";
    for (unsigned int i = 0; i < length; i++) {
        mensaje += (char)payload[i];
    }
    Serial.print("[ESP32] Comando MQTT recibido: ");
    Serial.println(mensaje);
    procesarComando(mensaje);
}

void procesarComando(const String& jsonComando) {
    StaticJsonDocument<256> doc;
    DeserializationError error = deserializeJson(doc, jsonComando);
    if (error) {
        Serial.print("[ESP32] Error parseando comando JSON: ");
        Serial.println(error.c_str());
        return;
    }

    String accion = doc["accion"] | "";
    unsigned int duracion = doc["duracion_segundos"] | 10;

    if (accion.equalsIgnoreCase("ACTIVAR_RIEGO") || accion.equalsIgnoreCase("REGAR")) {
        encenderBomba(duracion);
    } else if (accion.equalsIgnoreCase("DETENER_RIEGO")) {
        apagarBomba();
    } else if (accion.equalsIgnoreCase("CALIBRAR")) {
        realizarMuestreoYPublicar();
    } else if (accion.equalsIgnoreCase("REINICIAR")) {
        apagarBomba();
        ESP.restart();
    }
}

void encenderBomba(unsigned int duracionSegundos) {
    unsigned long duracionMs = duracionSegundos * 1000UL;
    if (duracionMs > LIMITE_MAX_SEGURIDAD_MS) {
        duracionMs = LIMITE_MAX_SEGURIDAD_MS;
    }

    digitalWrite(PIN_RELE_BOMBA, HIGH); // Activar relé
    digitalWrite(PIN_LED_ESTADO, HIGH);
    bombaActiva = true;
    tiempoFinRiego = millis() + duracionMs;

    Serial.print("[ESP32] BOMBA ACTIVADA por ");
    Serial.print(duracionSegundos);
    Serial.println(" segundos.");
}

void apagarBomba() {
    digitalWrite(PIN_RELE_BOMBA, LOW); // Cortar relé
    digitalWrite(PIN_LED_ESTADO, LOW);
    bombaActiva = false;
    tiempoFinRiego = 0;
    Serial.println("[ESP32] BOMBA DESACTIVADA.");
}

void conectarWifi() {
    if (WiFi.status() == WL_CONNECTED) return;
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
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
    int intentos = 0;
    while (!mqttClient.connected() && intentos < 3) {
        Serial.print("[ESP32] Conectando a Broker MQTT...");
        if (mqttClient.connect(NODO_ID)) {
            Serial.println(" ¡Conectado!");
            mqttClient.subscribe(MQTT_TOPIC_COMMAND);
            mqttClient.subscribe(MQTT_TOPIC_CMD_ZONA);
            mqttClient.subscribe(MQTT_TOPIC_CMD_ZONA1);
        } else {
            Serial.print(" Fallo, rc=");
            Serial.print(mqttClient.state());
            Serial.println(" Reintentando en 2s...");
            delay(2000);
            intentos++;
        }
    }
}
