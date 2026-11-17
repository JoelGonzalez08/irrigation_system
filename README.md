# Sistema Ciberfísico de Riego Inteligente y Predictivo en Agricultura Bajo Cubierta

> **Universidad Tecnológica de Bolívar (UTB) — Cartagena de Indias, Colombia**  
> Implementación integral en **Python 3.10+ / 3.12+** basada en **Arquitectura Limpia y Modular (POO)**, **Patrones GoF** (`Strategy`, `State`, `Repository`, `Adapter`, `Observer`), **Modelo Agrometeorológico FAO-56 / Tetens / Hargreaves-Samani / Saxton & Rawls (2006)**, **Capa de Mitigación de Hardware Físico (`hardware.py`)**, **Gobernanza Human-In-The-Loop (HITL)** y **RAG Agéntico de Nivel 3 (Google Gemini 2.0 Flash + Fallback Local Determinista)**.

---

## 1. ¿Qué es este sistema y cuál es su propósito? (Explicación Sencilla)

El objetivo fundamental de este sistema es responder con precisión científica a dos preguntas críticas para el agricultor: **¿CUÁNDO regar?** y **¿CUÁNTO regar?**, resolviendo dos grandes desafíos de la agricultura protegida en climas cálidos (como el de Cartagena de Indias):

1. **Ahorro Inteligente de Agua:** No regar "a ojo" ni por temporizadores ciegos. Si a una planta le faltan 180 mL de agua, el sistema calcula y bombea exactamente esos 180 mL. Si se avecina lluvia o el suelo ya está húmedo, el sistema bloquea el riego para evitar el desperdicio del recurso hídrico y el lavado de nutrientes.
2. **Cuidado y Salud del Cultivo (*Capsicum annuum* - Pimentón/Ají):** El exceso de agua asfixia la raíz en maceta y genera hongos mortales (*Phytophthora*); la falta de agua en horas de calor extremo (>32 °C) provoca que la planta aborte sus flores y marchite sus hojas. El sistema monitorea el microclima continuamente, filtra las imperfecciones de los sensores de bajo costo y anticipa preventivamente el estrés de la planta antes de que sufra daño.

> **Principio Supremo del Sistema:**  
> *"El LLM propone, pero el código dispone"*.  
> La Inteligencia Artificial razona, diagnostica y propone anticipaciones hídricas, pero la seguridad física de la bomba y la integridad del cultivo están gobernadas por **guardrails deterministas en código** que nadie puede violar.

---

## 2. Arquitectura del Sistema en 3 Niveles Operativos

El sistema opera bajo una jerarquía estricta de 3 niveles desacoplados:

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        ARQUITECTURA CIBERFÍSICA DE 3 NIVELES                           │
├────────────────────────────────────────────────────────────────────────────────────────┤
│ NIVEL 1: NODO FÍSICO (ESP32 + SENSORES + BOMBA)                                        │
│ • Sonda de suelo capacitiva v1.2 (ADC)                                                 │
│ • Sensor I²C AHT21 (Temperatura y Humedad Ambiental) + ENS160 (Gases/CO2/TVOC)         │
│ • Sensor I²C VEML7700 (Luminosidad solar hasta 120,000 lux)                            │
│ • Mini-Bomba R385 (12V) con módulo driver L298N                                        │
│ • Enlace M2M bidireccional por USB/Serial (115200 baudios) o Wi-Fi/MQTT                │
├────────────────────────────────────────────────────────────────────────────────────────┤
│ NIVEL 2: MOTOR DETERMINISTA FAO-56 + HARDWARE MITIGATIONS                              │
│ • Filtrado Digital Edafológico (Hampel contra outliers + Kalman 1D contra ruido ADC)   │
│ • Mitigaciones físicas de hardware (C01..C26 en core/services/hardware.py)             │
│ • Suelo Franco-Arenoso (Sandy Loam Saxton & Rawls 2006: θ_FC=0.18, θ_WP=0.08, RAW=6mm)│
│ • Catálogo de 34 Fórmulas F01..F34 y 20 Variables Derivadas D1..D20                   │
│ • Contrato Diagnóstico Determinista (diagnosticar()) con compuerta invoca_nivel3       │
│ • Máquina de Estados Finita (ControladorRiego con 8 estados/subestados UML)            │
├────────────────────────────────────────────────────────────────────────────────────────┤
│ NIVEL 3: RAG AGÉNTICO COGNITIVO & GOBERNANZA HITL                                      │
│ • Cerebro: Google Gemini 2.0 Flash (REST v1beta / SDK google-genai) Function Calling   │
│ • Fallback de contingencia: AgentePredictivoRAG 100% local y determinista (offline)   │
│ • Base de Conocimiento de 3 Capas (Agronomía, Reglas del Sistema, Telemetría Dinámica)│
│ • Arnés cerrado de 9 herramientas tipadas (agent_tools.py)                             │
│ • Guardrail Cuádruple en código (validar_propuesta_agente)                             │
│ • Gobernanza Human-In-The-Loop (TicketHITL ante anomalías de sensor o calor crítico)   │
│ • Control de Costos FinOps (Cooldown Lock de 30 min y consumo < 10 llamadas/día)       │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. ¿Cómo Funciona el RAG Agéntico de Nivel 3?

