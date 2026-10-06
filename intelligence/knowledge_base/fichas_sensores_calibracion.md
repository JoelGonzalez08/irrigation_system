# Fichas Técnicas de Instrumentación y Calibración de Sensores

> **Fuentes:** Hojas de especificación técnica de fabricantes y registros empíricos de calibración.

---

## 1. Sensor Capacitivo Analógico de Humedad de Suelo (V1.2 / V2.0)

A diferencia de los sensores resistivos de horquilla que sufren corrosión galvánica rápida, el sensor capacitivo mide la permitividad dieléctrica del sustrato circundante mediante un circuito oscilador de alta frecuencia protegido por una capa de soldadura protectora.

* **Principio de Funcionamiento:** La constante dieléctrica del agua ($\approx 80$) es notablemente superior a la del aire ($\approx 1$) y de los sólidos del suelo ($\approx 3 - 5$). A mayor contenido de humedad, mayor capacitancia y menor voltaje analógico de salida.
* **Conversión ADC (12 bits en ESP32):** Rango de lectura cruda entre $0$ y $4095$.
* **Modelo de Calibración Inversa (Ecuación 1):**
  $$H = \min\left(100, \max\left(0, 100 \cdot \frac{R_s - R}{R_s - R_h}\right)\right)$$
  * $R_s$: Lectura analógica en aire seco (valor típico: $3100 - 3300$). Representa $0\%$ de humedad.
  * $R_h$: Lectura analógica sumergido en agua en saturación (valor típico: $1250 - 1400$). Representa $100\%$ de humedad.
  * $R$: Lectura analógica cruda registrada en el sustrato.

---

## 2. Sensor Digital de Temperatura y Humedad Ambiental DHT22 (AM2302)

* **Rango Operativo de Temperatura:** $-40^\circ\text{C}$ a $+80^\circ\text{C}$ con precisión de $\pm 0.5^\circ\text{C}$.
* **Rango Operativo de Humedad Relativa:** $0\%$ a $100\%$ RH con precisión de $\pm 2 - 5\%$.
* **Tiempo de Muestreo Mínimo:** 2 segundos entre lecturas consecutivas.

---

## 3. Sensor de Radiación Lumínica LDR con Divisor de Tensión

* **Respuesta Espectral:** Fotorresistencia de sulfuro de cadmio sensible en el espectro visible ($400 - 700\text{ nm}$).
* **Normalización:** La señal analógica del divisor se normaliza al rango relativo $[0.0, 1.0]$. Valores superiores a $0.7$ representan radiación solar plena que acelera la evapotranspiración.
