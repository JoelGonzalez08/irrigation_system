# 06. Manual de Operación: Estación HMI SCADA, Calibración, API REST y Firmware ESP32

## 1. Requisitos e Instalación del Entorno

```powershell
# 1. Crear y activar entorno virtual en Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instalar dependencias del proyecto
pip install -r requirements.txt
```

Variables opcionales en el archivo `.env` en la raíz del proyecto:

```ini
# Modo de almacenamiento vectorial: local (SQLite + FS) o cloud (Supabase pgvector + MinIO)
STORAGE_MODE=local

# Credenciales opcionales para inferencia con Google Gemini 2.0 Flash (si se omite, opera 100% local con AgentePredictivoRAG)
GEMINI_API_KEY=tu_api_key_opcional
LLM_MODEL=gemini-2.0-flash

# Parámetros físicos calibrados en campo
CALIB_R_SECO_RS=3200.0
CALIB_R_AGUA_RH=1350.0
DEFAULT_CAUDAL_Q=20.0
HARDWARE_T0_CEBADO_S=1.0
HARDWARE_OFFSET_T=2.0

# Credenciales de operador de la estación HMI SCADA
HMI_OPERATOR_USER=admin
HMI_OPERATOR_PASS=riego2026
```

---

## 2. Protocolo de Calibración de Campo en 5 Minutos (`scripts/calibracion_campo.py`)

Antes de iniciar la operación con el hardware real por primera vez, conecte el ESP32 por USB y ejecute:

```powershell
.\.venv\Scripts\python.exe scripts/calibracion_campo.py --port COM3
```

El asistente interactivo realiza tres pasos automáticos y guarda los resultados en `.env`:
1. **Paso 1 — Sonda Capacitiva ($R_s$ y $R_h$):** Toma 10 muestras ADC con la sonda seca en aire (calcula la mediana $R_s$) y 10 muestras con la sonda sumergida en agua hasta la línea blanca (calcula la mediana $R_h$).
2. **Paso 2 — Caudal de Bomba R385 ($Q$):** Envía el comando `{"accion": "ACTIVAR_RIEGO", "duracion_segundos": 5}` al ESP32, solicita los mililitros recolectados en probeta y calcula $Q\ (\text{mL/s})$.
3. **Paso 3 — Offset Térmico AHT21 vs. ENS160 ($\text{offset}_T$):** Compara la temperatura reportada por el sensor I2C contra la temperatura ambiente de referencia para descontar el autocalentamiento del ENS160.

---

## 3. Operación de la Estación SCADA HMI (`run_hmi.py`)

### 3.1. Modos de Lanzamiento

```powershell
# Modo A: Simulador Virtual integrado (sin hardware físico)
.\.venv\Scripts\python.exe run_hmi.py

# Modo B: Hardware Físico ESP32 por USB Serial (puerto COM3)
.\.venv\Scripts\python.exe run_hmi.py --port COM3

# Modo C: Demostración ágil de laboratorio (reduce descanso Delta_min a 0.5 min)
.\.venv\Scripts\python.exe run_hmi.py --port COM3 --fast
```

### 3.2. Autenticación y Pestañas de la Estación SCADA
- **Acceso Operativo (`LoginDialog`):** Usuario por defecto `admin`, clave `riego2026` (protegido con bloqueo de 30 s tras 3 intentos fallidos).
- **Pestaña 1 — Telemetría en Vivo (`TelemetryTabWidget`):** Gráfica interactiva PyQtGraph con bandas $[H_{\min}, H_{\max}]$, línea crítica $H_c$, selector de serie (`Humedad del suelo`, `Temperatura`, `Humedad ambiente`), ventana temporal (`1 min`, `5 min`, `15 min`) y exportación directa a `PNG` y `CSV`.
- **Pestaña 2 — Auditoría Cognitiva RAG (`CognitiveAuditTabWidget`):**
  - Buscador en lenguaje natural (*Consultor RAG*) para preguntar por qué se regó o pospuso el riego.
  - Simulador de escenarios ($\theta, T, HR$, estado de sonda) y botones rápidos (`Flujo en Vivo`, `¿Cuándo y Cuánto?`, `Fórmulas FAO-56`).
  - Tarjeta amarilla **Human-In-The-Loop (`[HITL] AUTORIZACIÓN OPERATIVA REQUERIDA`)** para aprobar o rechazar propuestas retenidas por `SONDA_SOSPECHOSA` o `TEMPERATURA_CRITICA`.
