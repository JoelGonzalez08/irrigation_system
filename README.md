# Sistema Ciberfísico de Riego Inteligente y Predictivo en Agricultura Bajo Cubierta

Implementación integral de software en **Python 3.10+** basada en **Arquitectura Limpia de 4 Capas**, **Patrones de Diseño GoF** (`State`, `Strategy`, `Repository`, `Observer`), **Modelo Agrometeorológico FAO-56 / Tetens / Hargreaves-Samani**, **Capa de Mitigación de Hardware Físico (`hardware.py`)**, **Filtrado Digital Edafológico (Kalman 1D + Hampel)** e **Inteligencia Artificial Híbrida (Regresión + RAG sobre ChromaDB + Gemini API)**.

---

## Arquitectura del Sistema (4 Capas)

El repositorio materializa una separación estricta de responsabilidades entre el **Plano de Control Determinista (Niveles 1 y 2)** y el **Plano de Inferencia Cognitiva (Nivel 3)**:

```text
irrigation_system/
├── config/                     # Parametrización centralizada y umbrales físicos
│   └── settings.py
├── core/                       # CAPA 1: Dominio, Fórmulas FAO-56, Hardware y Máquina de Estados
│   ├── models/                 # Entidades de dominio (ZonaCultivo, Sensor, LecturaSensor, Actuador, EventoRiego)
│   │   └── agro_formulas.py    # Catálogo matemático puro F01..F34 y D1..D20 (FAO-56, Tetens, Hargreaves)
│   ├── services/               # Servicios de dominio, monitoreo, etapas, sustrato, filtro y hardware
│   │   ├── agro_formulas.py    # Reexportación de fórmulas y alias canónicos (es_kpa, PIMENTON)
│   │   ├── hardware.py         # Mitigación física de sensores y actuadores reales (C01..C26)
│   │   ├── signal_filter.py    # FiltroKalman1D, DetectorAnomaliasHampel, CompensadorTermico, FiltroEdafolico
│   │   ├── mlops_worker.py     # Hilo de reentrenamiento periódico en segundo plano (MLOps)
│   │   ├── monitoreo.py        # Pipeline de ciclo principal, clasificación de rangos y arbitraje Nivel 2 / Nivel 3
│   │   ├── etapas.py           # Etapas fenológicas y contrato de diagnóstico para el LLM (diagnosticar)
│   │   ├── sustrato.py         # PerfilSustrato en modo relativo (pre-calibración) o calibrado gravimétricamente
│   │   ├── analysis_service.py # Analítica histórica de series temporales
│   │   └── experimental_validator.py # Validador cuasiexperimental (F31, F32, F33)
│   ├── state_machine/          # Patrón GoF State: ControladorRiego y 8 estados/subestados UML
│   └── strategies/             # Patrón GoF Strategy: EstrategiaUmbralFijo, EstrategiaPredictiva, EstrategiaManual
├── intelligence/               # CAPA 2: Inteligencia Predictiva y Cognitiva (RAG + Gemini)
│   ├── predictor.py            # Motor de regresión sobre series temporales y proyección de agotamiento hídrico
│   ├── vector_store.py         # Gestor de base vectorial local ChromaDB (conocimiento agronómico)
│   ├── rag_engine.py           # AgentePredictivoRAG (Construcción de prompt estructurado + auditoría JSON)
│   └── gemini_agent.py         # Cliente de inferencia cognitiva con Gemini API y fallback heurístico seguro
├── infrastructure/             # CAPA 3: Persistencia SQLite (WAL), Buffer Local y Comunicación M2M
│   ├── persistence/            # Patrón GoF Repository (operativa.db + buffer_contingencia.jsonl)
│   └── communication/          # Cliente MQTT con Watchdog, Contingencia Serial RS-232/USB y M2MBridge
├── presentation/               # CAPA 4: Interfaz Hombre-Máquina (HMI) en PySide6 + PyQtGraph
│   └── hmi/                    # Dashboard en tiempo real, login, temas, widgets, override manual y paro de emergencia
├── simulator/                  # Simulador Virtual de Nodo ESP32 con física de secado e infiltración
│   └── virtual_esp32.py
├── tests/                      # Suite de pruebas unitarias, agrometeorológicas y de integración M2M
│   ├── unit/
│   └── integration/
├── main.py                     # Punto de entrada de demostración y simulación integral por consola
└── run_hmi.py                  # Lanzador directo de la interfaz gráfica HMI en PySide6
```

---

## Modelo Agrometeorológico y Físico Implementado (`F01`–`F34` / `D1`–`D20`)

