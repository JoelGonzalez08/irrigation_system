# Driver mínimo ENS160 (I2C 0x53 o 0x52) para MicroPython
import time

_PART_ID = 0x00
_OPMODE = 0x10
_TEMP_IN = 0x13
_STATUS = 0x20
_DATA_AQI = 0x21

_MODO_RESET = 0xF0
_MODO_IDLE = 0x01
_MODO_STANDARD = 0x02

VALIDEZ = ("NORMAL", "CALENTANDO", "ARRANQUE_INICIAL", "INVALIDO")


class ENS160:
    def __init__(self, i2c, direcciones=(0x53, 0x52)):
        self.i2c = i2c
        self.addr = None
        presentes = i2c.scan()
        for a in direcciones:
            if a not in presentes:
                continue
            pid = i2c.readfrom_mem(a, _PART_ID, 2)
            if pid[0] | (pid[1] << 8) == 0x0160:
                self.addr = a
                break
        if self.addr is None:
            raise OSError("ENS160 no encontrado")
        self._modo(_MODO_RESET)
        time.sleep_ms(20)
        self._modo(_MODO_IDLE)
        time.sleep_ms(20)
        self._modo(_MODO_STANDARD)

    def _modo(self, m):
        self.i2c.writeto_mem(self.addr, _OPMODE, bytes([m]))

    def compensar(self, temp_c, hr):
        """Envía T y HR del AHT21 para la compensación interna del ENS160."""
        t = int((temp_c + 273.15) * 64) & 0xFFFF
        h = int(hr * 512) & 0xFFFF
        self.i2c.writeto_mem(self.addr, _TEMP_IN, bytes([t & 0xFF, t >> 8, h & 0xFF, h >> 8]))

    def leer(self):
        """Devuelve (aqi 1-5, tvoc_ppb, eco2_ppm, validez 0-3). validez 0 = datos válidos.

        Si el sensor no está midiendo (bit STATAS apagado, p. ej. calentador sin
        alimentación) o hay error, devuelve validez 3 (inválido).
        """
        status = self.i2c.readfrom_mem(self.addr, _STATUS, 1)[0]
        validez = (status >> 2) & 0x03
        if not (status & 0x80) or (status & 0x40):
            validez = 3
        d = self.i2c.readfrom_mem(self.addr, _DATA_AQI, 5)
        aqi = d[0] & 0x07
        tvoc = d[1] | (d[2] << 8)
        eco2 = d[3] | (d[4] << 8)
        return aqi, tvoc, eco2, validez
