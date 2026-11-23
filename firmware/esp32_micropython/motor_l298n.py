# Bomba con motor JGA25-370 sobre el canal A del L298N, sin encoder.
#
# Modelo de motor DC de imán permanente (V = k·ω + I·R): con par de carga
# constante la velocidad es lineal con la tensión desde una tensión de arranque.
#   V_eff = duty · (V_FUENTE − CAIDA_L298N)                               (F34)
#   rpm   = RPM_VACIO · FACTOR_CARGA · (V_eff − V_ARRANQUE) / (V_NOMINAL − V_ARRANQUE)
import time
from machine import Pin, PWM

import config as C


def rpm_estimadas(pct):
    v_eff = pct / 100.0 * (C.V_FUENTE - C.CAIDA_L298N)
    if v_eff <= C.V_ARRANQUE:
        return 0.0
    return max(0.0, C.RPM_VACIO_NOMINAL * C.FACTOR_CARGA
               * (v_eff - C.V_ARRANQUE) / (C.V_NOMINAL_MOTOR - C.V_ARRANQUE))


def potencia_para_rpm(rpm):
    """Inversa del modelo: % de PWM para unas rpm objetivo (saturado a POTENCIA_MINIMA–100)."""
    if rpm <= 0:
        return 0
    v_eff = C.V_ARRANQUE + rpm * (C.V_NOMINAL_MOTOR - C.V_ARRANQUE) / (C.RPM_VACIO_NOMINAL * C.FACTOR_CARGA)
    pct = 100.0 * v_eff / (C.V_FUENTE - C.CAIDA_L298N)
    if pct > 100:
        print("[MOTOR] %.0f rpm no alcanzables; máximo estimado %.1f rpm" % (rpm, rpm_estimadas(100)))
        pct = 100
    return int(max(C.POTENCIA_MINIMA, pct) + 0.999)


class Bomba:
    def __init__(self):
        self.in1 = Pin(C.PIN_L298N_IN1, Pin.OUT, value=0)
        self.in2 = Pin(C.PIN_L298N_IN2, Pin.OUT, value=0)
        try:  # crear el PWM ya en 0 (algunas versiones arrancan al 50 %)
            self.pwm = PWM(Pin(C.PIN_L298N_ENA), freq=C.PWM_FRECUENCIA_HZ, duty_u16=0)
        except (TypeError, ValueError):
            self.pwm = PWM(Pin(C.PIN_L298N_ENA), freq=C.PWM_FRECUENCIA_HZ, duty=0)
        self.led = Pin(C.PIN_LED, Pin.OUT, value=0)
        self._pwm(0)
        self.activa = False
        self.potencia = 0
        self.revoluciones = 0.0
        self._t_inicio = 0
        self._t_fin = 0
        self._t_fin_kick = 0
        self._kick = False
        self._t_integra = 0
        self.t_ultimo_apagado = time.ticks_add(time.ticks_ms(), -C.GUARDA_ADC_POST_BOMBA_MS)

    def _pwm(self, pct):
        if hasattr(self.pwm, "duty_u16"):
            self.pwm.duty_u16(int(pct * 65535 // 100))
        else:
            self.pwm.duty(int(pct * 1023 // 100))

    def _integrar(self):
        ahora = time.ticks_ms()
        dt_min = time.ticks_diff(ahora, self._t_integra) / 60000.0
        self._t_integra = ahora
        self.revoluciones += rpm_estimadas(self.potencia) * dt_min

    def encender(self, duracion_s, potencia_pct):
        if potencia_pct <= 0:
            self.apagar()
            return
        potencia_pct = max(C.POTENCIA_MINIMA, min(100, int(potencia_pct)))
        dur_ms = min(int(duracion_s * 1000), C.LIMITE_MAX_RIEGO_MS)
        ahora = time.ticks_ms()
        arrancando = not self.activa
        if arrancando:
            self.revoluciones = 0.0
            self._t_inicio = ahora
        else:
            self._integrar()
        self._t_integra = ahora
        self.potencia = potencia_pct

        # Dirección fija: IN1=1, IN2=0 (si gira al revés, invierte los cables del motor)
        self.in1.value(1)
        self.in2.value(0)
        if arrancando and potencia_pct < 100:
            self._pwm(100)
            self._kick = True
            self._t_fin_kick = time.ticks_add(ahora, C.KICK_MS)
        else:
            self._pwm(potencia_pct)
            self._kick = False

        self.led.value(1)
        self.activa = True
        self._t_fin = time.ticks_add(ahora, dur_ms)
        print("[ESP32] BOMBA ACTIVADA %d s al %d%% PWM (~%.1f rpm estimadas)"
              % (dur_ms // 1000, potencia_pct, rpm_estimadas(potencia_pct)))

    def apagar(self):
        if self.activa:
            self._integrar()
        self._pwm(0)
        self.in1.value(0)  # ambos a 0 = motor libre
        self.in2.value(0)
        self.led.value(0)
        if self.activa:
            self.t_ultimo_apagado = time.ticks_ms()
            print("[ESP32] BOMBA DESACTIVADA tras %.1f s (~%.1f revoluciones estimadas)"
                  % (time.ticks_diff(self.t_ultimo_apagado, self._t_inicio) / 1000.0, self.revoluciones))
        self.activa = False
        self._kick = False

    def actualizar(self):
        """Llamar en cada vuelta del bucle: fin del kick, integración y corte por tiempo."""
        if not self.activa:
            return
        ahora = time.ticks_ms()
        if self._kick and time.ticks_diff(ahora, self._t_fin_kick) >= 0:
            self._kick = False
            self._pwm(self.potencia)
        self._integrar()
        if time.ticks_diff(ahora, self._t_fin) >= 0:
            self.apagar()
            print("[ESP32] Tiempo de riego cumplido. Bomba apagada automáticamente.")

    def rpm_actuales(self):
        return rpm_estimadas(self.potencia) if self.activa else 0.0
