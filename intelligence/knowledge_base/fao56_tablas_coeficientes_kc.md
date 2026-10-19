# FAO-56: Coeficientes de Cultivo (Kc) y Duración de Etapas Fenológicas

> **Referencia Oficial:** Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). *Crop evapotranspiration: Guidelines for computing crop water requirements* (FAO Irrigation and Drainage Paper No. 56). Roma: Food and Agriculture Organization of the United Nations. Capítulos 6 y 7, Tablas 11 y 12.

---

## 1. Fundamento de Evapotranspiración y Coeficiente Dual/Simple

La evapotranspiración de un cultivo bajo condiciones estándar ($ET_c$) representa la pérdida combinada de agua por transpiración foliar y evaporación del suelo o sustrato:

$$ET_c = K_c \cdot ET_0$$

Donde:
* $ET_0$: Evapotranspiración de referencia calculada mediante el método FAO Penman-Monteith (mm/día).
* $K_c$: Coeficiente de cultivo adimensional que integra las características fisiológicas, altura del cultivo, resistencia estomática y grado de cobertura del suelo.
* En cultivos protegidos bajo cubierta (invernaderos y microtúneles), la radiación solar incidente se reduce entre un $20\%$ y $30\%$ por la cubierta plástica, mientras que la humedad relativa suele ser mayor y la velocidad del viento ($u_2$) es muy baja ($u_2 < 1.0\text{ m/s}$), amortiguando la $ET_0$ pero requiriendo un ajuste riguroso del $K_c$.

---

## 2. Duración de Etapas Fenológicas ($L_{stage}$) en Clima Cálido/Tropical

El ciclo biológico se divide en cuatro fases según la FAO-56. Para regiones tropicales y condiciones bajo cubierta, las duraciones estándar en días ($L$) se especifican a continuación:

| Especie Cultivada | Nombre Científico | Inicial ($L_{ini}$) | Desarrollo ($L_{dev}$) | Media Estación ($L_{mid}$) | Final ($L_{end}$) | Ciclo Total (días) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Lechuga (Hoja/Cogollo)** | *Lactuca sativa* | 15 - 20 | 25 - 30 | 25 - 30 | 10 | 75 - 90 |
| **Tomate (Indeterminado)** | *Solanum lycopersicum* | 25 - 30 | 40 - 45 | 50 - 60 | 25 - 30 | 140 - 165 |
| **Albahaca** | *Ocimum basilicum* | 15 - 18 | 20 - 25 | 25 - 30 | 10 - 15 | 70 - 88 |
| **Pimentón / Pimiento** | *Capsicum annuum* | 20 - 25 | 35 - 40 | 40 - 50 | 20 - 25 | 115 - 140 |

---

## 3. Coeficientes de Cultivo Oficiales ($K_c$) (Tablas 11 y 12 FAO-56)

Los valores estándar de $K_c$ representan condiciones no estresadas y buen manejo del agua:

| Especie | $K_{c, ini}$ (Inicial) | $K_{c, mid}$ (Media Estación) | $K_{c, end}$ (Final/Cosecha) | Altura Máx. ($h$, m) | Observación Fenológica Crítica |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Lechuga** | **0.70** | **1.00** | **0.95** | 0.30 | Sensible al estrés en cogollado; no tolera déficit hídrico prolongado. |
| **Tomate** | **0.60** | **1.15** | **0.70 - 0.80** | 1.50 - 2.00 | Floración y cuajado son etapas críticas. En maduración se reduce $K_c$. |
| **Albahaca** | **0.70** | **1.10** | **1.00** | 0.50 | Cosecha de brotes tiernos exige turgencia celular constante. |
| **Pimentón** | **0.60** | **1.05** | **0.85** | 0.80 | Sensible a la asfixia radicular; requiere drenaje excelente. |

---

## 4. Ajuste Dinámico de $K_c$ por Clima Local (Ecuación 62 FAO-56)

Cuando la humedad relativa mínima ($RH_{min}$) difiere del $45\%$ estándar o la velocidad del viento ($u_2$) difiere de $2\text{ m/s}$, el valor de $K_{c, mid}$ y $K_{c, end}$ debe corregirse dinámicamente mediante:

$$K_{c, mid} = K_{c, mid(Tab)} + \left[ 0.04 \cdot (u_2 - 2) - 0.004 \cdot (RH_{min} - 45) \right] \cdot \left(\frac{h}{3}\right)^{0.3}$$

Donde:
* $u_2$: Velocidad del viento a 2 metros de altura ($\text{m/s}$). En invernadero cerrado se asume $u_2 \approx 0.5\text{ m/s}$.
* $RH_{min}$: Humedad relativa diaria mínima ($\%$).
* $h$: Altura media del cultivo ($\text{m}$).

**Regla de aplicación práctica:** En condiciones de alta temperatura y baja humedad relativa (mediodía soleado), el factor correctivo incrementa el $K_c$ entre un $5\%$ y un $12\%$, aumentando la demanda hídrica calculada por el agente de decisión.
