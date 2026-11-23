# Firmware MicroPython del nodo de campo (ESP32)

| Archivo | Qué hace |
|---|---|
| `config.py` | Pines, Wi-Fi/MQTT, calibración de la sonda y modelo del motor |
| `main.py` | Bucle principal: telemetría cada 5 s, MQTT + USB, comandos |
| `motor_l298n.py` | L298N + JGA25-370 sin encoder (PWM, kick, RPM estimadas) |
| `aht21.py`, `ens160.py`, `veml7700.py` | Drivers I2C mínimos, sin librerías externas |

## Conexiones

| Componente | ESP32 |
|---|---|
| AHT21+ENS160 y VEML7700 | SDA 21, SCL 22, 3V3, GND |
| Sonda de suelo | 34 |
| L298N ENA (quitar jumper) / IN1 / IN2 | 25 / 26 / 27 |
| Motor | OUT1 / OUT2 del L298N |
| Fuente 12 V | 12V del L298N; **GND común con el ESP32** |

## Subir a la placa

Con Thonny: abre cada `.py` de esta carpeta y "Guardar como → Dispositivo MicroPython" con el mismo nombre.

Con mpremote (`pip install mpremote`):

```bash
cd firmware/esp32_micropython
mpremote cp config.py aht21.py ens160.py veml7700.py motor_l298n.py main.py :
mpremote reset
mpremote repl
```

`main.py` arranca solo al encender. Ctrl+C en el REPL lo detiene y apaga el motor.
Si dice que falta `umqtt.simple`, con la placa en Wi-Fi: `import mip; mip.install("umqtt.simple")`.

## Probar el motor desde el REPL / monitor serie

```
{"accion":"ACTIVAR_RIEGO","duracion_segundos":5,"potencia_pct":60}
{"accion":"ACTIVAR_RIEGO","duracion_segundos":5,"rpm_objetivo":80}
{"accion":"DETENER_RIEGO"}
```
