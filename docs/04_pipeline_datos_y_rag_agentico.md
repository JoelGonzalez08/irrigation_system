# 04. Pipeline Determinista de Datos (`E1`–`E14`) y Arquitectura RAG Agéntica

## 1. Pipeline Determinista de 14 Etapas (`E1` a `E14`)

El procesamiento desde que una lectura sale del nodo de campo hasta la trazabilidad post-riego sigue **14 etapas deterministas secuenciales**:

| Etapa | Nombre | Módulo Responsable | Descripción Técnica |
| :---: | :--- | :--- | :--- |
| **E1** | Adquisición M2M | `mqtt_client.py` / `serial_client.py` | Suscripción a `sensores/#` y `v1/irrigation/+/telemetry` con QoS 1 y sellado temporal UTC en servidor (`fecha_hora`). |
| **E2** | Validación Determinista | `lectura.py` / `monitoreo.py` | Verificación de esquema Pydantic, rangos físicos, saltos abruptos ($\Delta\theta_{\max}=8\text{ pp}$), congelamiento ($N=12$ lecturas iguales) y etiquetado `calidad`. |
| **E3** | Persistencia Dual + Outbox | `repository.py` / `local_buffer.py` | Escritura en `operativa.db` (SQLite `WAL`) con índices compuestos; en caso de bloqueo de disco, encolado en `LocalBuffer` y transición a `FALLO_PERSISTENCIA`. |
| **E4** | Agregación Robusta | `analysis_service.py` | Remuestreo temporal en ventanas de $10\text{ min}$ usando **mediana** (`.median()`, robusta frente a picos transitorios) y exclusión de intervalos con bomba activa. |
| **E5** | Registro de Eventos | `evento_riego.py` / `repository.py` | Trazabilidad de inicio, fin, duración, volumen ($\text{mL}$), origen (`UMBRAL_FIJO`, `PROGRAMADA`, `PREDICTIVA_RAG`, `MANUAL`, `HITL_APROBADO`) y estado de confirmación. |
| **E6** | Cálculo de Tendencias OLS | `agro_formulas.py` / `analysis_service.py` | Regresión lineal por mínimos cuadrados ordinarios (OLS) en ventanas de **1 h, 3 h y 24 h**, obteniendo pendiente de secado ($\text{pp/h}$) y coeficiente $R^2$. |
| **E7** | Instantánea `estado_zona` | `etapas.py:diagnosticar` | Ensamblaje de un único contrato JSON determinista con las **20 variables derivadas (`D1`–`D20`)**, banderas de calidad y edad del dato (`edad_dato_min`). |
| **E8** | Predicción Numérica | `drying_rate_model.py` | Inferencia con `GradientBoostingRegressor` (o heurística termodinámica en *Cold Start*) para proyectar $\hat{r}$ ($\text{\%/h}$) y $t_{\text{umbral}}$ ($\text{min}$). |
| **E9** | Pronóstico Meteorológico | `weather_client.py` | Consulta a **Open-Meteo** (`et0_fao_evapotranspiration`, probabilidad y lámina de lluvia a 6 h) con caché TTL en memoria y perfil tropical de contingencia. |
| **E10** | Compuerta Previa Nivel 2/3 | `etapas.py` / `predictiva.py` | Si $\theta \le H_c \implies$ regar por Nivel 2; si $\theta \ge H_{\max} \implies$ bloquear; si está en zona preventiva (`BUENO`) con estrés ($VPD$/$T$/tendencia) $\implies$ `invoca_nivel3 = True`. |
| **E11** | Ciclo ReAct del Agente | `gemini_agent.py` / `predictive_agent.py` | Bucle acotado (máx. 6 pasos) con Function Calling sobre las **9 herramientas** hasta emitir `proponer_riego` o `declarar_sin_evidencia`. |
| **E12** | Guardrail Determinista | `monitoreo.py` / `predictive_agent.py` | Validación de 5 reglas: (1) Citas reales de la sesión, (2) $t \in [t_{\min}, t_{\max}]$, (3) $\Delta t \ge \Delta_{\min}$, (4) $\theta < \theta_{\text{sat}}$, (5) Volumen diario acumulado $\le V_{\max,\text{diario}}$. |
| **E13** | Ejecución y Post-verificación | `controller.py` / `monitoreo.py` | Acciona el actuador y, tras la ventana de infiltración post-riego, comprueba mediante `F30` que $\Delta\theta \ge +1.0\text{ pp}$; si no subió, emite alerta de fallo hidráulico/sonda. |
| **E14** | Auditoría y Trazabilidad | `repository.py` / `report_formatter.py` | Persiste la decisión, justificación, citas y confianza en `decisiones_auditoria` y renderiza el dictamen de 4 etapas en la HMI. |

