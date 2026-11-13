# Fichas Técnicas de Instrumentación, Calibración y Mitigación Física de Hardware

> **Fuentes:** Hojas de especificación técnica de fabricantes (Aosong AHT21, ScioSense ENS160, Vishay VEML7700, STMicroelectronics L298N) y ecuaciones de compensación del motor determinista (`core/models/agro_formulas.py`).

---

## 1. Sonda Capacitiva Analógica Única de Humedad de Suelo (V1.2 / V2.0)

El sensor capacitivo mide la permitividad dieléctrica del suelo franco-arenoso mediante un circuito oscilador de alta frecuencia protegido por máscara antisoldante.

* **Conversión ADC (12 bits en ESP32):** Rango crudo entre $0$ y $4095$.
* **Modelo de Calibración Lineal Entre Dos Puntos (Ecuación F01):**
  $$\theta(\%) = \text{clip}\left(\frac{\text{ADC}_{\text{seco}} - \text{ADC}}{\text{ADC}_{\text{seco}} - \text{ADC}_{\text{sat}}} \cdot \theta_{\text{sat}}, 0, \theta_{\text{sat}}\right)$$
  * $\text{ADC}_{\text{seco}} \approx 3200$ ($0\%$ de humedad volumétrica en aire seco).
  * $\text{ADC}_{\text{sat}} \approx 1300$ ($\theta_{\text{sat}} = 40.0\%$ de porosidad total en suelo franco-arenoso saturado).
* **Filtrado Anti-Ruido en Borde (`FiltroEdafologico` — Ecuación F02):**
  * **Etapa 1 (Filtro Hampel):** Ventana deslizante de $W = 7$ muestras con umbral $3\sigma_{\text{MAD}}$ que rechaza picos electromagnéticos impulsivos.
  * **Etapa 2 (Filtro de Kalman 1D):** Varianza de proceso $Q = 10^{-5}$ y varianza de medición $R = 0.04$, entregando una señal suave $\hat{\theta}_k$.
* **Mitigación de Sonda Única (`calidad_sonda_unica` — Ecuación F30):**
  * Al disponer de **una sola sonda capacitiva**, el sistema valida su confiabilidad cruzando tres invariantes físicos:
    1. **Lectura fuera de rango físico (`FUERA_RANGO`):** $\theta < 0\%$ o $\theta > 45\%$ ($\rightarrow$ estado `FALLO`, bloqueo total del relé).
    2. **Salto abrupto no físico (`SALTO_ABRUPTO`):** $|\Delta \theta| > 8.0\%$ en un ciclo sin riego activo ($\rightarrow$ estado `SOSPECHOSA`).
    3. **Inconsistencia post-riego (`SIN_RESPUESTA_POST_RIEGO`):** Si tras un riego y una espera mayor a $20\text{ min}$ la humedad no se incrementa al menos $+0.5\%$, es señal de **desacople mecánico sonda-suelo, burbuja de aire o manguera desconectada** ($\rightarrow$ estado `SOSPECHOSA`, activa el modo **Human-In-The-Loop / HITL** para evitar inundación).

---

## 2. Módulo Integrado AHT21 + ENS160 (Temperatura, Humedad Relativa, $\text{eCO}_2$ y $\text{TVOC}$)

* **AHT21 (Termohigrómetro I2C):** Rango de $-40^\circ\text{C}$ a $+85^\circ\text{C}$ ($\pm 0.3^\circ\text{C}$) y $0 - 100\%\text{ RH}$ ($\pm 2\%$).
* **ENS160 (Sensor MOX de Calidad del Aire):** Mide $\text{eCO}_2$ ($400 - 65000\text{ ppm}$) y $\text{TVOC}$ ($0 - 65000\text{ ppb}$).
* **Mitigación del Autocalentamiento en Placa Común (`compensar_aht21_Por_ens160` — Ecuaciones F13 y F14):**
  * El calefactor interno (hotplate) del sensor MOX **ENS160** opera a $\approx 300^\circ\text{C}$ y transfiere calor por conducción en el PCB compartido hacia el **AHT21**, sesgando la temperatura leída en $\Delta T_{\text{placa}} \approx +1.5^\circ\text{C}$ a $+2.5^\circ\text{C}$ y reduciendo artificialmente la humedad relativa leída.
  * **Corrección Termodinámica Exacta:**
    1. Se calcula la temperatura real del aire: $T_{\text{real}} = T_{\text{raw}} - \Delta T_{\text{placa}}$.
    2. Como la presión parcial real de vapor de agua ($e_a$) es invariante al calentamiento local del PCB, se conserva $e_a = \frac{HR_{\text{raw}}}{100} \cdot e_s(T_{\text{raw}})$ mediante la ecuación de Tetens y se recalcula la humedad relativa verdadera:
       $$HR_{\text{real}} = \text{clip}\left(100 \cdot \frac{e_a}{e_s(T_{\text{real}})}, 0, 100\right)$$

---

## 3. Sensor Digital de Luz Ambiental VEML7700 (I2C, $0 - 120000\text{ lx}$)

* **Rango Dinámico Completo:** Mide iluminancia fotópica desde $0\text{ lx}$ hasta $120000\text{ lx}$ con resolución de 16 bits.
* **Conversión a Radiación Fotosintéticamente Activa ($\text{PAR}$ y $\text{DLI}$ — Ecuaciones F20 y F21):**
  * Bajo luz solar natural, $\text{PAR}\ (\mu\text{mol}\cdot\text{m}^{-2}\cdot\text{s}^{-1}) \approx \text{Lux} \times 0.0185$.
  * Permite discriminar régimen diurno ($\text{Lux} > 500\text{ lx}$) vs. nocturno ($\text{Lux} \le 500\text{ lx}$) y estimar la radiación solar global equivalente ($R_s$) cuando el sistema opera en modo degradado sin API meteorológica.

---

## 4. Actuador Hidráulico: Mini-Bomba R385 (DC $6-12\text{ V}$) + Puente H L298N + Relé

* **Mitigación 1 — Caída Bipolar del Puente H L298N (Ecuación F25):**
  * Los transistores bipolares Darlington del L298N presentan una caída de tensión interna $\Delta V_{\text{L298N}} \approx 1.8 - 2.0\text{ V}$, reduciendo el caudal efectivo de la bomba R385 proporcionalmente a $(V_{\text{fuente}} - \Delta V_{\text{L298N}}) / V_{\text{nominal}}$.
* **Mitigación 2 — Tiempo Muerto de Cebado Hidráulico ($t_0$, Ecuaciones F26 y F27):**
  * Al energizar la bomba R385, los primeros $t_0 \approx 1.5\text{ segundos}$ se emplean en presurizar la tubería y vencer la columna hidrostática sin entregar agua efectiva al gotero. Por ello, cada pulso fraccionado compensa:
    $$t_{\text{comando}, i} = t_{\text{neto}, i} + t_0$$
* **Mitigación 3 — Guarda de Ruido Electromagnético ADC Post-Riego (`lectura_adc_valida_post_riego` — Ecuación F34):**
  * La conmutación inductiva del motor DC R385 y del relé introduce rizado en el riel de alimentación y tierra analógica del ESP32. Toda lectura del ADC tomada mientras la bomba está encendida o durante los primeros **$10.0\text{ segundos}$ posteriores al apagado** se descarta para proteger la memoria del filtro de Kalman.