El sistema cuenta con un Agente Agronómico Autónomo estructurado en **4 piezas clave** y gobernado por principios no funcionales estrictos:

### 3.1. Las 3 Capas de Conocimiento del RAG
1. **Capa 1 — Estática (Agronomía y Suelos):**  
   Tablas certificadas del USDA / Saxton & Rawls (2006) para **Suelo Franco-Arenoso** ($\theta_{FC}=18\%$, $\theta_{WP}=8\%$, $\text{TAW}=20\text{ mm}$, $\text{RAW}=6\text{ mm}$, $\theta_{\text{umbral}}=15.0\%$, $I_b=25\text{ mm/h}$) y fisiología térmica del *Capsicum annuum* (18–27 °C diurno, 15–18 °C nocturno).
2. **Capa 2 — Sistema (Código y Reglas de Negocio):**  
   Documento [`intelligence/knowledge_base/reglas_motor_determinista_y_hardware.md`](./intelligence/knowledge_base/reglas_motor_determinista_y_hardware.md) con las ecuaciones `F01` a `F34`, reglas de bloqueo de relés (`BLOQUEO_SATURACION`, `ESPERAR_INFILTRACION`) y mitigaciones de hardware.
3. **Capa 3 — Dinámica (Telemetría en Vivo y Balance FAO-56):**  
   Inyección directa del Contrato Diagnóstico JSON (`diagnosticar()`), déficit radicular actual $D_r$, índice de estrés $I_A$, $\text{VPD}$, $ET_c$ y pronóstico horario en vivo de Open-Meteo para Cartagena.

### 3.2. ¿Dónde se guardan y cómo se agregan nuevos documentos?
El sistema incluye adaptadores desacoplados (`IVectorStore` e `IObjectStore`) que permiten operar localmente con **SQLite (`conocimiento.db`)** y conmutar a la nube con **Supabase (`pgvector`)** y **MinIO** mediante variables de entorno en `.env`.

* **Para agregar Manuales en PDF (`.pdf`):**  
  Deposita los archivos en la carpeta:
  ```text
  data/manuales_pdf/
  ```
  El pipeline [`intelligence/ingestion/pdf_loader.py`](./intelligence/ingestion/pdf_loader.py) escanea los PDFs, **convierte automáticamente las tablas numéricas a Markdown tabular** (| Col1 | Col2 |), divide en bloques de 1200 caracteres con solape de 150 y genera embeddings vectoriales BGE-M3 (384 dimensiones) de forma idempotente.
* **Para agregar Documentos en Markdown (`.md`):**  
  Colócalos directamente en:
  ```text
  intelligence/knowledge_base/
  ```

