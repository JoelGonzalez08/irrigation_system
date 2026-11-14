# Reglas del Motor Determinista (Nivel 2), Contrato Diagnóstico y Gobernanza del Agente (Nivel 3)

> **Propósito (Capa 2 del RAG — Sistema y Código):** Este documento formaliza las leyes matemáticas (`F01`–`F34`), las variables derivadas (`D1`–`D20`), las reglas de bloqueo de relés y los guardrails de seguridad implementados en `core/models/agro_formulas.py` y `core/services/etapas.py`. El agente de Nivel 3 debe consultar y citar este documento para diagnosticar por qué se activó o bloqueó la bomba y para auditar cualquier cálculo de riego.

---

## 1. Catálogo de las 34 Fórmulas Físicas y Agronómicas (`F01` a `F34`)

### Bloque I — Suelo y Calibración Capacitiva (`F01`–`F10`)
* **F01 (`adc_a_humedad_volumetrica`):** Conversión lineal inversa del ADC (12 bits) a contenido volumétrico $\theta(\%)$ acotado en $[0, \theta_{\text{sat}}]$.
* **F02 (`FiltroEdafologico`):** Filtrado en cascada **Hampel** (mediana + $3\sigma_{\text{MAD}}$) + **Kalman 1D** ($Q=10^{-5}, R=0.04$).
* **F03 (`calcular_taw`):** Agua Total Disponible $\text{TAW} = 1000 \cdot (\theta_{FC} - \theta_{WP}) \cdot Z_r$. En Suelo Franco-Arenoso ($\theta_{FC}=0.18, \theta_{WP}=0.08, Z_r=0.20\text{ m}$): $\text{TAW} = 20.0\text{ mm}$.
* **F04 (`calcular_raw`):** Agua Fácilmente Aprovechable $\text{RAW} = p \cdot \text{TAW}$. Para Pimentón ($p=0.30$): $\text{RAW} = 6.0\text{ mm}$.
* **F05 (`calcular_umbral_riego_volumetrico`):** Umbral volumétrico de riego $\theta_{\text{umbral}} = \theta_{FC} - p \cdot (\theta_{FC} - \theta_{WP}) = 15.0\%$.
* **F06 (`calcular_ks`):** Factor de estrés hídrico $K_s = \frac{\text{TAW} - D_r}{(1 - p)\cdot \text{TAW}}$ cuando $D_r > \text{RAW}$, o $K_s = 1.0$ si $D_r \le \text{RAW}$.
* **F07 (`calcular_agotamiento_dr`):** Agotamiento actual en la zona radicular $D_r = 1000 \cdot (\theta_{FC} - \theta) \cdot Z_r\ (\text{mm})$.
* **F08 (`clasificar_estado_suelo`):** Clasifica la humedad en `CRITICO` ($\theta \le 8.0\%$), `BAJO` ($8.0\% < \theta < 15.0\%$), `BUENO` ($15.0\% \le \theta < 16.0\%$), `MUY_BUENO` ($16.0\% \le \theta \le 40.0\%$) o `SATURADO` ($\theta > 40.0\%$).
* **F09 (`calcular_indice_agotamiento_ia`):** Índice de Agotamiento $I_A = \text{clip}(D_r / \text{TAW}, 0, 1)$.
* **F10 (`balance_hidrico_diario`):** Ecuación maestra FAO-56 $D_{r,i} = D_{r,i-1} - I_i + ET_{c,i} + DP_i$.

### Bloque II — Microclima, Compensación Térmica y VPD (`F11`–`F19`)
* **F11 (`presion_saturacion_tetens`):** Presión de vapor de saturación $e_s(T) = 0.61078 \cdot \exp\left(\frac{17.27 T}{T + 237.3}\right)\ (\text{kPa})$.
* **F12 (`presion_vapor_actual`):** Presión real de vapor $e_a = e_s(T) \cdot \frac{HR}{100}\ (\text{kPa})$.
* **F13 y F14 (`compensar_aht21_Por_ens160`):** Corrige el autocalentamiento del calefactor MOX del ENS160 sobre el AHT21 ($T_{\text{real}} = T_{\text{raw}} - \Delta T_{\text{placa}}$) conservando la presión parcial de vapor $e_a$ antes de recalcular $HR_{\text{real}}$.
* **F15 (`calcular_vpd`):** Déficit de Presión de Vapor $\text{VPD} = \max(0, e_s(T_{\text{real}}) - e_a)\ (\text{kPa})$.
  * Banda ideal en Pimentón: $0.60 \le \text{VPD} \le 1.40\text{ kPa}$.
  * `VPD_BAJO` ($< 0.40\text{ kPa}$): Riesgo fúngico (*Botrytis* / *Phytophthora*).
  * `VPD_ALTO` ($> 1.60\text{ kPa}$): Demanda atmosférica excesiva; activa evaluación predictiva de Nivel 3 si el suelo está en `BUENO`.
