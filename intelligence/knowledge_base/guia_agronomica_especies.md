# Guía Agronómica: Perfiles de Cultivo del Sistema IoT (Pimentón, Ají, Albahaca y Tomate)

> **Justificación del Diseño Agronómico:** El sistema se valida experimentalmente mediante especies hortícolas de alto valor bajo cubierta: **Pimentón / Ají Dulce y Picante (*Capsicum annuum* / *Capsicum spp.*)** como cultivo principal en **Suelo Franco-Arenoso**, **Albahaca (*Ocimum basilicum*)** como bioindicador fisiológico de respuesta rápida, y **Tomate (*Solanum lycopersicum*)** como cultivo de referencia comparativa.

---

## 1. Cultivo Principal: Pimentón / Ají (*Capsicum annuum* / *Capsicum spp.*)

* **Rol en el Sistema:** Cultivo comercial y productivo principal del prototipo.
* **Fisiología Térmica Diferenciada (Bandas Diurna y Nocturna — Ecuación F17):**
  * **Régimen Diurno (Fotoperíodo activo, Luz $> 500\text{ lx}$):**
    * **Banda Óptima Diurna:** $18.0^\circ\text{C} - 27.0^\circ\text{C}$ (máxima tasa fotosintética neta y cuajado de frutos).
    * **Umbral de Alerta Térmica (`TEMPERATURA_ALERTA`):** $> 32.0^\circ\text{C}$ (inicio de caída y abscisión de flores por inviabilidad del polen).
    * **Umbral Crítico de Estrés Térmico (`TEMPERATURA_CRITICA`):** $> 35.0^\circ\text{C}$ (cierre estomático severo y detención del crecimiento).
    * **Umbral de Frío Diurno:** $< 12.0^\circ\text{C}$.
  * **Régimen Nocturno (Oscuridad, Luz $\le 500\text{ lx}$):**
    * **Banda Óptima Nocturna:** $15.0^\circ\text{C} - 18.0^\circ\text{C}$ (favorece la translocación de fotoasimilados hacia el fruto y reduce pérdidas por respiración oscura).
    * **Alerta Nocturna por Calor:** $> 22.0^\circ\text{C}$ (exceso de respiración nocturna y flores débiles).
    * **Frío Crítico Nocturno:** $< 10.0^\circ\text{C}$ (daño por enfriamiento en tejidos jóvenes).
* **Parámetros Hidrofísicos en Suelo Franco-Arenoso (Saxton & Rawls, USDA 2006):**
  * **Capacidad de Campo ($\theta_{FC}$):** $18.0\%$ ($0.18\text{ m}^3/\text{m}^3$ a $-33\text{ kPa}$).
  * **Punto de Marchitez Permanente ($\theta_{WP}$):** $8.0\%$ ($0.08\text{ m}^3/\text{m}^3$ a $-1500\text{ kPa}$).
  * **Agua Total Disponible ($\text{TAW}$):** $20.0\text{ mm}$ (para profundidad radicular $Z_r = 0.20\text{ m}$).
  * **Agua Fácilmente Aprovechable ($\text{RAW}$):** $6.0\text{ mm}$ ($p = 0.30$).
  * **Umbral Volumétrico de Riego ($\theta_{\text{umbral}}$):** $15.0\%$ ($\text{BUENO}$ entre $15.0\%$ y $16.0\%$; $\text{MUY BUENO}$ $\ge 16.0\%$).
  * **Parámetros en Sustrato Orgánico / Contenedor Mixto:** Humedad crítica $H_c = 42.0\%$, banda óptima $[60.0\%, 75.0\%]$.
* **Coeficientes de Cultivo FAO-56 ($K_c$) y Etapas Fenológicas (125 días totales):**
  * **Inicial ($L_{\text{ini}} = 25\text{ días}$, días $1-25$):** $K_c = 0.60$, $Z_r = 0.15\text{ m}$, $p = 0.30$.
  * **Desarrollo ($L_{\text{dev}} = 35\text{ días}$, días $26-60$):** $K_c = 0.60 \rightarrow 1.05$, $Z_r = 0.20\text{ m}$, $p = 0.30$.
  * **Media / Fructificación ($L_{\text{mid}} = 40\text{ días}$, días $61-100$):** $K_c = 1.05$, $Z_r = 0.25\text{ m}$, $p = 0.25$ (alta sensibilidad en floración y cuajado).
  * **Final / Maduración ($L_{\text{end}} = 25\text{ días}$, días $101-125$):** $K_c = 0.90$, $Z_r = 0.25\text{ m}$, $p = 0.35$.
