# Guía Agronómica: Perfiles de Cultivo del Sistema IoT (Cartagena, Bolívar)

> **Justificación del Diseño Agronómico:** El sistema se valida experimentalmente mediante dos especies con propósitos fisiológicos y operativos complementarios: un cultivo principal adaptado a las condiciones locales y un cultivo secundario bioindicador de respuesta rápida.

---

## 1. Cultivo Principal: Ají / Chile Picante (*Capsicum spp.*)

* **Rol en el Sistema:** Cultivo comercial y productivo principal.
* **Justificación Agronómica:**
  * **Adaptabilidad Heliofánica y Térmica Nativa:** Seleccionado por su óptima aclimatación a las condiciones extremas de Cartagena de Indias (alta radiación solar global $\approx 5.5\text{ kWh/m}^2/\text{día}$ y temperaturas diurnas entre $28^\circ\text{C}$ y $35^\circ\text{C}$).
  * **Eficiencia Económica:** Elimina la necesidad de sistemas de climatización, nebulización o enfriamiento artificial dentro del ambiente protegido, reduciendo a cero el costo energético de control ambiental pasivo.
* **Parámetros Edafológicos y de Riego:**
  * **Humedad Crítica ($H_c$):** $42.0\%$. Por debajo de este nivel, la planta aborta botones florales y detiene la síntesis de capsaicinoides.
  * **Banda Óptima de Humedad:** $[60.0\%, 75.0\%]$ en sustrato.
  * **Profundidad Radicular Efectiva ($Z_r$):** $0.30 - 0.50\text{ m}$ en contenedores o camas elevadas.
  * **Fracción de Agotamiento Admisible ($p$):** $0.30$.
  * **Coeficientes de Cultivo FAO-56 ($K_c$):**
    * Inicial ($L_{ini} \approx 20\text{ días}$): $K_{c, ini} = 0.60$
    * Desarrollo ($L_{dev} \approx 35\text{ días}$): $K_{c, dev} = 0.85$
    * Fructificación Plena ($L_{mid} \approx 45\text{ días}$): $K_{c, mid} = 1.05$
    * Maduración y Cosecha ($L_{end} \approx 25\text{ días}$): $K_{c, end} = 0.80$
* **Estrategia de Riego recomendada:** Pulsos volumétricos dosificados por déficit ($12 - 22\text{ segundos}$ a $Q = 25\text{ ml/s}$) con descanso $\Delta_{min} \ge 15\text{ minutos}$ para evitar encharcamiento que favorezca *Phytophthora capsici*.

---

## 2. Cultivo Secundario / Indicador: Albahaca (*Ocimum basilicum*)

* **Rol en el Sistema:** Bioindicador fisiológico y visual de respuesta rápida.
* **Justificación Agronómica:**
  * **Alta Sensibilidad al Estrés Hídrico:** Tejidos herbáceos no lignificados con alta tasa de transpiración estomática. Ante un déficit en la zona radicular, experimenta un **marchitamiento visible acelerado (epifanía foliar)** en menos de $45\text{ minutos}$.
  * **Rápida Turgencia Post-Riego:** Tras la inyección de agua dosificada, recupera la presión de turgencia celular y la postura erecta en $15 - 30\text{ minutos}$.
  * **Validación Experimental Inmediata:** Proporciona un mecanismo de verificación visual directo para evaluar la eficacia y el tiempo de respuesta del control predictivo frente a los métodos convencionales.
* **Parámetros Edafológicos y de Riego:**
  * **Humedad Crítica ($H_c$):** $48.0\%$.
  * **Banda Óptima de Humedad:** $[65.0\%, 80.0\%]$.
  * **Profundidad Radicular Efectiva ($Z_r$):** $0.15 - 0.25\text{ m}$ (raíz fasciculada muy superficial).
  * **Fracción de Agotamiento Admisible ($p$):** $0.25 - 0.30$ (tolerancia muy baja al secado del horizonte superior).
  * **Coeficientes de Cultivo FAO-56 ($K_c$):** $0.75$ (inicial) a $1.10$ (vegetativo pleno).
* **Estrategia de Riego recomendada:** Riegos frecuentes de corta duración ($8 - 14\text{ segundos}$) para mantener la humedad en los primeros $10\text{ cm}$ del sustrato sin lixiviación.

---

## 3. Matriz de Coexistencia Multizona en Invernadero

| Variable Operativa | Zona 1: *Capsicum spp.* (Ají) | Zona 2: *Ocimum basilicum* (Albahaca) |
| :--- | :---: | :---: |
| **Objetivo Experimental** | Producción sostenida y ahorro hídrico ($A \ge 15\%$) | Validación de tiempo de reacción y prevención de estrés |
| **Respuesta al Estrés** | Resiliente; daño diferido a floración | Inmediata; marchitamiento foliar visible en $<45\text{ min}$ |
| **Tolerancia Térmica** | Excelente ($>35^\circ\text{C}$ sin colapso) | Moderada; exige humedad constante ante calor extremo |
| **Volumen de Riego por Ciclo** | $300 - 450\text{ ml}$ ($12 - 18\text{ s}$) | $200 - 300\text{ ml}$ ($8 - 12\text{ s}$) |
| **Intervalo de Descanso ($\Delta_{min}$)** | $20\text{ minutos}$ | $15\text{ minutos}$ |
