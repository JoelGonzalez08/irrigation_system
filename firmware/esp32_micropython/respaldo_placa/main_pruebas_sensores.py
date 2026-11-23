# =====================================================================
# PLANTILLA UNIVERSAL DE LECTURA DE SENSORES - ESP32 + MicroPython
# Versión 2: envía las lecturas al PC (trama DATA:{json})
# ---------------------------------------------------------------------
# Adaptada a:
#   Sensor 1: placa ENS160 + AHT21 (I2C)  -> temp, humedad, AQI, TVOC, eCO2
#   Sensor 2: VEML7700 (I2C) + humedad de suelo capacitivo v2 (ADC)
# Guarda este archivo en el ESP32 como main.py (se ejecuta al encender)
# Busca las marcas >>> CAMBIAR : son los únicos puntos a adaptar.
# Drivers incluidos aquí mismo: NO hace falta copiar nada a /lib.
# =====================================================================

from machine import Pin, I2C, ADC
import time
import json                               # para la trama al PC


# ---------------------------------------------------------------------
# 1) CONFIGURACIÓN GENERAL                                 >>> CAMBIAR
# ---------------------------------------------------------------------
SENSOR_ACTIVO = 3         # >>> CAMBIAR: 1 = ENS160+AHT21 | 2 = VEML7700+suelo | 3 = todos
NOMBRE_SENSOR = ("AHT21(+ENS160)", "VEML7700(+Suelo)", "Todos")[SENSOR_ACTIVO - 1]
INTERVALO_S   = 2          # >>> CAMBIAR: segundos entre lecturas
N_PROMEDIO    = 1          # >>> CAMBIAR: nº de lecturas a promediar
REINTENTOS    = 3          # nº de intentos si una lectura falla
PIN_LED       = 2          # LED integrado (en muchas placas es el GPIO 2)

PIN_SDA = 21               # bus I2C por defecto del ESP32 (los dos módulos I2C van aquí)
PIN_SCL = 22
PIN_ADC = 34               # sensor de suelo: usar GPIO 32-39 (ADC1; ADC2 no sirve con WiFi)

# Calibración del sensor de suelo (valor crudo read_u16, 0-65535)  >>> CAMBIAR
# Mide con MODO_PC = False: "suelo_raw" con el sensor al aire y luego en un vaso de agua.
SUELO_SECO   = 50000       # lectura al aire (seco = voltaje alto)
SUELO_MOJADO = 21000       # lectura sumergido hasta la línea límite

USAR_ENS160 = False        # >>> CAMBIAR: True solo si el ENS160 entrega datos (no ceros)
USAR_SUELO  = True        # >>> CAMBIAR: True solo con el sensor de suelo conectado (si no, el ADC lee ruido)
VERIFICAR_CRC_AHT = True   # si tu AHT21 da siempre "CRC" fallido, ponlo en False


# ---------------------------------------------------------------------
# 2) LIBRERÍA DEL SENSOR (drivers mínimos)                 >>> CAMBIAR
# ---------------------------------------------------------------------
class AHT21:
    """Temperatura y humedad. Dirección I2C fija 0x38."""
    DIR = 0x38

    def __init__(self, i2c):
        self.i2c = i2c
        time.sleep_ms(100)                          # arranque tras alimentar
        estado = self.i2c.readfrom(self.DIR, 1)[0]
        if (estado & 0x18) != 0x18:                 # no calibrado -> inicializar
            self.i2c.writeto(self.DIR, b"\xBE\x08\x00")
            time.sleep_ms(20)

    def leer(self):
        self.i2c.writeto(self.DIR, b"\xAC\x33\x00")  # disparar medición
        time.sleep_ms(80)
        for _ in range(5):
            d = self.i2c.readfrom(self.DIR, 7)
            if not d[0] & 0x80:                     # bit 7 = ocupado
                break
            time.sleep_ms(10)
        else:
            raise OSError("AHT21 ocupado")
        if VERIFICAR_CRC_AHT and self._crc(d[:6]) != d[6]:
            raise OSError("AHT21 CRC incorrecto")
        hum_raw  = (d[1] << 12) | (d[2] << 4) | (d[3] >> 4)
        temp_raw = ((d[3] & 0x0F) << 16) | (d[4] << 8) | d[5]
        temp = temp_raw * 200 / 1048576 - 50
        hum  = hum_raw * 100 / 1048576
        return temp, hum

    @staticmethod
    def _crc(datos):                                # CRC-8, polinomio 0x31, inicio 0xFF
        crc = 0xFF
        for b in datos:
            crc ^= b
            for _ in range(8):
                if crc & 0x80:
                    crc = ((crc << 1) ^ 0x31) & 0xFF
                else:
                    crc = (crc << 1) & 0xFF
        return crc


