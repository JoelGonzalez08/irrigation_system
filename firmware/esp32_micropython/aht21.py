# Driver mínimo AHT21 / AHT20 (I2C 0x38) para MicroPython
import time


class AHT21:
    ADDR = 0x38

    def __init__(self, i2c, addr=ADDR):
        self.i2c = i2c
        self.addr = addr
        time.sleep_ms(40)
        status = self._status()
        if not (status & 0x08):  # No calibrado -> comando de inicialización
            self.i2c.writeto(self.addr, b"\xBE\x08\x00")
            time.sleep_ms(10)

    def _status(self):
        return self.i2c.readfrom(self.addr, 1)[0]

    def leer(self):
        """Devuelve (temperatura_C, humedad_relativa_%)."""
        self.i2c.writeto(self.addr, b"\xAC\x33\x00")
        time.sleep_ms(80)
        for _ in range(5):
            d = self.i2c.readfrom(self.addr, 7)
            if not (d[0] & 0x80):  # bit busy
                break
            time.sleep_ms(10)
        else:
            raise OSError("AHT21 ocupado")
        hum_raw = (d[1] << 12) | (d[2] << 4) | (d[3] >> 4)
        tmp_raw = ((d[3] & 0x0F) << 16) | (d[4] << 8) | d[5]
        hr = hum_raw * 100.0 / 1048576.0
        t = tmp_raw * 200.0 / 1048576.0 - 50.0
        return t, hr