### 3.3. Arnés de 9 Herramientas Cerradas (`intelligence/agent_tools.py`)
El modelo no escribe código libre ni inventa acciones; razona en un bucle ReAct (máximo 6 pasos) utilizando exclusivamente 9 herramientas fuertemente tipadas:
1. `buscar_conocimiento`: Recupera fragmentos de Saxton & Rawls, FAO-56 y reglas del sistema.
2. `consultar_tendencia`: Obtiene la tasa empírica de desecación $dH/dt$ (%/h) de la maceta.
3. `predecir_tiempo_a_umbral`: Modelo Gradient Boosting que proyecta en cuántos minutos se alcanzará el umbral crítico $\theta_{\text{umbral}}$.
4. `consultar_pronostico`: Consulta en vivo lluvia y $ET_0$ externa en Open-Meteo.
5. `proponer_riego`: Salida terminal formal con dosificación y tren de pulsos fraccionados.
6. `declarar_sin_evidencia`: Salida terminal de contención cuando la humedad es adecuada.
7. `consultar_balance_fao56`: Retorna el contrato diagnóstico determinista completo.
8. `diagnosticar_operacion`: Explica en lenguaje natural y con citas por qué la bomba regó, se bloqueó o está en espera.
9. `auditar_calculo_riego`: Realiza la auditoría matemática paso a paso de las ecuaciones `F03`, `F04`, `F05`, `F07`, `F28` y `F29`.

### 3.4. Guardrail Determinista Cuádruple (Ecuación F31 / `validar_propuesta_agente`)
Antes de que una propuesta de riego sea aceptada, pasa por una función de validación en Python que impone 4 barreras infranqueables:
1. **Anti-Alucinación Estricta:** La propuesta solo puede citar fragmentos agronómicos realmente devueltos en la búsqueda de esa misma sesión (`ids_citados ⊆ ids_recuperados`). Citas inventadas son rechazadas inmediatamente.
2. **Acotamiento Físico de Pulso:** La duración debe estar dentro de $[t_{\min}, t_{\max}]$ (ej. entre 5 y 15 segundos).
3. **Descanso de Infiltración Básica ($\Delta_{\min} \ge 20\text{ min}$):** Respeta la velocidad $I_b = 25\text{ mm/h}$ del suelo franco-arenoso para evitar escorrentía superficial.
4. **Bloqueo por Confort / Saturación:** Queda terminantemente prohibido regar si la humedad es superior al límite óptimo ($\theta \ge 16.0\%$) o si hay saturación ($\theta \ge 40.0\%$).

### 3.5. Gobernanza Human-In-The-Loop (HITL)
* **Operación Autónoma:** Si el suelo se aproxima al umbral crítico y los sensores operan normalmente (`calidad == "OK"`), el sistema ejecuta el riego preventivo sin intervención humana.
* **Operación HITL (Supervisión Humana):** Si se detecta un comportamiento anómalo en el sensor (`SONDA_SOSPECHOSA`) o una alerta térmica extrema (>35 °C), el sistema **retiene la bomba apagada**, genera un `TicketHITL` con la justificación explicada y lo presenta en la interfaz gráfica con botones interactivos `[Aprobar Riego Preventivo]` y `[Rechazar Propuesta]`.

---

## 4. Capa de Mitigación de Hardware Físico (`core/services/hardware.py`)

Aísla y corrige por software las imperfecciones del hardware real de bajo costo:

| Componente Físico | Fenómeno Físico Real | Mitigación Aplicada en Código |
| :--- | :--- | :--- |
| **AHT21 + ENS160** (Placa combo I²C) | El calefactor interno del ENS160 (~250 °C) calienta la placa y altera la lectura de temperatura/humedad del AHT21. | `corregir_aht21()` descuenta el offset térmico y recalcula la humedad relativa y el VPD conservando la presión de vapor real $e_a$. |
| **VEML7700** (Sensor de Luz I²C) | Rango dinámico hasta 120,000 lx. Necesidad de separar día de noche para aplicar bandas térmicas. | `es_dia()` y `estado_temp_pimenton()` conmutan las bandas térmicas entre diurna (18–27 °C) y nocturna (15–18 °C). |
| **Bomba Mini R385 + Driver L298N** | Retardo mecánico de cebado de tubería ($t_0 \approx 1.5\text{ s}$) y ruido eléctrico en el ADC al conmutar el motor. | `pulsos_con_arranque()` compensa $t_0$ en cada pulso; `lectura_suelo_permitida()` impone una guarda de 10 s sin leer el ADC post-bombeo. |
| **Sonda Capacitiva Única v1.2** | Imposibilidad de comparar pares espaciales al tener una sola sonda por maceta. | `calidad_sonda_unica()` detecta saltos anómalos (>5% sin riego), lecturas congeladas o divergencias frente al balance teórico FAO-56. |

