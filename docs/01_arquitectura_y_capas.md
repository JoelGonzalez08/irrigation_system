# 01. Arquitectura del Sistema y Capas de Software

## 1. Visión Arquitectónica Ciberfísica

El **Sistema IoT de Riego Predictivo** está diseñado bajo los principios de **Clean Architecture (Arquitectura Hexagonal)**, programación orientada a objetos (POO) y diseño guiado por el dominio (*Domain-Driven Design*). Su propósito es acoplar la dinámica física del continuo **Suelo–Planta–Atmósfera (SPA)** con un sistema de control determinista de misión crítica y un motor cognitivo de Nivel 3 basado en **RAG Agéntico**.

> [!IMPORTANT]
> **Invariante Arquitectónica Suprema ("El LLM propone, pero el código dispone"):**
> Ningún modelo de lenguaje (LLM) ni servicio externo tiene acceso directo al hardware ni puede accionar el relé de la bomba. Toda decisión generada por la capa de inteligencia (`intelligence/`) es un objeto de valor inmutable (`DecisionRiego` / `ResultadoTerminalPropuesta`) que debe atravesar los guardrails deterministas del dominio (`core/`) antes de convertirse en un pulso eléctrico hacia el actuador.

---

## 2. Arquitectura de 4 Capas + Campo

El sistema se organiza en cuatro capas concéntricas de software en Python, complementadas por la capa física de campo (firmware C++ en ESP32 y simulador virtual):

```mermaid
flowchart TB
    subgraph CAMPO["Capa 0: Nodo IoT de Campo y Simulación (firmware/ & simulator/)"]
        ESP32["ESP32 Físico (main.cpp)<br/>ADC Sonda + AHT21/ENS160 + VEML7700 + L298N/R385"]
        VESP["Simulador Virtual (VirtualESP32)<br/>Dinámica física de secado e hidratación"]
    end

    subgraph INFRA["Capa 2: Infraestructura M2M y Persistencia (infrastructure/)"]
        MQTT["MqttCommunicationManager<br/>(paho-mqtt v2 + Watchdog)"]
        SER["SerialCommunicationManager<br/>(pyserial USB/UART Fallback)"]
        BRIDGE["M2MBridge<br/>Orquestador M2M + Filtro Edafológico"]
        REPO_OP["RepositorioOperativo<br/>SQLite WAL (operativa.db)"]
        REPO_CON["RepositorioConocimiento<br/>SQLite WAL (conocimiento.db)"]
        BUF["LocalBuffer<br/>Patrón Outbox Thread-Safe"]
    end

    subgraph CORE["Capa 1: Núcleo de Dominio y Control Determinista (core/)"]
        MODELS["Entidades de Dominio (core/models/)<br/>ZonaCultivo, Sensor, Actuador, LecturaSensor, EventoRiego,<br/>NodoESP32, Prediccion, FuenteDocumentalExterna, Tecnico, Usuario"]
        FILTER["FiltroEdafolico (core/services/signal_filter.py)<br/>Compensador Térmico + Hampel MAD + Kalman 1D"]
        FORMULAS["Motor Físico FAO-56 (core/services/)<br/>agro_formulas.py (F01-F34), etapas.py, monitoreo.py, hardware.py"]
        FSM["ControladorRiego FSM (core/state_machine/)<br/>11 Estados + Guardas G1, G2, F1-F4"]
        STRAT["Patrón Strategy (core/strategies/)<br/>EstrategiaUmbralFija | EstrategiaProgramadaHorario | EstrategiaPredictiva"]
    end

    subgraph INTEL["Capa 3: Inteligencia Predictiva y RAG Agéntico (intelligence/)"]
        GBR["ModeloTasaSecado<br/>GradientBoostingRegressor + SHA-256"]
        WEATHER["OpenMeteoClient<br/>ET0 FAO + Precipitación + Caché TTL"]
        RAG["RAGEngine + EmbeddingService (BGE-M3)<br/>3 Capas (Agronomía, Reglas Sistema, Telemetría)"]
        TOOLS["ArnesHerramientasAgente<br/>9 Herramientas Deterministas Cerradas"]
        AGENT["AgenteGeminiPredictivo + AgentePredictivoRAG<br/>Guardrail Quíntuple + Gobernanza HITL + FinOps"]
    end

    subgraph PRES["Capa 4: Presentación e Interfaces (presentation/)"]
        HMI["Estación SCADA HMI (PySide6 + PyQtGraph)<br/>Telemetría en Vivo | Auditoría Cognitiva RAG | Estrategias"]
        API["Servidor API REST (FastAPI)<br/>Solo Consulta: /zonas, /historico, /reporte, /auditoria"]
    end

    ESP32 <-->|"Wi-Fi MQTT / USB Serial"| BRIDGE
    VESP <-->|"Telemetría / Comandos"| BRIDGE
    BRIDGE --> MQTT
    BRIDGE --> SER
    BRIDGE --> FILTER
    BRIDGE --> REPO_OP
    REPO_OP -.->|"Contingencia BD"| BUF
    BRIDGE --> FSM
    FSM --> MODELS
    FSM --> FORMULAS
    FSM --> STRAT
    STRAT --> AGENT
    AGENT --> TOOLS
    TOOLS --> RAG
    TOOLS --> GBR
    TOOLS --> WEATHER
    RAG --> REPO_CON
    HMI <-->|"TelemetriaSignalBridge (Qt Signals)"| FSM
    HMI <--> AGENT
    API -->|"Solo Lectura"| REPO_OP
```

