# Sistema IoT de Riego Predictivo para Cultivos Bajo Cubierta

> **Universidad Tecnológica de Bolívar (UTB)**  
> **Curso:** Computación e Interfaces  
> **Autores:** Joel David González, Maykol Stiven Madrid, Álvaro Jesús Ayala, Daniel Ivan Sanchez, Pedro Nel Galeano  
> **Docente:** Malorys Mercedes Elles Fang  

---

## Descripción del Proyecto

Sistema ciberfísico para la optimización del recurso hídrico en cultivos bajo cubierta mediante automatización IoT y un agente de decisión inteligente (*RAG + LLM*). El sistema supera los esquemas reactivos convencionales (*riego por umbral fijo*) incorporando análisis predictivo de dinámicas ambientales y directrices agronómicas de referencia (**FAO-56**).

---

## Arquitectura del Software

El sistema sigue una **Arquitectura en Capas Limpia (Clean Layered Architecture)**:

```text
irrigation_system/
├── config/                      # Configuración tipada (Pydantic Settings)
├── core/                        # Lógica de Dominio pura (POO)
│   ├── models/                  # Sensor, Actuador, LecturaSensor, ZonaCultivo, EventoRiego
│   ├── strategies/              # Patrón Strategy (UmbralFija, Programada, Predictiva)
│   ├── state_machine/           # FSM y Controlador de Riego resiliente
│   └── services/                # Módulo de Análisis Histórico (Pandas)
├── intelligence/                # Motor RAG y resolución de Cold Start agronómico
├── infrastructure/              # Adaptadores de Entrada/Salida
│   ├── persistence/             # Patrón Repository (SQLite) + Buffer de Fallo
│   └── communication/           # Broker MQTT (Mosquitto) + Fallback Serial
├── presentation/                # HMI PySide6 (app.py, theme.py, widgets.py, login.py) y API REST (FastAPI)
├── simulator/                   # Nodo Virtual ESP32 (Mocking de hardware IoT)
└── tests/                       # Suite de pruebas unitarias y de integración
```

---

## Inicio Rápido (Entorno Local)

### 1. Activar el Entorno Virtual

En Windows (PowerShell):
```powershell
.\.venv\Scripts\Activate.ps1
```

O en CMD:
```cmd
.\.venv\Scripts\activate.bat
```

### 2. Ejecutar Pruebas Automatizadas

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

### 3. Ejecutar el Simulador Virtual de Campo (Mocking IoT)

Permite simular el nodo ESP32 con desecación física y respuesta a riego sin requerir hardware conectado:

```powershell
.\.venv\Scripts\python.exe -m simulator.virtual_esp32
```

### 4. Ejecutar la HMI (Panel de Supervisión)

```powershell
.\.venv\Scripts\python.exe run_hmi.py
```

También puede iniciarse con doble clic en `run_hmi.bat`.

Credenciales de demostración: usuario `admin`, contraseña `riego2026`.

---

## Características de la HMI

- Panel de **tres columnas** con tema oscuro: métricas, gráfica temporal y operación.
- Badges en vivo de **modo**, **estrategia activa**, **estado FSM** y **calidad de la telemetría**.
- KPIs de riegos del día, volumen consumido, último riego y estabilidad de la sesión.
- Tarjetas de humedad del suelo, temperatura, humedad ambiente y estado de bomba con indicadores de estado.
- Gráfica con eje temporal real, banda óptima sombreada, umbrales `Hc`, `Hmin` y `Hmax`, selector de serie (humedad, temperatura o humedad ambiente), ventana de 1/5/15 min, pausa y tooltip.
- Controles sincronizados con el estado del controlador, confirmación de riego manual, parada de emergencia y restablecimiento solo cuando corresponde.
- Alertas persistentes ante emergencia, pérdida de telemetría o humedad fuera de la banda óptima.
- Bitácora filtrable por categoría, con autoscroll, copia, exportación y opción de colapsar el panel.
- Exportación de gráfica (PNG), serie de datos (CSV) y bitácora (TXT).
- Preferencias de geometría, serie, ventana temporal y bitácora persistidas con `QSettings`.
- Atajos: `F1` ayuda, `F11` pantalla completa, `Ctrl+P` pausar gráfica, `Ctrl+L` limpiar gráfica, `Ctrl+Shift+G` exportar PNG, `Ctrl+Shift+C` exportar CSV, `Ctrl+Shift+L` exportar bitácora, `Ctrl+Q` salir.

> **Alcance:** esta versión de la HMI consume el estado existente del controlador. No modifica la lógica de decisión, la persistencia, la comunicación M2M, el agente RAG ni el flujo de login.