El núcleo del sistema calcula en cada ciclo (15 minutos en operación normal) el estado hídrico del contenedor y la demanda atmosférica bajo cubierta en **Cartagena de Indias ($\phi = 10.3910^\circ\text{N}$)**:

1. **Conversión y Validación de Sensores (`F01`, `F02`, `D1`–`D3`)**:
   - Conversión capacitiva lineal $\text{ADC} \rightarrow \theta\%$ (`adc_a_theta`) y ajuste por regresión gravimétrica (`ajustar_curva_gravimetrica`).
   - Plausibilidad física dura (`es_valida`) y coherencia espacial o temporal (`coherencia_sondas` / `calidad_sonda_unica`).
2. **Física del Sustrato en Contenedor (`F03`–`F09`, `D4`–`D7` — Suelo Franco-Arenoso / Sandy Loam, Saxton & Rawls 2006 / FAO-56)**:
   - **Capacidad de Campo ($\theta_{FC}$)**: $\theta_{FC} = 0.18\ (18.0\%)$ a tensión de estabilización capilar de $-33\text{ kPa}$.
   - **Punto de Marchitamiento Permanente ($\theta_{WP}$)**: $\theta_{WP} = 0.08\ (8.0\%)$ a tensión letal de $-1500\text{ kPa}$ ($-15\text{ bares}$).
   - **Profundidad Radicular ($Z_r$) y Agotamiento ($p$)**: $Z_r = 0.20\text{ m}$ (constante geométrica del contenedor) y $p = 0.30$ para Pimentón (*Capsicum annuum*).
   - **Agua Total Disponible ($\text{TAW}$)**: $\text{TAW} = 1000 \cdot (\theta_{FC} - \theta_{WP}) \cdot Z_r = 20.0\text{ mm}$ (Pimentón).
   - **Agua Fácilmente Aprovechable ($\text{RAW}$)**: $\text{RAW} = p \cdot \text{TAW} = 6.0\text{ mm}$ (Pimentón).
   - **Umbral Volumétrico de Riego ($\theta_{\text{umbral}}$)**: $\theta_{\text{umbral}} = 100 \cdot [\theta_{FC} - p \cdot (\theta_{FC} - \theta_{WP})] = 15.0\%$ (Pimentón).
   - **Velocidad de Infiltración Básica ($I_b$)**: $20\text{–}30\text{ mm/h}$ ($25.0\text{ mm/h}$ nominal en suelo franco-arenoso), dictando pausas de infiltración ($\Delta_{\min} = 20\text{ min}$) para evitar escorrentía superficial.
   - **Agotamiento Hídrico ($D_r$) e Índice de Agotamiento ($I_A$)**: $D_r = 1000 \cdot (\theta_{FC} - \theta_{\text{actual}}/100) \cdot Z_r$, $I_A = D_r / \text{RAW}$.
3. **Termodinámica Psicrométrica y Demanda Evaporativa (`F10`–`F20`, `D12`–`D16`)**:
   - Presión de vapor de saturación de Tetens ($e_s(T)$), presión real ($e_a$) y **Déficit de Presión de Vapor ($\text{VPD} = e_s - e_a\ [\text{kPa}]$)**.
   - Radiación extraterrestre diaria ($R_a$) para Cartagena, evapotranspiración de referencia por **Hargreaves-Samani con factor de cubierta ($ET_0$)** y evapotranspiración del cultivo ($ET_c = K_c \cdot ET_0$).
4. **Cinemática de Secado, Dosificación y Fraccionamiento Hidráulico (`F21`–`F29`, `D17`–`D20`)**:
   - Pendiente empírica de secado ($r\ [\%/\text{h}]$) y tiempo estimado hasta el umbral ($t_{\text{umbral}} = (\theta_{\text{actual}} - \theta_{\text{umbral}}) / r$).
   - Volumen bruto de reposición ($V_{\text{bruto}} = (D_r \cdot A_{\text{maceta}} / \eta) \cdot 1000\ [\text{mL}]$) y fraccionamiento en pulsos acotados a $[t_{\min}, t_{\max}]$ respetando el intervalo de infiltración $\Delta_{\min}$.
5. **Métricas Cuasiexperimentales (`F31`–`F33`)**:
   - Indicador de estabilidad en banda óptima ($I_{\text{estabilidad}}$), horas acumuladas de estrés hídrico ($H_{\text{estres}}$) y porcentaje de ahorro hídrico ($\text{Ahorro}_{\%}$).

---