---

## 3. Estructura Detallada de Directorios y Módulos

| Directorio / Paquete | Archivos Clave | Responsabilidad Arquitectónica |
| :--- | :--- | :--- |
| **`config/`** | `settings.py` | Configuración centralizada doce-factores (`.env`), rutas de bases de datos SQLite, credenciales de broker MQTT, puerto Serial, API Key de Gemini y constantes físicas de calibración ($R_s, R_h, Q, t_0, \text{offset}_T$). |
| **`core/models/`** | `zona_cultivo.py`, `sensor.py`, `actuador.py`, `lectura.py`, `evento_riego.py`, `agro_formulas.py`, `uml_entities.py` | Entidades del dominio ricas en comportamiento: validación determinista de lecturas, conversión ADC a humedad volumétrica, balance hídrico de zona radicular ($TAW, RAW, D_r$) e invariantes físicas. |
| **`core/state_machine/`** | `states.py`, `controller.py` | Implementación de la Máquina de Estados Finitos (FSM) jerárquica (`ControladorRiego`), gestión de modos (`MODO_AUTOMATICO`, `MODO_MANUAL`), manejo de fallos (`F1`–`F4`), parada de emergencia (`E-Stop`) y verificación post-riego (`E13`). |
| **`core/strategies/`** | `base.py`, `umbral_fijo.py`, `programada.py`, `predictiva.py` | Jerarquía polimórfica del patrón *Strategy* (`EstrategiaRiego`) para intercambiar en caliente entre Nivel 1 (Horario / Umbral Fijo), Nivel 2 (Diagnóstico Agrometeorológico) y Nivel 3 (Predictivo RAG). |
| **`core/services/`** | `agro_formulas.py`, `etapas.py`, `monitoreo.py`, `hardware.py`, `signal_filter.py`, `analysis_service.py`, `mlops_worker.py`, `experimental_validator.py` | Servicios puros de dominio: 34 ecuaciones (`F01`–`F34`), contrato diagnóstico Nivel 2 $\rightarrow$ Nivel 3, filtrado digital Hampel+Kalman, análisis histórico con Pandas/OLS, reentrenamiento MLOps en segundo plano y validador cuasiexperimental. |
| **`infrastructure/persistence/`** | `database.py`, `repository.py`, `local_buffer.py` | Esquemas DDL y repositorios SQLite en modo `WAL` (`operativa.db` para series temporales y auditoría; `conocimiento.db` para corpus vectorial RAG) y cola *Outbox* (`LocalBuffer`) ante bloqueos de disco. |
| **`infrastructure/communication/`** | `mqtt_client.py`, `serial_client.py`, `m2m_bridge.py`, `message_schemas.py` | Clientes M2M concurrentes (MQTT con *Watchdog* de desconexión y contingencia automática por cable USB Serial), validación Pydantic de tramas y puente integrador `M2MBridge`. |
| **`intelligence/`** | `rag_engine.py`, `embedding_service.py`, `chunking.py`, `agent_tools.py`, `predictive_agent.py`, `gemini_agent.py`, `drying_rate_model.py`, `weather_client.py`, `storage_adapters.py`, `ingestion/pdf_loader.py` | Motor RAG de 3 capas, embeddings híbridos BGE-M3 / Gemini con *Circuit Breaker*, ingesta de manuales `.md` y `.pdf`, modelo Gradient Boosting, cliente Open-Meteo y agentes ReAct con guardrails y tickets HITL. |
| **`presentation/hmi/`** | `app.py`, `workers.py`, `theme.py`, `report_formatter.py`, `tabs/`, `components/` | Estación SCADA de escritorio en PySide6 y PyQtGraph con puente de señales Qt (`TelemetriaSignalBridge`), autenticación con bloqueo anti-fuerza bruta (`LoginDialog`) y visor interactivo de 4 etapas. |
| **`presentation/api/`** | `server.py`, `schemas.py` | API REST en FastAPI estrictamente de **solo consulta** (`GET`) para interoperabilidad con sistemas externos sin exponer actuadores físicos a la red pública. |
| **`firmware/`** | `esp32_firmware/src/main.cpp`, `platformio.ini` | Firmware en C++/Arduino para el nodo ESP32 con adquisición no bloqueante (`millis()`), publicación JSON compacta y agrupada, escucha dual MQTT/Serial y temporizador autónomo de corte de bomba (*Hardware Interlock*). |
| **`simulator/` & `scripts/`** | `virtual_esp32.py`, `calibracion_campo.py`, `entrenar_modelo.py`, `exportar_csv.py`, `probar_sistema_sin_hardware.py` | Simulador físico de campo, calibrador interactivo de sensores/bomba, entrenamiento del regresor numérico, exportación CSV y suite de pre-vuelo. |

