# 03. Modelo Agrometeorológico FAO-56 y Especificación de Hardware

## 1. Evolución y Trazabilidad del Hardware de Campo

A lo largo del desarrollo del proyecto, la instrumentación física evolucionó desde un prototipo básico hasta una estación agrometeorológica de mayor precisión. El software soporta **ambas configuraciones** de forma transparente:

| Subsistema | Propuesta Inicial (Ago 2026) | Avance Intermedio (Sep 2026) | Estación Final Implementada (`hardware.py`) | Mitigación en Software |
| :--- | :--- | :--- | :--- | :--- |
| **Microcontrolador** | ESP32 DevKit V1 | ESP32 DevKit V1 | **ESP32 (Wi-Fi MQTT + USB Serial 115200 bps)** | Watchdog de 30 s + Fallback automático a PySerial (`M2MBridge`). |
| **Humedad de Suelo** | 1 Sonda Capacitiva v1.2 (ADC 12 bits) | 2 Sondas Capacitivas v1.2 | **1 Sonda Capacitiva Analógica v1.2 (GPIO 34, ADC 12 bits)** | Ecuación `F01`/`F02` + Filtro Térmico/Hampel/Kalman + Detector `calidad_sonda_unica` (`F30`) + HITL (`C05`–`C08`). |
| **Clima (Aire)** | DHT22 (GPIO 4) | SHT41 / AHT20 (I2C) | **Combo AHT21 + ENS160 (I2C)** (con soporte legacy DHT22 en firmware) | Ecuación `F33`: resta `offset_t = 2.0 °C` por autocalentamiento de la placa calefactora del ENS160 (`C01`–`C04`). |
| **Radiación Solar** | Fotorresistencia LDR (GPIO 32) | BH1750 (I2C) | ** Luxómetro Digital VEML7700 (I2C, 0–120 000 lx)** (y soporte normalizado `[0,1]`) | Ecuación `F24`: estimación de radiación solar $R_s$ desde iluminancia con bandera `luz_saturada` a $120\,000\text{ lx}$ (`C09`–`C10`). |
| **Actuación Hidráulica** | Módulo Relé 5V + Mini bomba sumergible | Electroválvula / Relé | **Driver Puente H L298N + Mini Bomba de Diafragma R385 (GPIO 26)** | Ecuación `F34`: caída de tensión de $2.0\text{ V}$ en L298N y compensación de cebado $t_0 \in [1.0, 1.5]\text{ s}$ (`C11`–`C16`). |

---

## 2. Reconciliación de Perfiles Edafológicos y Cultivos