* **F16 (`punto_rocio`):** Temperatura de punto de rocío $T_{\text{dew}}$ por inversión de Magnus-Tetens.
* **F17 (`clasificar_temperatura_cultivo`):** Evalúa régimen diurno ($\text{Lux} > 500\text{ lx}$, óptimo $18-27^\circ\text{C}$, `TEMPERATURA_ALERTA` $>32^\circ\text{C}$, `TEMPERATURA_CRITICA` $>35^\circ\text{C}$) y nocturno ($\text{Lux} \le 500\text{ lx}$, óptimo $15-18^\circ\text{C}$).
* **F18 (`grados_dia_crecimiento`):** Grados-Día acumulados $\text{GDD} = \max\left(0, \frac{T_{\max} + T_{\min}}{2} - T_{\text{base}}\right)$ con $T_{\text{base}} = 10^\circ\text{C}$.
* **F19 (`clasificar_calidad_aire_ens160`):** Evalúa $\text{eCO}_2$ (`CO2_LIMITANTE` $< 380\text{ ppm}$, óptimo $400-1000\text{ ppm}$) y $\text{TVOC}$ (`TVOC_ALTO` $> 500\text{ ppb}$).

### Bloque III — Radiación y Evapotranspiración (`F20`–`F24`)
* **F20 y F21 (`lux_a_par_umol`, `calcular_dli_acumulado`):** Conversión VEML7700 ($\text{PAR} = 0.0185 \cdot \text{Lux}$) e Integral de Luz Diaria ($\text{DLI}$).
* **F22 (`estimar_et0_interior_vpd_luz`):** Estimador local de $ET_0$ en interior combinando radiación VEML7700 y término aerodinámico de $\text{VPD}$ cuando no hay conexión a Open-Meteo.
* **F23 (`calcular_etc_fao56`):** Evapotranspiración real del cultivo $ET_c = ET_0 \cdot K_c \cdot K_s$.
* **F24 (`tiempo_estimado_hasta_umbral`):** Cinemática de secado $t_{\text{umbral}} = \frac{\theta - \theta_{\text{umbral}}}{|\text{pendiente}|}$.

### Bloque IV — Hidráulica, Bombas, Sonda Única y Guardrails (`F25`–`F34`)
* **F25 (`caudal_efectivo_bomba_l298n`):** Caudal corregido por caída de tensión en el puente H L298N.
* **F26 y F27 (`tiempo_bomba_con_cebado`, `pulsos_con_arranque`):** Añade el tiempo muerto de cebado $t_0 = 1.5\text{ s}$ a cada sub-pulso.
* **F28 (`volumen_bruto_reposicion_ml`):** Volumen bruto $V_{\text{bruto}} = \frac{D_r \cdot A_{\text{cama}}}{\eta} \cdot 1000$.
* **F29 (`fraccionar_riego_por_infiltracion`):** Divide el riego en $N$ pulsos para no exceder la velocidad de infiltración básica del suelo franco-arenoso ($I_b = 20 - 30\text{ mm/h}$) con pausa $\Delta_{\min} \ge 20\text{ min}$.
* **F30 (`calidad_sonda_unica`):** Diagnostica `OK`, `SOSPECHOSA` (`SALTO_ABRUPTO` o `SIN_RESPUESTA_POST_RIEGO`) o `FALLO` (`FUERA_RANGO`).
* **F31 (`validar_propuesta_agente`):** Guardrail cuádruple determinista.
* **F32 (`debe_invocar_nivel3`):** Compuerta determinista de activación del RAG Agéntico.
* **F33 (`indice_ahorro_hidrico`):** Ahorro porcentual respecto a riego fijo.
* **F34 (`lectura_adc_valida_post_riego`):** Bloqueo de lecturas ADC durante el bombeo y los $10\text{ s}$ posteriores al apagado.

---

## 2. Reglas de Bloqueo y Activación de la Bomba (¿Por qué encendió o se bloqueó el relé?)