class ENS160:
    """Calidad de aire: AQI (1-5), TVOC (ppb), eCO2 (ppm). Dirección 0x53 o 0x52."""
    TEXTO_VALIDEZ = ("normal", "calentando (~3 min)",
                     "arranque inicial (~1 h, solo la 1a vez)", "salida inválida")

    def __init__(self, i2c, direccion):
        self.i2c, self.dir = i2c, direccion
        pid = self._leer16(0x00)
        if pid != 0x0160:
            raise OSError("ENS160 no encontrado (PART_ID=0x%04X)" % pid)
        # Secuencia de arranque: reset -> reposo -> estándar
        self.i2c.writeto_mem(self.dir, 0x10, b"\xF0")   # OPMODE = reset
        time.sleep_ms(50)
        self.i2c.writeto_mem(self.dir, 0x10, b"\x01")   # OPMODE = idle (reposo)
        time.sleep_ms(50)
        self.i2c.writeto_mem(self.dir, 0x10, b"\x02")   # OPMODE = estándar (mide cada 1 s)
        time.sleep_ms(50)
        modo = self.i2c.readfrom_mem(self.dir, 0x10, 1)[0]
        print("ENS160 en 0x%02X, OPMODE=0x%02X (debe ser 0x02)" % (self.dir, modo))
        self.validez = None

    def _leer16(self, reg):                              # little-endian
        d = self.i2c.readfrom_mem(self.dir, reg, 2)
        return d[0] | (d[1] << 8)

    def compensar(self, temp_c, hum):
        """Le pasa la T y HR del AHT21 para que corrija sus cálculos."""
        t = int((temp_c + 273.15) * 64)
        h = int(hum * 512)
        self.i2c.writeto_mem(self.dir, 0x13, bytes([t & 0xFF, (t >> 8) & 0xFF]))
        self.i2c.writeto_mem(self.dir, 0x15, bytes([h & 0xFF, (h >> 8) & 0xFF]))

    def leer(self):
        estado = self.i2c.readfrom_mem(self.dir, 0x20, 1)[0]
        if estado & 0x40:                                # bit 6 STATER
            raise OSError("ENS160 reporta error (STATUS=0x%02X)" % estado)
        validez = (estado >> 2) & 0x03
        if validez != self.validez:                      # sin prefijo DATA: -> el PC lo ignora
            self.validez = validez
            print("ENS160 estado:", self.TEXTO_VALIDEZ[validez], "(STATUS=0x%02X)" % estado)
        aqi  = self.i2c.readfrom_mem(self.dir, 0x21, 1)[0] & 0x07
        tvoc = self._leer16(0x22)
        eco2 = self._leer16(0x24)
        return aqi, tvoc, eco2


class VEML7700:
    """Luz ambiente en lux. Dirección I2C fija 0x10.
    Configurado con ganancia 1/8 e integración 100 ms: rango ~0-35 000 lx
    (interiores y sombra; el sol directo lo satura)."""
    DIR = 0x10
    # lx por cuenta: 0.0042 (resolución máx. en la hoja de datos vigente de Vishay,
    # versiones viejas decían 0.0036) escalado de ganancia x2 / IT 800 ms a ganancia 1/8 / IT 100 ms
    RESOLUCION = 0.0042 * (2 / 0.125) * (800 / 100)

    def __init__(self, i2c):
        self.i2c = i2c
        # ALS_CONF (reg 0x00) = 0x1000: ganancia 1/8 (bits 12:11 = 10), IT 100 ms, encendido
        self.i2c.writeto_mem(self.DIR, 0x00, b"\x00\x10")
        time.sleep_ms(150)                                # esperar la 1a integración

    def leer(self):
        d = self.i2c.readfrom_mem(self.DIR, 0x04, 2)      # registro ALS
        lux = (d[0] | (d[1] << 8)) * self.RESOLUCION
        if lux > 1000:                                    # corrección de no linealidad (nota de Vishay)
            lux = (6.0135e-13 * lux ** 4 - 9.3924e-9 * lux ** 3
                   + 8.1488e-5 * lux ** 2 + 1.0023 * lux)
        return lux


class SueloCapacitivo:
    """Sensor capacitivo de humedad de suelo v1.2/v2.0 (salida analógica)."""

    def __init__(self, pin):
        self.adc = ADC(Pin(pin))
        self.adc.atten(ADC.ATTN_11DB)                     # rango ~0-3.1 V

    def leer(self):
        raw = sum(self.adc.read_u16() for _ in range(16)) // 16   # promedio contra ruido
        pct = (SUELO_SECO - raw) * 100 / (SUELO_SECO - SUELO_MOJADO)
        return raw, max(0.0, min(100.0, pct))


