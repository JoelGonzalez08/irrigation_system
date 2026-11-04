# Física de Sustratos y Dinámica Hídrica en Cultivos Bajo Cubierta

> **Referencia Técnica:** Handreck, K. A., & Black, N. D. (2002). *Growing Media for Ornamental Plants and Turf*. UNSW Press; y Manuales de Manejo de Sustratos Hortícolas (Agrosavia/Corpoica).

---

## 1. Propiedades Hidrofísicas de Sustratos en Contenedores y Camas

A diferencia del suelo a campo abierto con perfil infinito, los cultivos bajo cubierta en bancales, camas o contenedores están limitados por la profundidad física del lecho ($15 - 30\text{ cm}$) y presentan una curva de retención característica única:

| Tipo de Sustrato | Capacidad de Campo ($\theta_{FC}$, % vol) | Punto de Marchitez ($\theta_{WP}$, % vol) | Porosidad de Aireación (% vol) | Densidad Aparente ($\rho_b$, g/cm³) | Velocidad de Infiltración |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Suelo Franco / Tierra Negra** | **30 - 36 %** | **12 - 15 %** | 10 - 14 % | 1.15 - 1.30 | Moderada ($15 - 25\text{ mm/h}$) |
| **Fibra de Coco (Cocopeat)** | **55 - 65 %** | **18 - 22 %** | 20 - 28 % | 0.08 - 0.14 | Muy Alta ($> 80\text{ mm/h}$) |
| **Mezcla Comercial (Tierra + Cascarilla + Perlita)** | **40 - 50 %** | **15 - 18 %** | 18 - 25 % | 0.45 - 0.65 | Alta ($40 - 60\text{ mm/h}$) |

---

## 2. Traducción de Lectura Capacitiva a Volumen de Reposición (Déficit Hídrico)

El sensor capacitivo de humedad mide la constante dieléctrica del medio, reportando un porcentaje normalizado relativo a la saturación o contenido volumétrico de agua ($\theta$, $\%$).

### Ecuación de Balance para Dosificación de Riego por Déficit:
Para restituir la humedad del sustrato desde la lectura actual $H(t)$ hasta el límite óptimo agronómico de Capacidad de Campo ($H_{target} \approx 68\% - 72\%$), el volumen neto de agua requerido ($V_{necesario}$, en $\text{ml}$) se calcula mediante:

$$V_{necesario} = A_{cama} \cdot Z_r \cdot \frac{H_{target} - H(t)}{100} \cdot 1000$$

Donde:
* $A_{cama}$: Área de la cama o contenedor de la zona ($\text{m}^2$). Para 1 m²: $A = 1.0\text{ m}^2$.
* $Z_r$: Profundidad efectiva del sustrato con raíces ($\text{m}$). Típicamente $0.15\text{ m}$ a $0.20\text{ m}$.
* $H_{target}$: Humedad objetivo deseada tras la redistribución del pulso ($\%$, ej. $70\%$).
* $H(t)$: Humedad actual registrada por el sensor capacitivo ($\%$, ej. $56\%$).
* Factor $1000$: Conversión de metros cúbicos a litros/mililitros.

### Duración del Pulso de Riego ($t_{riego}$):
Conociendo el caudal nominal de la electrobomba ($Q = 25\text{ ml/s}$):

$$t_{riego} = \frac{V_{necesario}}{Q}$$

Sujeto al acotamiento determinista:
$$t_{min} \le t_{riego} \le t_{max}$$

---

## 3. Dinámica de Infiltración y Regla de Intervalo de Descanso ($\Delta_{min}$)

### Fenómeno de Flujo Preferencial y Bulbo Húmedo:
Cuando se inyecta agua mediante goteros o aspersión en la superficie del sustrato:
1. Durante los primeros $10 - 20\text{ segundos}$, el agua desciende rápidamente por gravedad a través de los macroporos (flujo preferencial).
2. La absorción capilar horizontal hacia los microporos y las raíces es más lenta y está gobernada por la conductividad hidráulica no saturada ($K(\theta)$).
3. Si la bomba sigue inyectando agua sin pausa, se produce **encharcamiento superficial y lavado de nutrientes (lixiviación)** por el fondo del contenedor.

### Justificación Edafológica del Guardrail $\Delta_{min} \ge 15\text{ minutos}$:
* **Homogeneización del sensor:** El sensor capacitivo no detecta inmediatamente la totalidad del agua inyectada; el bulbo húmedo requiere entre $10$ y $18\text{ minutos}$ para estabilizarse a la profundidad de inserción de los electrodos.
* **Oxigenación:** Permite la expulsión del $\text{CO}_2$ radicular y la entrada de aire fresco a los poros intermedios.
* **Protección del motor:** Evita el ciclado térmico rápido del relé electromecánico y la mini-bomba.
