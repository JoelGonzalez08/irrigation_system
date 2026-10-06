# Sistema IoT de Riego Predictivo para Cultivos Bajo Cubierta

> **Universidad Tecnológica de Bolívar (UTB)**  
> **Curso:** Computación e Interfaces  
> **Autores:** Joel David González, Maykol Stiven Madrid, Álvaro Jesús Ayala, Daniel Ivan Sanchez, Pedro Nel Galeano  
> **Docente:** Malorys Mercedes Elles Fang  

---

## 📖 Descripción del Proyecto

Sistema ciberfísico para la optimización del recurso hídrico en cultivos bajo cubierta mediante automatización IoT y un agente de decisión inteligente (*RAG + LLM*). El sistema supera los esquemas reactivos convencionales (*riego por umbral fijo*) incorporando análisis predictivo de dinámicas ambientales y directrices agronómicas de referencia (**FAO-56**).

---

## 🏗️ Arquitectura del Software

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
├── presentation/                # Interfaz de Usuario (HMI PyQt6) y API REST (FastAPI)
├── simulator/                   # Nodo Virtual ESP32 (Mocking de hardware IoT)
└── tests/                       # Suite de pruebas unitarias y de integración
```

---

## 🚀 Inicio Rápido (Entorno Local)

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
