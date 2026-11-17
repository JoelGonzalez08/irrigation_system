# Documentación Técnica Integral — Sistema IoT de Riego Predictivo

**Universidad Tecnológica de Bolívar (UTB) · Facultad de Ingeniería · Computación e Interfaces (2026)**

Bienvenido al repositorio documental oficial del **Sistema Ciberfísico e IoT de Riego Predictivo para Cultivos Bajo Cubierta**. Esta carpeta centraliza la especificación arquitectónica, los diagramas UML y de procesos de negocio, el catálogo matemático certificado (FAO-56 y Saxton & Rawls, 2006), el pipeline de datos M2M, la arquitectura del Agente Predictivo RAG de Nivel 3 con Gobernanza Human-In-The-Loop (HITL) y los protocolos de validación experimental y operación en campo.

---

## Mapa de Navegación Documental

| Documento | Descripción y Alcance Técnico |
| :--- | :--- |
| **[01. Arquitectura y Capas](./01_arquitectura_y_capas.md)** | Arquitectura Limpia / Hexagonal de 4 capas (`core`, `infrastructure`, `intelligence`, `presentation`), patrones de diseño GoF (*Strategy*, *State/FSM*, *Repository*, *Adapter*, *Observer*), estructura de directorios e invariantes de seguridad ciberfísica. |
| **[02. Diagramas UML y Procesos](./02_diagramas_uml_y_procesos.md)** | Especificación completa con diagramas Mermaid renderizables y tablas de trazabilidad: Arquitectura de 5 Fases, Casos de Uso (4 actores, 16 CU), Diagrama de Clases con estereotipos, Máquina de Estados Jerárquica (11 estados, guardas `G1–G2` y `F1–F4`), Secuencia M2M y Diagramas de Proceso (`ST1`, `ST2`, `ST3`). |
| **[03. Modelo Agrometeorológico y Hardware](./03_modelo_agrometeorologico_y_hardware.md)** | Evolución y especificación del hardware real (ESP32, Sonda Capacitiva v1.2, AHT21+ENS160, VEML7700, Bomba R385 + Driver L298N), reconciliación de perfiles edafológicos (`FRANCO_ARENOSO` y `SUSTRATO_TURBA_CASCARILLA`), catálogo de las **34 ecuaciones (`F01`–`F34`)**, **20 variables derivadas (`D1`–`D20`)** y **26 mitigaciones físicas (`C01`–`C26`)**. |
| **[04. Pipeline de Datos y RAG Agéntico](./04_pipeline_datos_y_rag_agentico.md)** | Pipeline determinista de 14 etapas (`E1`–`E14`), filtrado digital de 3 etapas (Térmico + Hampel + Kalman 1D), esquema relacional dual en SQLite WAL (`operativa.db` y `conocimiento.db`), RAG de 3 capas con embeddings BGE-M3, las 9 herramientas del agente, contrato diagnóstico JSON, Guardrail Determinista Quíntuple y Gobernanza HITL/FinOps. |
| **[05. Protocolo Experimental y Validación](./05_protocolo_experimental_y_validacion.md)** | Diseño cuasiexperimental comparativo (`C1` Horario Fijo, `C2` Umbral Fijo, `C3` Predictivo RAG), métricas e indicadores clave de desempeño (KPIs), formulación de la hipótesis formal y resultados del regresor numérico Gradient Boosting. |
| **[06. Manual de Operación, HMI, API y Firmware](./06_manual_operacion_hmi_api_firmware.md)** | Guía paso a paso de puesta en marcha, asistente de calibración de campo en 5 minutos (`scripts/calibracion_campo.py`), manual de la estación SCADA en PySide6 + PyQtGraph, referencia de endpoints de la API REST en FastAPI y despliegue del firmware ESP32. |

---

## Glosario de Términos y Siglas Técnicas