---

## 4. Patrones de Diseño GoF y Arquitectónicos Aplicados

1. **Patrón Strategy (`core/strategies/`):**
   Encapsula los tres algoritmos de decisión hídrica (`EstrategiaUmbralFija`, `EstrategiaProgramadaHorario`, `EstrategiaPredictiva`) bajo la interfaz común `EstrategiaRiego.evaluar(contexto, zona) -> DecisionRiego`. Permite al `ControladorRiego` conmutar algoritmos en tiempo de ejecución desde la HMI o degradar automáticamente de `EstrategiaPredictiva` a `EstrategiaUmbralFija` ante fallos de red o falta de evidencia (`Guarda G1`).
2. **Patrón State / Máquina de Estados Jerárquica (`core/state_machine/`):**
   Gobierna el ciclo de vida del sistema mediante 11 macroestados (`EstadoSistema`) y subestados compuestos (`SubEstadoAutomatico` y `SubEstadoManual`), garantizando que ningún comando de riego se ejecute durante una `PARADA_EMERGENCIA` o `FALLO_ACTUADOR`.
3. **Patrón Repository & Dual Database (`infrastructure/persistence/`):**
   Aísla las consultas SQL en `RepositorioOperativo` y `RepositorioConocimiento`. Separa físicamente la base transaccional de alta frecuencia de escritura (`operativa.db`) de la base analítica de vectores (`conocimiento.db`), evitando contención de bloqueos.
4. **Patrón Adapter (`intelligence/storage_adapters.py`):**
   Define los contratos abstractos `IVectorStore` e `IObjectStore`, permitiendo operar 100% en local (`SQLiteVectorStore` + `LocalFileSystemStore`) o en la nube (`SupabaseVectorStore` con `pgvector` + `MinIOObjectStore`) con conmutación por fallo transparente.
5. **Patrón Outbox / Local Buffer (`infrastructure/persistence/local_buffer.py`):**
   Amortigua en memoria lecturas y eventos de riego cuando SQLite reporta bloqueo transitorio (`FALLO_PERSISTENCIA`), vaciándolos asíncronamente en segundo plano (`M2MBridge._buffer_flush_loop`).
6. **Patrón Observer / Signal Bridge (`presentation/hmi/workers.py`):**
   Desacopla los hilos de adquisición M2M y razonamiento del LLM respecto al hilo principal (GUI) de Qt mediante señales thread-safe (`QtCore.Signal`), manteniendo la interfaz gráfica fluida en todo momento.
