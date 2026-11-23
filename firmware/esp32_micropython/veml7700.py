# Driver mínimo VEML7700 (I2C 0x10) para MicroPython, con auto-rango simple 0–120 000 lx
import time

_ALS_CONF = 0x00
_ALS = 0x04

# (bits de ganancia, ganancia, bits de tiempo de integración, ms), del más sensible al menos sensible
_RANGOS = (
    (0b01, 2.0, 0b0000, 100),     # x2,   100 ms  -> ~0.0336 lx/cuenta (hasta ~2 200 lx)
    (0b10, 0.125, 0b0000, 100),   # x1/8, 100 ms  -> ~0.5376 lx/cuenta (hasta ~35 000 lx)
    (0b10, 0.125, 0b1100, 25),    # x1/8, 25 ms   -> ~2.1504 lx/cuenta (hasta ~140 000 lx)
)
_RES_BASE = 0.0042  # lx/cuenta con ganancia x2 e integración de 800 ms


class VEML7700:
    ADDR = 0x10

    def __init__(self, i2c, addr=ADDR):
        self.i2c = i2c
        self.addr = addr
        self.rango = 1
        self._configurar(self.rango)

    def _configurar(self, idx):
        gbits, _, itbits, it_ms = _RANGOS[idx]
        conf = (gbits << 11) | (itbits << 6)  # bit 0 = 0 -> encendido
        self.i2c.writeto_mem(self.addr, _ALS_CONF, bytes([conf & 0xFF, conf >> 8]))
        self.rango = idx
        time.sleep_ms(it_ms * 2 + 5)

    def _res(self, idx):
        _, g, _, it = _RANGOS[idx]
        return _RES_BASE * (2.0 / g) * (800.0 / it)

    def leer_lux(self):
        d = self.i2c.readfrom_mem(self.addr, _ALS, 2)
        raw = d[0] | (d[1] << 8)
        idx = self.rango
        lux = raw * self._res(idx)
        if _RANGOS[idx][1] < 1.0 and lux > 1000:
            # Corrección de no linealidad de Vishay para ganancias bajas
            lux = (6.0135e-13 * lux ** 4 - 9.3924e-9 * lux ** 3
                   + 8.1488e-5 * lux ** 2 + 1.0023 * lux)
        # Ajusta el rango para la próxima lectura
        if raw > 50000 and idx < len(_RANGOS) - 1:
            self._configurar(idx + 1)
        elif raw < 100 and idx > 0:
            self._configurar(idx - 1)
        return lux