Cuando el agricultor consulta por qué la bomba se activó o por qué permaneció apagada, el agente debe verificar en orden estricto las siguientes reglas del motor determinista (`core/services/etapas.py`):

1. **Bloqueo por Tiempo Mínimo de Infiltración ($\Delta_{\min}$):** Si el tiempo transcurrido desde el último riego (`min_desde_riego`) es menor que $\Delta_{\min}$ ($20\text{ min}$ en Suelo Franco-Arenoso / $15\text{ min}$ en contenedor), **la bomba se bloquea obligatoriamente** (`ESPERA_INFILTRACION`) para permitir que el bulbo húmedo se redistribuya a velocidad $I_b = 25\text{ mm/h}$ y evitar escorrentía o saturación superficial, incluso si $\theta < 15.0\%$.
2. **Bloqueo por Suelo Óptimo o Saturado (`MUY_BUENO` / `SATURADO`):** Si $\theta \ge 16.0\%$ en Suelo Franco-Arenoso (o $H \ge H_{\min}$ en sustrato orgánico), el agotamiento es nulo o mínimo ($D_r \le 4.0\text{ mm}$) y el guardrail determinista **prohíbe cualquier pulso de riego**.
3. **Bloqueo / Modo HITL por Anomalía de Sonda Única (`SONDA_SOSPECHOSA` o `FALLO`):**
   * Si la sonda reporta un valor fuera de rango físico ($\theta < 0\%$ o $\theta > 45\%$), el estado es `FALLO` y el riego autónomo se bloquea por completo.
   * Si la sonda presenta `SALTO_ABRUPTO` ($|\Delta\theta| > 8\%$) o `SIN_RESPUESTA_POST_RIEGO` (no subió $\ge +0.5\%$ tras regar), el hallazgo `SONDA_SOSPECHOSA` **bloquea la ejecución autónoma directa** y eleva la decisión a **Aprobación Humana (HITL)** para prevenir inundación por sonda desacoplada.
4. **Activación Determinista Directa (Nivel 2 — Sin consumir tokens de LLM):** Cuando $\theta < \theta_{\text{umbral}}$ ($15.0\%$ en suelo franco-arenoso) y se cumplió $\Delta_{\min}$ con sonda `OK`, el Nivel 2 activa la bomba directamente sin invocar al LLM.
5. **Compuerta de Invocación al Nivel 3 (`invoca_nivel3 == True`):** El agente predictivo RAG se invoca cuando el suelo está en la banda preventiva **`BUENO` ($15.0\% \le \theta < 16.0\%$)** y concurre al menos un factor de riesgo anticipado:
   * Demanda evaporativa crítica (`VPD_ALTO`, $\text{VPD} > 1.6\text{ kPa}$).
   * Estrés térmico diurno (`TEMPERATURA_ALERTA` $> 32^\circ\text{C}$ o `TEMPERATURA_CRITICA` $> 35^\circ\text{C}$).
   * Tiempo estimado hasta cruzar el umbral crítico $t_{\text{umbral}} < 4.0\text{ h}$.
   * O cuando existen hallazgos instrumentales (`SONDA_SOSPECHOSA`) que requieren diagnóstico explicable y ticket HITL.

---

## 3. Los 4 Guardrails Deterministas Inviolables sobre el Agente (`validar_propuesta_agente`)

Ninguna propuesta del agente (`proponer_riego`) puede llegar al relé físico sin superar simultáneamente estas cuatro validaciones:
1. **Guardrail 1 (Anti-Alucinación de Citas):** Todo ID de fragmento citado (`ids_citados`) debe pertenecer al conjunto de fragmentos realmente recuperados de la base vectorial en la sesión actual (`ids_citados` $\subseteq$ `ids_recuperados`) y no puede estar vacío.
2. **Guardrail 2 (Acotamiento Físico de Pulso):** La duración propuesta debe cumplir $t_{\min} \le t_{\text{propuesto}} \le t_{\max}$ (o ser recortada determinísticamente a dicho intervalo).
3. **Guardrail 3 (Pausa Hidráulica de Infiltración $\Delta_{\min}$):** `min_desde_ultimo_riego` $\ge \Delta_{\min}$.
4. **Guardrail 4 (Bloqueo por Humedad Superior o Saturación):** La humedad actual no puede encontrarse en `MUY_BUENO` ni `SATURADO`.