# ---------------------------------------------------------------------
# 3) CREAR EL SENSOR                                       >>> CAMBIAR
# ---------------------------------------------------------------------
def crear_sensor():
    i2c = I2C(0, scl=Pin(PIN_SCL), sda=Pin(PIN_SDA), freq=100000)
    encontrados = i2c.scan()
    print("Dispositivos I2C:", [hex(d) for d in encontrados])   # esperado: 0x10, 0x38, 0x53
    s = {}
    if SENSOR_ACTIVO in (1, 3):
        s["aht"] = AHT21(i2c)
        if USAR_ENS160:
            s["ens"] = ENS160(i2c, 0x52 if 0x52 in encontrados else 0x53)
    if SENSOR_ACTIVO in (2, 3):
        s["luz"] = VEML7700(i2c)
        if USAR_SUELO:
            s["suelo"] = SueloCapacitivo(PIN_ADC)
    return s


# ---------------------------------------------------------------------
# 4) LEER EL SENSOR                                        >>> CAMBIAR
#    Debe devolver un diccionario {nombre_variable: valor_numérico}
# ---------------------------------------------------------------------
def leer_sensor(s):
    datos = {}
    if "aht" in s:
        t, h = s["aht"].leer()
        datos["temp_C"] = t
        datos["hum_%"] = h
    if "ens" in s:
        s["ens"].compensar(datos["temp_C"], datos["hum_%"])
        aqi, tvoc, eco2 = s["ens"].leer()
        datos["AQI"] = aqi
        datos["TVOC_ppb"] = tvoc
        datos["eCO2_ppm"] = eco2
    if "luz" in s:
        datos["luz_lx"] = s["luz"].leer()
    if "suelo" in s:
        raw, pct = s["suelo"].leer()
        datos["suelo_raw"] = raw
        datos["suelo_%"] = pct
    return datos


# ---------------------------------------------------------------------
# 5) PROCESAR / CALIBRAR (opcional)                        >>> CAMBIAR
# ---------------------------------------------------------------------
CALIBRACION = {
    # El hotplate del ENS160 calienta al AHT21 en la misma placa: si comparas con
    # un termómetro y lee ~1-3 °C de más, corrige aquí, p. ej.:
    # "temp_C": (1.0, -1.5),      # (escala, offset) por variable
}


def procesar(datos):
    for clave, (escala, offset) in CALIBRACION.items():
        if clave in datos:
            datos[clave] = datos[clave] * escala + offset
    return datos


# ---------------------------------------------------------------------
# 6) SALIDA                                                >>> CAMBIAR
#    MODO_PC = True  -> trama DATA:{json} para la interfaz del PC
#    MODO_PC = False -> texto legible en la consola de Thonny
# ---------------------------------------------------------------------
MODO_PC = True


def publicar(datos):
    if MODO_PC:
        print("DATA:" + json.dumps(datos))
    else:
        texto = ", ".join("{}={:.2f}".format(k, v) for k, v in datos.items())
        print("[{}] {}".format(NOMBRE_SENSOR, texto))


# =====================================================================
# A PARTIR DE AQUÍ NO HACE FALTA CAMBIAR NADA
# =====================================================================
def leer_con_reintentos(sensor):
    for intento in range(REINTENTOS):
        try:
            return leer_sensor(sensor)
        except OSError as e:
            print("Lectura fallida ({}/{}): {}".format(intento + 1, REINTENTOS, e))
            time.sleep(1)
    return None


def promediar(sensor):
    acumulado, validas = {}, 0
    for _ in range(N_PROMEDIO):
        d = leer_con_reintentos(sensor)
        if d:
            validas += 1
            for k, v in d.items():
                acumulado[k] = acumulado.get(k, 0) + v
        if N_PROMEDIO > 1:
            time.sleep_ms(50)
    if validas == 0:
        return None
    return {k: v / validas for k, v in acumulado.items()}


def main():
    led = Pin(PIN_LED, Pin.OUT)
    print("Iniciando", NOMBRE_SENSOR, "...")
    sensor = crear_sensor()
    time.sleep(1)
    while True:
        led.on()
        datos = promediar(sensor)
        led.off()
        if datos:
            publicar(procesar(datos))
        else:
            print("Sin datos: revisa cableado, pines y alimentación")
        time.sleep(INTERVALO_S)


try:
    main()
except KeyboardInterrupt:
    print("Programa detenido")