- **Pestaña 3 — Estrategias y Fórmulas (`StrategiesTabWidget`):** Comparativa en tiempo real de las 3 estrategias GoF (`UMBRAL_FIJO`, `PREDICTIVA_RAG`, `PROGRAMADA_HORARIO`) y calculadora hidráulica con sustitución numérica en vivo.
- **Panel Derecho de Mando (`ControlPanelWidget`):** Conmutación `Modo Automático / Manual`, activación manual acotada $[t_{\min}, t_{\max}]$ y botón rojo **`PARADA DE EMERGENCIA [E-STOP]`**.

---

## 4. Servidor API REST de Solo Consulta (`presentation/api/server.py`)

Para levantar el servidor FastAPI en el puerto `8000`:

```powershell
.\.venv\Scripts\uvicorn.exe presentation.api.server:app --host 0.0.0.0 --port 8000 --reload
```

| Método y Endpoint | Descripción | Esquema de Respuesta |
| :--- | :--- | :--- |
| `GET /health` | Estado de salud del servidor y modo de seguridad (`SOLO_CONSULTA`). | `{"estado": "SALUDABLE", ...}` |
| `GET /api/v1/zonas` | Lista todas las zonas configuradas y sus parámetros FAO-56. | `List[ZonaResponseSchema]` |
| `GET /api/v1/zonas/{zona_id}` | Detalle de una zona de cultivo específica. | `ZonaResponseSchema` |
| `GET /api/v1/historico/{zona_id}` | Serie temporal de lecturas (`?tipo_variable=humedad_suelo&limite=100`). | `List[LecturaResponseSchema]` |
| `GET /api/v1/reporte/{zona_id}` | Reporte analítico de KPIs (tasa de secado, estabilidad $E\%$, volumen total). | `ReporteHistoricoSchema` |
| `GET /api/v1/auditoria/{zona_id}` | Historial de decisiones del Agente RAG con citas y nivel de confianza. | `List[DecisionAuditoriaSchema]` |

---

## 5. Compilación y Despliegue del Firmware ESP32 (`firmware/esp32_firmware/`)

El firmware ubicado en [`firmware/esp32_firmware/src/main.cpp`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/firmware/esp32_firmware/src/main.cpp) se compila y flashea con **PlatformIO**:

```powershell
cd firmware/esp32_firmware
pio run --target upload
pio device monitor -b 115200
```

### Contratos JSON del Firmware ESP32
- **Telemetría emitida (cada 5 s por MQTT y USB Serial):**
  - Trama compacta: `{"zona_id": "ZONA-01", "sensor": "humedad_suelo", "valor": 16.4, "adc": 2480, "unidad": "%"}`
  - Trama agrupada: `{"nodo_id": "ESP32-CAMPO-01", "zona_id": "ZONA-01", "temperatura": 28.5, "humedad_ambiente": 64.0, "humedad_suelo": 16.4, "adc": 2480, "luminosidad": 0.45, "bomba_activa": false, "rssi_dbm": -58}`
- **Comandos M2M aceptados (vía tópico `v1/irrigation/+/command` o línea JSON por USB Serial):**
  - Activar riego: `{"accion": "ACTIVAR_RIEGO", "duracion_segundos": 10}` (también acepta el alias `"REGAR"`)
  - Detener riego: `{"accion": "DETENER_RIEGO"}`
  - Calibrar / Lectura inmediata: `{"accion": "CALIBRAR"}`
  - Reiniciar nodo: `{"accion": "REINICIAR"}`