---

## 5. Estructura del Código Fuente

```text
irrigation_system/
├── config/                         # Configuración centralizada, pines, coordenadas y settings
├── core/                           # CAPA DE DOMINIO Y CONTROL DETERMINISTA
│   ├── models/                     # Entidades (ZonaCultivo, Actuador, Sensor, LecturaSensor)
│   ├── services/                   # Fórmulas FAO-56, hardware.py, signal_filter.py, etapas.py, monitoreo.py
│   ├── state_machine/              # Máquina de Estados Finita UML (ControladorRiego)
│   └── strategies/                 # Patrón Strategy (EstrategiaPredictiva, EstrategiaUmbralFija, etc.)
├── data/
│   └── manuales_pdf/               # Carpeta para colocar PDFs técnicos y manuales a indexar
├── docs/                           # DOCUMENTACIÓN TÉCNICA INTEGRAL Y DIAGRAMAS UML/PROCESOS
│   ├── README.md                   # Índice maestro, glosario técnico y guía rápida
│   ├── 01_arquitectura_y_capas.md  # Arquitectura Limpia de 4 capas, patrones GoF e invariantes
│   ├── 02_diagramas_uml_y_procesos.md # Casos de Uso, Clases, FSM (F1-F4), Secuencia y Procesos ST1-ST3
│   ├── 03_modelo_agrometeorologico_y_hardware.md # Catálogo F01-F34, variables D1-D20 y hardware C01-C26
│   ├── 04_pipeline_datos_y_rag_agentico.md # Pipeline determinista E1-E14, filtro Kalman y RAG 3 capas
│   ├── 05_protocolo_experimental_y_validacion.md # Diseño cuasiexperimental C1, C2, C3 y métricas ML
│   └── 06_manual_operacion_hmi_api_firmware.md # Operación HMI SCADA, calibración, API REST y ESP32
├── infrastructure/                 # CAPA DE PERSISTENCIA Y COMUNICACIÓN
│   ├── persistence/                # RepositorioOperativo (SQLite WAL) y RepositorioConocimiento
│   └── communication/              # SerialCommunicationManager (USB/COMx) y M2MBridge
├── intelligence/                   # CAPA COGNITIVA (RAG AGÉNTICO NIVEL 3)
│   ├── agent_tools.py              # Arnés de 9 herramientas cerradas para Gemini y el Agente Local
│   ├── gemini_agent.py             # Agente Google Gemini 2.0 Flash con Function Calling y Guardrails
│   ├── predictive_agent.py         # Agente Predictivo Local Determinista y Gestor de Tickets HITL
│   ├── rag_engine.py               # Motor de indexación vectorial (Markdown + PDFs)
│   ├── storage_adapters.py         # Interfaces desacopladas IVectorStore e IObjectStore (SQLite/Supabase/MinIO)
│   ├── ingestion/pdf_loader.py     # Pipeline de extracción de PDFs con detección de tablas
│   └── knowledge_base/             # 8 Documentos Markdown curados (Agronomía, Fórmulas F01-F34, Sensores)
├── presentation/                   # CAPA DE PRESENTACIÓN (HMI PYSIDE6 + API REST FASTAPI)
│   ├── api/
│   │   └── server.py               # API REST de solo lectura (/health, /api/v1/zonas, auditoría, reportes)
│   └── hmi/
│       ├── app.py                  # Ventana SCADA coordinadora (menús, timers, sincronización y lanzador)
│       ├── components/             # Componentes UI reutilizables (login.py, panels.py, widgets.py)
│       ├── tabs/                   # Pestañas centrales (telemetry_tab.py, cognitive_tab.py, strategies_tab.py)
│       ├── report_formatter.py     # Generador desacoplado de reportes de 4 etapas y resolución de citas RAG
│       ├── workers.py              # Workers asíncronos QRunnable en QThreadPool y TelemetriaSignalBridge
│       └── theme.py                # Paleta industrial minimalista Obsidian Slate (SCADA)
├── scripts/                        # Utilitarios (calibracion_campo.py, entrenar_modelo.py, exportar_csv.py, probar_sistema_sin_hardware.py)
├── tests/                          # Suite de pruebas automatizadas (unitarias, integración, RAG, API, HMI y FSM)
├── run_hmi.bat                     # Acceso directo Windows para lanzar la HMI con el entorno virtual
└── run_hmi.py                      # Lanzador directo de la interfaz gráfica (Modo Simulado o ESP32 real)
```

