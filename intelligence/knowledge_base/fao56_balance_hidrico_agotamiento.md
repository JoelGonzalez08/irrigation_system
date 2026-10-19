# FAO-56: Balance Hídrico, Fracción de Agotamiento y Manejo Radicular

> **Referencia Oficial:** Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). *Crop evapotranspiration: Guidelines for computing crop water requirements* (FAO Irrigation and Drainage Paper No. 56). Roma: FAO. Capítulo 8, Tabla 22.

---

## 1. Concepto de Agua Disponible y Fracción de Agotamiento ($p$)

El agua en el sustrato se clasifica de acuerdo con su disponibilidad termodinámica para las raíces:

* **Capacidad de Campo ($\theta_{FC}$):** Contenido volumétrico de agua retenida después de drenar el exceso gravitacional (tensión matriz $\approx -10$ a $-33\text{ kPa}$).
* **Punto de Marchitez Permanente ($\theta_{WP}$):** Contenido de agua en el cual la tensión de succión del suelo supera la presión de extracción osmótica de la raíz ($\approx -1500\text{ kPa}$).
* **Agua Total Disponible ($TAW$, mm o % volumétrico):**
  $$TAW = 1000 \cdot (\theta_{FC} - \theta_{WP}) \cdot Z_r$$
  Donde $Z_r$ es la profundidad efectiva del sistema radicular ($\text{m}$).

### Agua Fácilmente Aprovechable ($RAW$):
Representa la fracción de $TAW$ que la planta puede extraer **sin experimentar caída en su tasa de transpiración ni estrés fisiológico**:

$$RAW = p \cdot TAW$$

Donde $p$ es la **fracción de agotamiento crítico admisible** (adimensional, entre 0 y 1).

---

## 2. Parámetros Radiculares y Fracción $p$ por Especie (Tabla 22 FAO-56)

| Cultivo | Profundidad Radicular Máxima ($Z_r$, m) | Fracción de Agotamiento Estándar ($p$) | Sensibilidad al Estrés Hídrico ($K_y$) | Tolerancia al Agotamiento |
| :--- | :---: | :---: | :---: | :--- |
| **Lechuga** | **0.25 - 0.35** | **0.30** | **1.05 (Muy Alta)** | Muy baja. Se estresa al agotar más del $30\%$ de $TAW$. |
| **Tomate** | **0.60 - 1.00** | **0.40** | **1.05 (Alta en floración)** | Moderada. Tolera hasta el $40\%$ de agotamiento en fase vegetativa. |
| **Albahaca** | **0.20 - 0.30** | **0.35** | **0.95 (Media-Alta)** | Raíz superficial. El desecamiento superficial detiene brotes. |
| **Pimentón** | **0.40 - 0.70** | **0.30** | **1.10 (Muy Alta)** | Alta sensibilidad; el déficit provoca caída de flores y frutos. |

---

## 3. Corrección Dinámica de la Fracción $p$ por Alta Demanda Evaporativa

La fracción $p$ tabulada es válida para una tasa de evapotranspiración estándar de $ET_c \approx 5\text{ mm/día}$. En días calurosos y secos bajo cubierta, cuando la $ET_c$ supera los $5\text{ mm/día}$, la planta no puede absorber agua a la velocidad necesaria para compensar la pérdida foliar, por lo que la fracción $p$ admisible debe reducirse:

$$p_{ajustado} = p_{tabla} + 0.04 \cdot (5 - ET_c)$$

**Restricción fisiológica:** El valor ajustado se acota en el rango $0.10 \le p_{ajustado} \le 0.80$.
* *Ejemplo agronómico:* Si para tomate $p = 0.40$ y en Cartagena se presenta un día con $ET_c = 7.5\text{ mm/día}$:
  $$p_{ajustado} = 0.40 + 0.04 \cdot (5 - 7.5) = 0.40 - 0.10 = 0.30$$
  El sistema de riego predictivo debe adelantar el disparo cuando el agotamiento alcance apenas el $30\%$, previniendo estrés agudo por déficit de presión de vapor.

---

## 4. Plasticidad Biológica, Acostumbramiento y Riego Deficitario Controlado (RDC)

### A. El Síndrome de la Raíz Superficial (Efecto Negativo del Sobre-Riego Continuo):
Si un sistema automatizado mantiene el sustrato permanentemente saturado o cercano a Capacidad de Campo mediante micro-riegos ultra-frecuentes (ej. cada hora):
1. El gradiente hídrico en profundidad desaparece, impidiendo la señalización de ácido abscísico (ABA).
2. Las raíces permanecen en los primeros $5\text{ cm}$ del lecho.
3. El cultivo se vuelve incapaz de soportar interrupciones de bombeo o picos de radiación solar.

### B. Manejo Edafológico Saludable (Acondicionamiento y Oscilación Hídrica):
1. **Fase de Establecimiento e Inicial:** Mantener humedad elevada ($H \ge 70\%$) para asegurar el pegue del trasplante.
2. **Fase Vegetativa:** Permitir que la humedad descienda a través de la zona de agua fácilmente aprovechable ($RAW$) hasta acercarse al límite $H_{min} = 60\%$. Esto fuerza a los ápices radiculares a explorar todo el volumen del contenedor.
3. **Intervalo de Descanso Mínimo ($\Delta_{min}$):** Es obligatorio un descanso de $\Delta_{min} \ge 15 - 20\text{ minutos}$ entre riegos para restablecer el contenido de oxígeno en los poros del suelo ($\text{O}_2 > 10\%$), previniendo asfixia radicular y ataques de hongos patógenos (*Pythium*, *Fusarium*).
