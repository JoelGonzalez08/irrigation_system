# Física de Sustratos, Suelo Franco-Arenoso y Dinámica Hídrica en Cultivos Bajo Cubierta

> **Referencias Técnicas:**
> - Saxton, K. E., & Rawls, W. J. (2006). *Soil Water Characteristic Estimates by Texture and Organic Matter for Hydrologic Solutions*. Soil Science Society of America Journal, 70(5), 1569–1578 (USDA).
> - Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). *Crop Evapotranspiration — Guidelines for Computing Crop Water Requirements*. FAO Irrigation and Drainage Paper 56.
> - Handreck, K. A., & Black, N. D. (2002). *Growing Media for Ornamental Plants and Turf*. UNSW Press.

---

## 1. Propiedades Hidrofísicas de Suelos y Sustratos en Contenedores y Camas

A diferencia del suelo a campo abierto con perfil infinito, los cultivos bajo cubierta en bancales, camas o contenedores están limitados por la profundidad física del lecho ($15 - 30\text{ cm}$) y presentan una curva de retención característica única:

| Tipo de Sustrato / Textura USDA | Capacidad de Campo ($\theta_{FC}$, % vol) | Punto de Marchitez ($\theta_{WP}$, % vol) | Porosidad Total ($\theta_{sat}$, % vol) | Densidad Aparente ($\rho_b$, g/cm³) | Velocidad de Infiltración Básica ($I_b$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Suelo Franco-Arenoso (Sandy Loam, USDA Saxton & Rawls 2006)** | **18.0 %** ($0.18\text{ m}^3/\text{m}^3$ a $-33\text{ kPa}$) | **8.0 %** ($0.08\text{ m}^3/\text{m}^3$ a $-1500\text{ kPa}$) | **40.0 %** ($0.40\text{ m}^3/\text{m}^3$) | 1.45 - 1.55 | **20 - 30 mm/h** (nominal **25.0 mm/h**) |
| **Suelo Franco / Tierra Negra** | **30 - 36 %** | **12 - 15 %** | 45 - 50 % | 1.15 - 1.30 | Moderada ($15 - 25\text{ mm/h}$) |
| **Fibra de Coco (Cocopeat)** | **55 - 65 %** | **18 - 22 %** | 85 - 92 % | 0.08 - 0.14 | Muy Alta ($> 80\text{ mm/h}$) |
| **Mezcla Comercial (Tierra + Cascarilla + Perlita)** | **40 - 50 %** | **15 - 18 %** | 65 - 75 % | 0.45 - 0.65 | Alta ($40 - 60\text{ mm/h}$) |

---

## 2. Hidrología Certificada del Suelo Franco-Arenoso (Sandy Loam — Perfil Base del Proyecto)

Para el sustrato oficial del banco experimental (**Suelo Franco-Arenoso**, `SUELO_FRANCO_ARENOSO`), los parámetros físicos certificados por **Saxton & Rawls (USDA, 2006)** y **FAO-56 (Tabla 19)** con profundidad radicular efectiva $Z_r = 0.20\text{ m}$ y fracción de agotamiento admisible de Pimentón ($p = 0.30$) son:

1. **Capacidad de Campo ($\theta_{FC}$ a $-33\text{ kPa}$):** $\theta_{FC} = 0.18\text{ m}^3/\text{m}^3$ ($18.0\%$ volumétrico).
2. **Punto de Marchitez Permanente ($\theta_{WP}$ a $-1500\text{ kPa}$):** $\theta_{WP} = 0.08\text{ m}^3/\text{m}^3$ ($8.0\%$ volumétrico).
3. **Agua Total Disponible ($\text{TAW}$, Ecuación F03):**
   $$\text{TAW} = 1000 \cdot (\theta_{FC} - \theta_{WP}) \cdot Z_r = 1000 \cdot (0.18 - 0.08) \cdot 0.20 = 20.0\text{ mm}$$
4. **Agua Fácilmente Aprovechable ($\text{RAW}$, Ecuación F04):**
   $$\text{RAW} = p \cdot \text{TAW} = 0.30 \cdot 20.0\text{ mm} = 6.0\text{ mm}$$
5. **Umbral Crítico de Riego ($\theta_{\text{umbral}}$, Ecuación F05):**
   $$\theta_{\text{umbral}} = \theta_{FC} - p \cdot (\theta_{FC} - \theta_{WP}) = 0.18 - 0.30 \cdot (0.18 - 0.08) = 0.15\text{ m}^3/\text{m}^3 = 15.0\%$$
6. **Clasificación de Estados Hídricos del Suelo Franco-Arenoso (Ecuación F08):**
   - **SATURADO / EXCESO:** $\theta > 40.0\%$ (riesgo de hipoxia radicular y asfixia).
   - **MUY BUENO (Óptimo superior):** $16.0\% \le \theta \le 40.0\%$ (bloqueo de riego; perfil en Capacidad de Campo).
   - **BUENO (Zona de evaluación predictiva Nivel 3):** $15.0\% \le \theta < 16.0\%$ (sin estrés actual, pero sujeto a riego preventivo si el motor detecta anomalía térmica o $\text{VPD}$ alto).
   - **BAJO (Activación determinista Nivel 2):** $8.0\% < \theta < 15.0\%$ ($D_r > \text{RAW} = 6.0\text{ mm}$; requiere reposición fraccionada inmediata).
   - **CRÍTICO (Emergencia hídrica):** $\theta \le 8.0\%$ ($\theta \le \theta_{WP}$; marchitez permanente inminente).

---

## 3. Traducción de Lectura Capacitiva a Volumen de Reposición (Déficit Hídrico)

El sensor capacitivo de humedad mide la constante dieléctrica del medio, reportando el contenido volumétrico de agua ($\theta$, $\%$).

### Ecuación de Balance para Dosificación de Riego por Déficit (F07 y F28):
El agotamiento hídrico en la zona radicular ($D_r$, en $\text{mm}$) y el volumen bruto a reponer ($V_{\text{bruto}}$, en $\text{ml}$) para un área de cama $A_{\text{cama}}$ y eficiencia de aplicación $\eta = 0.90$ son:

$$D_r = 1000 \cdot (\theta_{FC} - \theta) \cdot Z_r$$

$$V_{\text{bruto}} = \frac{D_r \cdot A_{\text{cama}}}{\eta} \cdot 1000\text{ (en ml)}$$

Para sustratos orgánicos en contenedor donde se expresa $H_{\text{target}}$ en porcentaje ($\%$), equivale a:
$$V_{\text{necesario}} = A_{\text{cama}} \cdot Z_r \cdot \frac{H_{\text{target}} - H(t)}{100} \cdot 1000$$

### Duración del Pulso de Riego ($t_{\text{riego}}$) y Fraccionamiento por Infiltración ($I_b$):
Conociendo el caudal nominal de la electrobomba ($Q$) y la **Velocidad de Infiltración Básica del Suelo Franco-Arenoso ($I_b = 20 - 30\text{ mm/h}$, nominal $25.0\text{ mm/h}$)**:
- Si la tasa de aplicación de la bomba supera $I_b$, el volumen bruto se divide en **pulsos fraccionados** (Ecuación F29) añadiendo el tiempo muerto de cebado de la bomba R385 ($t_0 = 1.5\text{ s}$, Ecuación F26) a cada sub-pulso.
- Todo pulso individual está sujeto al acotamiento determinista:
  $$t_{\min} \le t_{\text{riego}} \le t_{\max}$$

---

## 4. Dinámica de Infiltración y Regla de Intervalo de Descanso ($\Delta_{\min}$)

### Fenómeno de Flujo Preferencial y Bulbo Húmedo:
Cuando se inyecta agua mediante goteros o microtubos en la superficie del suelo franco-arenoso:
1. Durante los primeros $10 - 20\text{ segundos}$, el agua desciende rápidamente por gravedad a través de los macroporos (flujo preferencial).
2. La redistribución capilar horizontal hacia los microporos y las raíces está gobernada por la conductividad hidráulica no saturada $K(\theta)$ y la velocidad de infiltración básica $I_b = 20 - 30\text{ mm/h}$.
3. Si la bomba sigue inyectando agua sin pausa, se supera la capacidad de infiltración del suelo franco-arenoso y se produce **escorrentía superficial, percolación profunda y lavado de nutrientes (lixiviación)**.

### Justificación Edafológica del Guardrail $\Delta_{\min}$ ($15 - 20\text{ minutos}$):
* **Homogeneización del bulbo húmedo en la sonda única:** El sensor capacitivo requiere entre $15$ y $20\text{ minutos}$ para que el frente húmedo se redistribuya hasta la profundidad de los electrodos.
* **Oxigenación radicular:** Permite la expulsión del $\text{CO}_2$ y la entrada de oxígeno a los poros intermedios.
* **Protección del motor R385 y puente H L298N:** Evita el sobrecalentamiento térmico y la caída de tensión repetitiva sobre el bus de $5\text{ V}$.