| Sigla / Símbolo | Significado Técnico | Unidad / Referencia |
| :--- | :--- | :--- |
| **$\theta$ (`humedad_suelo`)** | Contenido volumétrico de agua en el suelo. | $\% \text{ vol.}$ ($\text{m}^3/\text{m}^3 \times 100$) |
| **$\theta_{FC}$ (`theta_fc`)** | Capacidad de Campo (*Field Capacity*, tensión matricial $-33\text{ kPa}$). | $0.18\text{ m}^3/\text{m}^3$ ($18.0\%$) en Franco-Arenoso |
| **$\theta_{WP}$ (`theta_wp`)** | Punto de Marchitez Permanente (*Wilting Point*, $-1500\text{ kPa}$). | $0.08\text{ m}^3/\text{m}^3$ ($8.0\%$) en Franco-Arenoso |
| **$\theta_{\text{sat}}$ (`theta_sat`)** | Porosidad efectiva / Saturación edáfica. | $0.43\text{ m}^3/\text{m}^3$ ($43.0\%$) en Franco-Arenoso |
| **$H_c$ / $\theta_{\text{umbral}}$** | Umbral crítico volumétrico que dispara el riego por agotamiento. | $15.0\%$ en Franco-Arenoso ($p=0.30$) |
| **$TAW$** | Agua Total Disponible en la zona radicular ($1000(\theta_{FC}-\theta_{WP})Z_r$). | $\text{mm}$ (FAO-56 Ec. 82) |
| **$RAW$** | Agua Fácilmente Aprovechable ($p \cdot TAW$). | $\text{mm}$ (FAO-56 Ec. 83) |
| **$D_{r,i}$ (`dr_mm`)** | Agotamiento hídrico actual en la zona radicular respecto a $\theta_{FC}$. | $\text{mm}$ |
| **$I_b$ (`ib_mm_h`)** | Velocidad de infiltración básica del suelo. | $25.0\text{ mm/h}$ (Saxton & Rawls, 2006) |
| **$\Delta_{\min}$ (`delta_min_min`)** | Intervalo mínimo obligatorio de descanso e infiltración entre riegos. | $\text{min}$ ($\ge 20\text{ min}$ en Franco-Arenoso) |
| **$VPD$** | Déficit de Presión de Vapor atmosférico ($e_s(T) - e_a(T, HR)$). | $\text{kPa}$ (Ecuación de Tetens, FAO-56) |
| **$ET_0$ / $ET_c$** | Evapotranspiración de referencia / Evapotranspiración del cultivo ($K_c \cdot ET_0$). | $\text{mm/día}$ (Hargreaves-Samani / FAO-56) |
| **FSM** | Máquina de Estados Finitos (*Finite State Machine*) del `ControladorRiego`. | 11 estados operativos y de fallo |
| **M2M** | Comunicación Máquina a Máquina (*Machine-to-Machine*, MQTT + PySerial). | Tópicos `sensores/#` y `v1/irrigation/#` |
| **RAG** | Generación Aumentada por Recuperación (*Retrieval-Augmented Generation*). | 3 capas vectoriales en `conocimiento.db` |
| **HITL** | Gobernanza *Human-In-The-Loop* (confirmación humana ante anomalías). | Tickets `HITL-XXXXXXXX` en HMI |

---

## Comandos Rápidos de Verificación y Ejecución

```powershell
# 1. Ejecutar prueba integral pre-vuelo sin hardware físico (Motor Determinista + Gemini RAG + HITL)
.\.venv\Scripts\python.exe scripts/probar_sistema_sin_hardware.py

# 2. Iniciar estación SCADA HMI en modo Simulador Virtual (Credenciales: admin / riego2026)
.\.venv\Scripts\python.exe run_hmi.py

# 3. Iniciar estación SCADA HMI conectada al ESP32 físico por USB Serial
.\.venv\Scripts\python.exe run_hmi.py --port COM3

# 4. Ejecutar suite completa de pruebas automatizadas (Unitarias + Integración)
.\.venv\Scripts\pytest.exe -v
```