## Capa de Mitigación de Hardware Real (`core/services/hardware.py`)

El módulo `core/services/hardware.py` aísla y corrige las imperfecciones físicas de los componentes reales de bajo costo antes de que los datos entren a las ecuaciones FAO-56:

| Componente Físico | Problema Físico Real | Mitigación en `core/services/hardware.py` |
| :--- | :--- | :--- |
| **AHT21 + ENS160** (Temp/HR en PCB combinada) | El calefactor interno del sensor de gas ENS160 (~200–300 °C) calienta la placa y eleva artificialmente la temperatura leída por el AHT21 ($\Delta T_{\text{placa}}$), reduciendo la humedad relativa aparente. | `estimar_offset_t()` y `corregir_aht21()` restan el offset térmico y recalculan la humedad relativa real conservando la presión parcial de vapor $e_a$ mediante Tetens (`C01`–`C03`). |
| **VEML7700** (Luxómetro I²C) | Rango dinámico real hasta `120000.0 lx` (no se satura en `65535 lx` como el BH1750) y necesidad de distinguir lecturas nocturnas (`0 lx` reales vs fallo de bus). | `LUX_MAX_VEML = 120000.0`, `es_dia()` y `luz_valida()` validan lecturas diurnas y nocturnas sin falsas alarmas (`C09`–`C12`). |
| **Pimentón (*Capsicum annuum*)** | Sensibilidad térmica diferencial entre el día (óptimo 21–28 °C, caída floral >32 °C) y la noche (óptimo 16–20 °C). | `TEMP_PIMENTON` y `estado_temp_pimenton()` evalúan la temperatura según el régimen solar diurno/nocturno (`C05`–`C08`). |
| **Bomba Mini R385 + Driver L298N** | Caída de voltaje de ~2 V en el puente H bipolar L298N, retardo muerto de cebado de tubería ($t_0 \approx 1.0\text{ s}$) y ruido electromagnético en el ADC del ESP32 al conmutar la bomba. | `ajustar_bomba()`, `pulsos_con_arranque()`, `volumen_pulso_ml()`, `lectura_suelo_permitida()` (guarda de 10 s post-bombeo) y `mediana_muestras_adc()` (`C13`–`C20`). |
| **Sonda Capacitiva Única por Maceta** | Con una sola sonda por maceta no existe par espacial simultáneo ($\theta_A, \theta_B$) para comparar coherencia instantánea. | `calidad_sonda_unica()` evalúa plausibilidad de rango y coherencia temporal contra la lectura previa ($\|\theta_{\text{actual}} - \theta_{\text{previa}}\| \le 8\%$) (`C21`). |

---

## Filtrado Digital Edafológico y MLOps (`signal_filter.py` y `mlops_worker.py`)

- **Pipeline de Filtrado en Cascada (`FiltroEdafolico`)**:
  1. **Detector de Anomalías de Hampel (`DetectorAnomaliasHampel`)**: Filtra picos electromagnéticos transitorios (outliers) usando la desviación absoluta mediana (MAD).
  2. **Filtro de Kalman 1D (`FiltroKalman1D`)**: Suaviza el ruido blanco de cuantización del ADC del ESP32.
  3. **Compensador Térmico (`CompensadorTermico`)**: Corrige la deriva dieléctrica de la sonda capacitiva respecto a la temperatura de referencia (25 °C).
- **Trabajador MLOps en Segundo Plano (`MLOpsWorker`)**:
  - Hilo demonio que recalibra periódicamente el modelo de secado edáfico e indexa resúmenes estadísticos en ChromaDB sin bloquear el lazo de control M2M.

---

## Glosario de Variables y Abreviaturas del Código