* **Estrategia de Riego Recomendada:** Pulsos volumétricos fraccionados según la velocidad de infiltración básica del suelo franco-arenoso ($I_b = 20 - 30\text{ mm/h}$, descanso $\Delta_{\min} \ge 20\text{ minutos}$) para prevenir asfixia radicular y *Phytophthora capsici*.

---

## 2. Cultivo Secundario / Indicador: Albahaca (*Ocimum basilicum*)

* **Rol en el Sistema:** Bioindicador fisiológico y visual de respuesta rápida.
* **Justificación Agronómica:**
  * **Alta Sensibilidad al Estrés Hídrico:** Tejidos herbáceos no lignificados con alta tasa de transpiración estomática. Ante un déficit en la zona radicular, experimenta un **marchitamiento visible acelerado (epinastia foliar)** en menos de $45\text{ minutos}$.
  * **Rápida Turgencia Post-Riego:** Tras la inyección de agua dosificada, recupera la presión de turgencia celular y la postura erecta en $15 - 30\text{ minutos}$.
* **Parámetros Edafológicos y de Riego:**
  * **En Suelo Franco-Arenoso:** $\theta_{FC} = 18.0\%$, $\theta_{WP} = 8.0\%$, fracción de agotamiento $p = 0.25$, umbral de riego $\theta_{\text{umbral}} = 15.5\%$.
  * **En Sustrato Orgánico:** Humedad crítica $H_c = 48.0\%$, banda óptima $[65.0\%, 80.0\%]$.
  * **Profundidad Radicular Efectiva ($Z_r$):** $0.15 - 0.25\text{ m}$ (raíz fasciculada muy superficial).
  * **Coeficientes de Cultivo FAO-56 ($K_c$):** $0.75$ (inicial) a $1.10$ (vegetativo pleno).
* **Estrategia de Riego Recomendada:** Riegos frecuentes de corta duración ($8 - 14\text{ segundos}$) con pausa $\Delta_{\min} \ge 15\text{ minutos}$ para mantener la humedad en los primeros $15\text{ cm}$ sin lixiviación.

---

## 3. Cultivo de Referencia en Invernadero: Tomate (*Solanum lycopersicum*)

* **Parámetros de Manejo y Humedad Crítica para Cultivo de Tomate:**
  * En sustrato hortícola bajo cubierta, la **humedad crítica para cultivo de tomate** se sitúa en $H_c = 40.0\%$, con una banda óptima operativa de $[60.0\%, 75.0\%]$ (y en suelo franco-arenoso $\theta_{\text{umbral}} = 14.0\%$ con $p = 0.40$).
  * Coeficientes $K_c$: $K_{c,\text{ini}} = 0.60$, $K_{c,\text{mid}} = 1.15$, $K_{c,\text{end}} = 0.80$.
  * Un descenso por debajo del umbral crítico durante el llenado de fruto provoca pudrición apical (*Blossom End Rot*) por deficiencia en el transporte de calcio ($\text{Ca}^{2+}$) e induce agrietamiento (*cracking*) si se aplica un pulso excesivo tras un periodo seco.

---

## 4. Matriz de Coexistencia Multizona en Invernadero

| Variable Operativa | Zona 1: *Capsicum annuum* (Pimentón / Ají) | Zona 2: *Ocimum basilicum* (Albahaca) |
| :--- | :---: | :---: |
| **Objetivo Experimental** | Producción sostenida y ahorro hídrico ($A \ge 15\%$) | Validación de tiempo de reacción y prevención de estrés |
| **Umbral en Suelo Franco-Arenoso** | $\theta_{\text{umbral}} = 15.0\%$ ($\text{RAW} = 6.0\text{ mm}$) | $\theta_{\text{umbral}} = 15.5\%$ ($\text{RAW} = 5.0\text{ mm}$) |
| **Banda Térmica Diurna / Nocturna** | Día: $18-27^\circ\text{C}$ (alerta $>32^\circ\text{C}$) / Noche: $15-18^\circ\text{C}$ | Día: $20-28^\circ\text{C}$ / Noche: $16-20^\circ\text{C}$ |
| **Velocidad de Infiltración Básica ($I_b$)** | $20 - 30\text{ mm/h}$ (nominal $25.0\text{ mm/h}$) | $20 - 30\text{ mm/h}$ |
| **Intervalo de Descanso ($\Delta_{\min}$)** | $20\text{ minutos}$ | $15\text{ minutos}$ |