---

## 6. Interfaz Gráfica HMI (PySide6 + PyQtGraph)

La HMI sigue una arquitectura SCADA minimalista con **Pestañas Centrales** para garantizar legibilidad operativa y ejecución asíncrona sin bloquear el hilo principal:

* **Pestaña 1 (`1. Telemetría en Vivo`):**  
  Curvas dinámicas en tiempo real con `PyQtGraph` (autoajuste por serie y selector de ventana temporal) para Humedad del Suelo (cruda vs filtrada), Temperatura, Humedad Relativa, VPD y Luminosidad incidente, sincronizadas con las tarjetas KPI de estado.
* **Pestaña 2 (`2. Auditoría Cognitiva RAG`):**  
  - **Tarjeta Interactiva HITL:** Se muestra cuando una anomalía o riesgo crítico requiere confirmación humana, con botones `Aprobar Orden de Riego` y `Rechazar Propuesta`.
  - **Consulta Libre y Citas Trazables:** Permite escribir preguntas operativas o agronómicas al asistente y consultar evidencia verificable con fuentes reales de la base de conocimiento (`fragmentos_detalle`).
  - **Prescripción y Auditoría Matemática:** Acciones dedicadas para responder *"¿Cuándo y cuánto regar?"* y desglosar en texto legible las ecuaciones FAO-56 (`F03`, `F04`, `F05`, `F07`, `F28`, `F29`) y Saxton & Rawls (2006).
* **Pestaña 3 (`3. Estrategias y Fórmulas`):**  
  Explica el flujo operativo de los 3 niveles, las reglas de decisión de cada estrategia y las ecuaciones físicas aplicadas en tiempo real.

---

## 7. Instalación y Puesta en Marcha

### 7.1. Requisitos Previos y Entorno Virtual
Se recomienda Python 3.10 o superior (verificado con Python 3.12 en Windows/Linux):

```powershell
# 1. Crear y activar el entorno virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instalar dependencias
pip install -r requirements.txt
```

### 7.2. Ejecutar la Suite de Pruebas Automatizadas (87 Tests)
Verifica que todos los modelos de dominio, fórmulas agrometeorológicas, mitigaciones de hardware, agentes RAG, guardrails, API REST y la interfaz gráfica pasen al 100%:

```powershell
# En entornos headless/CI usar $env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\pytest.exe -q
# Resultado esperado: 87 passed
```

Para validar rápidamente el ciclo completo sin interfaz gráfica ni hardware físico:

```powershell
.\.venv\Scripts\python.exe scripts/probar_sistema_sin_hardware.py
```

### 7.3. Modo 1: Lanzar con Simulador de Campo Virtual (Sin Hardware Físico)
Inicia la interfaz gráfica simulando dinámicamente el secado del suelo franco-arenoso, fluctuación solar y respuesta de la bomba:

```powershell
python run_hmi.py
```
*(Credenciales de demostración: Usuario: `admin` | Contraseña: `riego2026`)*

### 7.4. Modo 2: Lanzar con Hardware Real (ESP32 Físico Conectado por USB)
Cuando el ESP32 esté conectado a la computadora mediante cable USB:

```powershell
# Especifica el puerto COM asignado en Windows (ej. COM3, COM4)
python run_hmi.py --port COM3
```
El sistema abrirá el puerto a 115,200 baudios, comenzará a recibir las lecturas de los sensores físicos, ejecutará las correcciones de `hardware.py`, evaluará el ciclo agrometeorológico y enviará las órdenes de activación de riego a la bomba a través del driver L298N.