| Variable / Propiedad | Unidad | Significado Técnico y Práctico |
| :--- | :---: | :--- |
| `theta_fc` / `theta_fc_pct` | fracción / `%` | **Capacidad de Campo ($\theta_{FC} = 0.18$ / $18.0\%$ en Franco-Arenoso a $-33\text{ kPa}$)**: Humedad volumétrica estabilizada tras el drenaje gravitacional. |
| `theta_wp` / `theta_wp_pct` | fracción / `%` | **Punto de Marchitez Permanente ($\theta_{WP} = 0.08$ / $8.0\%$ en Franco-Arenoso a $-1500\text{ kPa}$)**: Límite inferior inaccesible para la raíz. |
| `ib_mm_h` | $\text{mm/h}$ | **Velocidad de Infiltración Básica ($I_b = 20\text{–}30\text{ mm/h}$)**: Límite físico de absorción del suelo franco-arenoso que regula las pausas entre pulsos. |
| `zr_m` / `profundidad_radicular_zr_m` | $\text{m}$ | **Profundidad Radicular ($Z_r$)**: Profundidad efectiva de las raíces ($0.20\text{ m}$ en Pimentón/Ají, $0.15\text{ m}$ en Albahaca). |
| `p` | adim. ($0$–$1$) | **Fracción de Agotamiento Permisible**: Porcentaje del agua disponible que puede consumirse antes de regar sin causar estrés ($0.30$ en Pimentón, $0.25$ en Albahaca). |
| `taw_mm` | $\text{mm}$ | **Total Available Water ($\text{TAW}$)**: Lámina total de agua útil almacenada entre $\theta_{FC}$ y $\theta_{WP}$. |
| `raw_mm` | $\text{mm}$ | **Readily Available Water ($\text{RAW}$)**: Lámina de agua fácilmente extraíble antes de llegar al umbral de riego ($\text{RAW} = p \cdot \text{TAW}$). |
| `theta_umbral_pct` | `%` | **Umbral Volumétrico de Riego ($\theta_{\text{umbral}}$)**: Porcentaje exacto de humedad donde el Nivel 2 dispara el riego. |
| `dr_mm(theta_pct)` | $\text{mm}$ | **Root Zone Depletion ($D_r$)**: Déficit hídrico acumulado respecto a la capacidad de contenedor. |
| `ia(theta_pct)` | adim. | **Índice de Agotamiento ($I_A = D_r / \text{RAW}$)**: Qué tan cerca está el sustrato del umbral ($I_A \ge 1.0$ exige riego). |
| `vpd_kpa` | $\text{kPa}$ | **Vapor Pressure Deficit ($\text{VPD}$)**: Poder desecante del aire sobre las hojas. |
| `et0_mm_d` / `etc_mm_d` | $\text{mm/día}$ | **Evapotranspiración de Referencia ($ET_0$) y del Cultivo ($ET_c = K_c \cdot ET_0$)**. |
| `r_pct_h` | `%/h` | **Tasa Empírica de Secado ($r$)**: Velocidad real a la que cae la humedad del sustrato por hora. |
| `volumen_ml(dr_mm)` | $\text{mL}$ | **Volumen Bruto de Reposición ($V_{\text{bruto}}$)**: Mililitros totales a bombear considerando el área de la maceta y la eficiencia $\eta$. |
| `pulsos_s(volumen_ml)` | `list[float]` | **Tren de Pulsos Hidráulicos**: Lista de duraciones en segundos ($[t_1, t_2, \dots]$) divididas para evitar escorrentía. |

---

## Instalación y Puesta en Marcha

### 1. Crear entorno virtual e instalar dependencias

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Ejecutar la Suite Completa de Pruebas Automatizadas

El proyecto cuenta con pruebas unitarias y de integración que verifican modelos de dominio, fórmulas FAO-56 (`F01`–`F34`), mitigaciones de hardware (`C01`–`C26`), filtrado digital (Kalman + Hampel), inferencia con Gemini, MLOps, máquina de estados, estrategias, persistencia SQLite y puente M2M:

```powershell
pytest -v
```

### 3. Ejecutar la Simulación Integral por Consola (`main.py`)

```powershell
python main.py
```

### 4. Lanzar la Interfaz Gráfica HMI en PySide6 (`run_hmi.py`)

```powershell
python run_hmi.py
```

---

## Características de la HMI (`presentation/hmi/`)

- **Autenticación de Operador**: Ventana de inicio de sesión con validación de credenciales antes de acceder al panel de control (Credenciales por defecto de demostración: Usuario `admin` / Contraseña `riego2026`).
- **Visualización Multivariable en Tiempo Real**: Gráficas dinámicas con `PyQtGraph` para Humedad del Suelo (cruda vs filtrada por Kalman/Hampel), Temperatura, Humedad Relativa, VPD y Luminosidad.
- **Control Operativo y Seguridad Industrial**:
  - Conmutación en caliente entre estrategias (`EstrategiaPredictiva`, `EstrategiaUmbralFijo`, `EstrategiaManual`).
  - Disparo de **Riego Manual** con selector de duración acotado por hardware.
  - Botón de **Paro de Emergencia (E-Stop)** con corte físico inmediato de actuadores y bloqueo de seguridad.
- **Auditoría Cognitiva (RAG + Gemini)**: Panel dedicado que muestra la justificación agronómica generada por el agente de Nivel 3 y el dictamen del validador determinista de Nivel 2.