---

## 2. Pipeline de Filtrado Digital Edafológico (`FiltroEdafolico`)

Implementado en [`core/services/signal_filter.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/services/signal_filter.py#L1-L265), limpia la señal cruda de la sonda capacitiva antes de persistirla y evaluarla:

```mermaid
flowchart LR
    RAW["Humedad Cruda<br/>H_raw (%)"] --> STAGE1["1. CompensadorTermicoLineal<br/>H_comp = H_raw - α_T · (T - 25°C)<br/>(α_T = 0.08 %/°C)"]
    STAGE1 --> STAGE2["2. DetectorOutliersHampel<br/>Mediana + MAD (k=1.4826, n_σ=3.0)<br/> y Salto Físico Máx (12%/muestra)"]
    STAGE2 --> STAGE3["3. FiltroKalman1D<br/>R=1.5, Q_reposo=0.02, Q_riego=2.5<br/>Estimación Óptima H_hat (%)"]
    STAGE3 --> OUT["Lectura Filtrada + Bandera fue_outlier"]
```

---

## 3. Arquitectura RAG de 3 Capas y Arnés de 9 Herramientas

### 3.1. Las 3 Capas de Conocimiento (`intelligence/rag_engine.py`)
1. **Capa 1 — Agronomía Estática (`ESTATICA_AGRONOMIA`):** Manuales FAO-56 (Allen et al., 2006), tablas hidráulicas USDA de Saxton & Rawls (2006) para Suelo Franco-Arenoso y fichas fenológicas de *Capsicum annuum* y *Ocimum basilicum* (archivos `.md` en `intelligence/knowledge_base/` y `.pdf` en `data/manuales_pdf/`).
2. **Capa 2 — Reglas del Sistema y Hardware (`SISTEMA_REGLAS`):** Catálogo de ecuaciones `F01`–`F34`, mitigaciones físicas de sensores `C01`–`C26` y reglas de bloqueo del motor determinista.
3. **Capa 3 — Contexto Operativo Dinámico (En Vivo):** Balance hídrico instantáneo calculado por `consultar_balance_fao56` y el Contrato Diagnóstico JSON de `diagnosticar()`.

### 3.2. Arnés Cerrado de 9 Herramientas (`intelligence/agent_tools.py`)

| # | Herramienta | Tipo | Propósito |
| :---: | :--- | :---: | :--- |
| **1** | `buscar_conocimiento` | Consulta Vectorial | Recupera los `top_k=4` fragmentos con similitud coseno $\ge 0.35$ (o $\ge 0.20$ en consulta dirigida) y registra sus UUIDs en la sesión activa. |
| **2** | `consultar_tendencia` | Serie Temporal | Obtiene la pendiente empírica de desecación $d\theta/dt$ ($\text{\%/h}$) en la base operativa. |
| **3** | `predecir_tiempo_a_umbral` | Modelo ML | Invoca `ModeloTasaSecado` (Gradient Boosting) para proyectar $\hat{r}$ y los minutos restantes hasta $H_c$. |
| **4** | `consultar_pronostico` | API Externa | Consulta Open-Meteo en vivo ($ET_0$ FAO de referencia y probabilidad de precipitación). |
| **5** | `proponer_riego` | **Salida Terminal 1** | Emite `ResultadoTerminalPropuesta` con dosis volumétrica, tren de pulsos fraccionados (`F32`), citas y clasificación `AUTONOMO` vs. `REQUIERE_APROBACION_HUMANA`. |
| **6** | `declarar_sin_evidencia` | **Salida Terminal 2** | Emite `ResultadoTerminalSinEvidencia` cuando el suelo está en confort o no existe respaldo documental, cediendo el control al respaldo determinista. |
| **7** | `consultar_balance_fao56` | Física en Vivo | Calcula en tiempo real $TAW, RAW, D_r, IA, VPD, ET_0, ET_c$ y el contrato `diagnosticar()`. |
| **8** | `diagnosticar_operacion` | Explicabilidad (XAI) | Responde en lenguaje natural preguntas del agricultor cruzando telemetría en vivo con las Capas 1 y 2 del RAG. |
| **9** | `auditar_calculo_riego` | Auditoría Matemática | Desglosa paso a paso la sustitución numérica de las ecuaciones `F03`, `F04`, `F05`, `F07`, `F28` y `F29` con citas verificables. |