En los informes previos del proyecto se analizaron dos sustratos distintos. Ambos están formalmente parametrizados en [`core/models/zona_cultivo.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/models/zona_cultivo.py#L22-L54) (`PERFILES_SUELO`), siendo **Suelo Franco-Arenoso** el perfil canónico de producción en Cartagena de Indias ($\varphi = 10.39^\circ\text{ N}$):

### 2.1. Perfil Canónico Activo: `FRANCO_ARENOSO` (*Sandy Loam*, Saxton & Rawls USDA 2006)
- **Capacidad de Campo ($\theta_{FC}$ a $-33\text{ kPa}$):** $0.18\text{ m}^3/\text{m}^3$ ($18.0\%$)
- **Punto de Marchitez Permanente ($\theta_{WP}$ a $-1500\text{ kPa}$):** $0.08\text{ m}^3/\text{m}^3$ ($8.0\%$)
- **Porosidad de Saturación ($\theta_{\text{sat}}$):** $0.43\text{ m}^3/\text{m}^3$ ($43.0\%$)
- **Velocidad de Infiltración Básica ($I_b$):** $25.0\text{ mm/h}$ (rango $20\text{–}30\text{ mm/h}$) $\rightarrow$ exige descanso $\Delta_{\min} \ge 20.0\text{ min}$.
- **Cultivos Supervisados:**
  1. **Zona 1 (`crear_zona_pimenton`):** *Capsicum annuum* / *Capsicum spp.* (Pimentón / Ají Dulce) — $Z_r = 0.20\text{ m}$, $p = 0.30 \implies TAW = 20.0\text{ mm}$, $RAW = 6.0\text{ mm}$, $\theta_{\text{umbral}} = 15.0\%$.
  2. **Zona 2 (`crear_zona_albahaca`, Bioindicador):** *Ocimum basilicum* (Albahaca) — $Z_r = 0.12\text{ m}$, $p = 0.25 \implies TAW = 12.0\text{ mm}$, $RAW = 3.0\text{ mm}$, $\theta_{\text{umbral}} = 15.5\%$.

### 2.2. Perfil Alternativo: `SUSTRATO_TURBA_CASCARILLA` (Maceta Orgánica 70% Turba + 30% Cascarilla)
- **Parámetros:** $\theta_{FC} = 0.35$ ($35.0\%$), $\theta_{WP} = 0.15$ ($15.0\%$), $\theta_{\text{sat}} = 0.65$ ($65.0\%$), $I_b = 50.0\text{ mm/h}$.
- **Activación:** Mediante `zona.aplicar_perfil_sustrato("SUSTRATO_TURBA_CASCARILLA")` o ajuste empírico post-drenaje con `zona.calibrar_capacidad_campo_empirica(theta_medido_2h_post_saturacion)`.

---

## 3. Catálogo Certificado de las 34 Ecuaciones (`F01`–`F34`)

Todas las ecuaciones están implementadas en [`core/services/agro_formulas.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/services/agro_formulas.py), [`core/models/zona_cultivo.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/models/zona_cultivo.py), [`core/services/monitoreo.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/services/monitoreo.py) y [`core/services/hardware.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/services/hardware.py):

| Código | Nombre de la Ecuación | Expresión Matemática | Función en Código |
| :---: | :--- | :--- | :--- |
| **F01** | Conversión ADC a humedad relativa ($H\%$) | $H = \text{clip}\!\left(100 \cdot \frac{R_s - \text{ADC}}{R_s - R_h},\, 0,\, 100\right)$ | `agro_formulas.adc_a_humedad_relativa` |
| **F02** | Conversión ADC a $\theta$ volumétrica ($\%$) | $\theta = \text{clip}\!\left(\theta_{\text{sat}}\cdot 100 \cdot \frac{R_s - \text{ADC}}{R_s - R_h},\, 0,\, \theta_{\text{sat}}\cdot 100\right)$ | `agro_formulas.adc_a_theta` |
| **F03** | Agua Total Disponible ($TAW$) | $TAW = 1000 \cdot (\theta_{FC} - \theta_{WP}) \cdot Z_r$ | `ZonaCultivo.taw_mm` |
| **F04** | Agua Fácilmente Aprovechable ($RAW$) | $RAW = p \cdot TAW$ | `ZonaCultivo.raw_mm` |
| **F05** | Umbral crítico volumétrico ($\theta_{\text{umbral}}$) | $\theta_{\text{umbral}} = [\theta_{FC} - p(\theta_{FC} - \theta_{WP})] \times 100$ | `ZonaCultivo.theta_umbral_pct` |
| **F06** | Clasificación edáfica (`MALO`/`BUENO`/`MUY_BUENO`) | $\theta < \theta_{\text{umbral}} \to \text{MALO};\ \theta < \theta_{\text{mb}} \to \text{BUENO};\ \text{sino MUY\_BUENO}$ | `ZonaCultivo.estado_suelo` |
| **F07** | Agotamiento hídrico radicular ($D_r$) | $D_r = \max(0,\, 1000 \cdot (\theta_{FC} - \theta/100) \cdot Z_r)$ | `ZonaCultivo.dr_mm` |
| **F08** | Índice de Agotamiento ($IA$) | $IA = \text{clip}(D_r / TAW,\, 0,\, 1)$ | `ZonaCultivo.indice_agotamiento` |
| **F09** | Coeficiente de estrés hídrico ($K_s$, FAO-56 Ec. 84) | $K_s = \text{clip}\!\left(\frac{TAW - D_r}{(1 - p)\cdot TAW},\, 0,\, 1\right)$ si $D_r > RAW$, sino $1.0$ | `ZonaCultivo.ks` |
| **F10** | Presión de vapor de saturación ($e_s$, Tetens) | $e_s(T) = 0.6108 \cdot \exp\!\left(\frac{17.27 T}{T + 237.3}\right)$ | `agro_formulas.es_kpa` |
| **F11** | Presión real de vapor ($e_a$) | $e_a = e_s(T) \cdot \frac{\text{clip}(HR, 0, 100)}{100}$ | `agro_formulas.ea_kpa` |
| **F12** | Déficit de Presión de Vapor ($VPD$) | $VPD = \max(0,\, e_s(T) - e_a(T, HR))$ | `agro_formulas.vpd_kpa` |
| **F13** | Punto de rocío ($T_{\text{rocío}}$, Magnus) | $\gamma = \ln(HR/100) + \frac{17.27 T}{237.3 + T},\ T_d = \frac{237.3 \gamma}{17.27 - \gamma}$ | `agro_formulas.punto_rocio_c` |
| **F14** | Estado térmico por especie y régimen | Bandas térmicas diurnas/nocturnas para *Capsicum* y *Ocimum* | `monitoreo.estado_temperatura` |
| **F15** | Estado de humedad relativa ($HR$) | $HR < 40\% \to \text{BAJA};\ HR > 85\% \to \text{ALTA (riesgo fúngico)}$ | `monitoreo.estado_hr` |
| **F16** | Clasificación de $VPD$ por etapa fenológica | Compara $VPD$ contra $[VPD_{\min}, VPD_{\max}]$ de la etapa activa | `EtapaFenologica.estado_vpd` |
| **F17** | Declinación solar ($\delta$, FAO-56 Ec. 24) | $\delta = 0.409 \sin\!\left(\frac{2\pi}{365}J - 1.39\right)$ | `agro_formulas.declinacion_solar_rad` |
| **F18** | Distancia relativa Tierra-Sol ($d_r$, Ec. 23) | $d_r = 1 + 0.033 \cos\!\left(\frac{2\pi}{365}J\right)$ | `agro_formulas.distancia_relativa_tierra_sol` |
| **F19** | Ángulo horario de puesta del sol ($\omega_s$, Ec. 25) | $\omega_s = \arccos(\text{clip}(-\tan\varphi \tan\delta,\, -1,\, 1))$ | `agro_formulas.angulo_horario_puesta_sol_rad` |
| **F20** | Radiación extraterrestre ($R_a$, FAO-56 Ec. 21) | $R_a = \frac{24(60)}{\pi} G_{sc} d_r [\omega_s \sin\varphi \sin\delta + \cos\varphi \cos\delta \sin\omega_s]$ | `agro_formulas.ra_mm` |
| **F21** | $ET_0$ Hargreaves-Samani bajo cubierta | $ET_0 = 0.0023 (T_{\text{media}} + 17.8)\sqrt{\max(0, T_{\max}-T_{\min})} R_a k_{\text{cub}}$ | `agro_formulas.et0_hargreaves` |
| **F22** | Coeficiente de cultivo dinámico ($K_c$) | Interpolación lineal en etapa de Desarrollo; constante en Inicial/Media | `EtapaFenologica.kc` |
| **F23** | Evapotranspiración del cultivo ($ET_c$ y $ET_{c,\text{aj}}$) | $ET_c = K_c \cdot ET_0,\quad ET_{c,\text{aj}} = K_s \cdot K_c \cdot ET_0$ | `agro_formulas.etc_cultivo` / `etc_ajustada` |
| **F24** | Conversión Iluminancia ($\text{lx}$) a $R_s$ | $R_s = \frac{\text{lux} \cdot 0.0079 \cdot \text{horas\_luz} \cdot 3600}{10^6}\ [\text{MJ m}^{-2}\text{d}^{-1}]$ | `agro_formulas.lux_a_rs_mj_m2_dia` |
| **F25** | Tasa teórica de secado edáfico ($\%/\text{h}$) | $r_{\text{teo}} = \frac{ET_c}{240 \cdot Z_r}$ | `agro_formulas.tasa_secado_media_pct_h` |
| **F26** | Pendiente empírica OLS y bondad de ajuste $R^2$ | Regresión lineal por mínimos cuadrados ordinarios sobre ventana temporal | `agro_formulas.pendiente_ols_y_r2` |
| **F27** | Tiempo proyectado hasta el umbral crítico ($t_{\text{umbral}}$) | $t_{\text{umbral}} = \frac{\theta - \theta_{\text{umbral}}}{r}\ [\text{h}]\quad (\text{si } r > 0.01)$ | `agro_formulas.calcular_tiempo_al_umbral_h` |
| **F28** | Volumen neto y bruto de reposición ($\text{mL}$) | $V_{\text{neto}} = 1000 \cdot D_r \cdot A,\quad V_{\text{bruto}} = V_{\text{neto}} / \eta$ | `ZonaCultivo.volumen_ml` |
| **F29** | Fraccionamiento en pulsos por infiltración $I_b$ | $V_{\max,\text{pulso}} = I_b \cdot A \cdot 1000 \cdot (t_{\max}/3600) \cdot 20$ | `ZonaCultivo.plan_pulsos` |
| **F30** | Verificación post-riego y calidad de sonda única | $\Delta\theta_{\text{riego}} \ge 1.0\text{ pp} \to \text{OK}$, sino `SIN_INCREMENTO_POST_RIEGO` | `monitoreo.estado_respuesta_riego` / `calidad_sonda_unica` |
| **F31** | Validador determinista de propuestas del Agente | Verifica citas $\subseteq$ recuperadas, $[t_{\min}, t_{\max}]$, $\Delta_{\min}$, saturación y vol. diario | `monitoreo.validar_propuesta_agente` |
| **F32** | Compensación de arranque y cebado de bomba ($t_0$) | $t_{\text{pulso}} = \frac{V_{\text{pulso}}}{Q} + t_0$ | `hardware.pulsos_con_arranque` |
| **F33** | Compensación térmica por autocalentamiento ENS160 | $T_{\text{aire}} = T_{\text{AHT21}} - \text{offset}_T\quad (\text{offset}_T \approx 2.0^\circ\text{C})$ | `hardware.corregir_temperatura_aht21` |
| **F34** | Voltaje efectivo en bomba R385 con driver L298N | $V_{\text{bomba}} = \max(0,\, V_{\text{fuente}} - 2.0\text{ V})$ | `hardware.voltaje_efectivo_bomba` |
