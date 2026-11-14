# 02. Diagramas UML y Diagramas de Procesos del Sistema

Este documento consolida y formaliza todos los diagramas de ingeniería del proyecto (incluyendo los diagramas de casos de uso, clases, máquina de estados, secuencia, flujo general y procesos por estrategia `ST1`, `ST2` y `ST3`), junto con su **matriz de trazabilidad exacta hacia el código fuente**.

---

## 1. Diagrama de Arquitectura Secuencial de 5 Fases

Representa las cinco fases operativas propuestas originalmente en el diseño conceptual del sistema:

```mermaid
flowchart LR
    F1["Fase 1: Adquisición<br/>Sonda Capacitiva + AHT21/ENS160 + VEML7700"] --> F2["Fase 2: Transmisión M2M<br/>MQTT (Mosquitto) + Fallback USB Serial"]
    F2 --> F3["Fase 3: Evaluación Lógica<br/>Filtro Hampel/Kalman + FSM + Strategy + RAG"]
    F3 --> F4["Fase 4: Activación Física<br/>Driver L298N + Mini Bomba R385 + Interlock"]
    F4 --> F5["Fase 5: Persistencia y Retroalimentación<br/>SQLite WAL + Verificación Post-Riego F30 + MLOps"]
    F5 -.->|"Reentrenamiento y Curva de Secado"| F3
```

---

## 2. Diagrama de Casos de Uso UML

Contempla los **4 actores** del sistema (`Técnico`, `Usuario / Agricultor`, `Nodo ESP32` y `Aplicación Externa`) y los **16 casos de uso** con sus relaciones estereotipadas `«include»` y `«extend»`:

```mermaid
flowchart LR
    TEC(["«actor»<br/>Técnico Agrícola / IoT"])
    USR(["«actor»<br/>Usuario / Agricultor"])
    ESP(["«actor»<br/>Nodo ESP32 (Campo)"])
    EXT(["«actor»<br/>Aplicación Externa"])

    subgraph SISTEMA["Sistema IoT de Riego Predictivo Bajo Cubierta"]
        CU01(["CU-01: Calibrar sensor"])
        CU02(["CU-02: Configurar estrategia de riego"])
        CU03(["CU-03: Establecer estrategia de riego"])
        CU04(["CU-04: Desplegar nodo IoT"])
        CU05(["CU-05: Reiniciar nodo"])

        CU06(["CU-06: Monitorear zona de cultivo"])
        CU07(["CU-07: Alternar modo de operación"])
        CU08(["CU-08: Activar riego manual"])
        CU09(["CU-09: Consultar histórico"])
        CU10(["CU-10: Generar reporte de análisis histórico"])

        CU11(["CU-11: Recibir lectura de sensor"])
        CU12(["CU-12: Ejecutar ciclo de riego automático"])
        CU13(["CU-13: Evaluar estrategia de riego"])
        CU14(["CU-14: Aplicar riego predictivo"])
        CU15(["CU-15: Consultar agente predictivo RAG"])
        CU16(["CU-16: Recuperar contexto documental externo"])
        CU17(["CU-17: Activar actuador"])
        CU18(["CU-18: Registrar evento de riego"])
    end

    TEC --> CU01
    TEC --> CU02
    CU02 -.->|"«include»"| CU03
    TEC --> CU04
    CU04 -.->|"«include»"| CU05

    USR --> CU06
    USR --> CU07
    CU08 -.->|"«extend»<br/>[modoManual == true]"| CU07
    CU08 -.->|"«include»"| CU17
    CU08 -.->|"«include»"| CU18
    USR --> CU09
    EXT --> CU09
    CU09 -.->|"«include»"| CU10

    ESP --> CU11
    CU11 -.->|"«include»"| CU12
    CU12 -.->|"«include»"| CU13
    CU12 -.->|"«include»"| CU17
    CU17 -.->|"«include»"| CU18
    CU14 -.->|"«extend»<br/>[estrategia == Predictiva]"| CU13
    CU14 -.->|"«include»"| CU15
    CU16 -.->|"«extend»"| CU15
```

### Matriz de Trazabilidad de Casos de Uso a Código

| Caso de Uso | Clase y Método UML | Implementación en el Repositorio |
| :--- | :--- | :--- |
| **CU-01: Calibrar sensor** | `Tecnico.calibrarSensor(sensorId, offset)` | `core/models/uml_entities.py:Tecnico.calibrar_sensor`, `core/models/sensor.py` y `scripts/calibracion_campo.py` |
| **CU-02 / CU-03: Configurar y establecer estrategia** | `Tecnico.configurarEstrategia` / `ControladorRiego.establecerEstrategia` | `core/state_machine/controller.py:ControladorRiego.establecer_estrategia` |
| **CU-04 / CU-05: Desplegar y reiniciar nodo** | `Tecnico.desplegarNodo` / `NodoESP32.reiniciar()` | `core/models/uml_entities.py:NodoESP32.reiniciar` y comando `"REINICIAR"` en `firmware/esp32_firmware/src/main.cpp` |
| **CU-06: Monitorear zona de cultivo** | `Usuario.monitorearZona(zonaId)` / `PanelHMI.mostrarEstado` | `presentation/hmi/app.py:IrrigationHMIMainWindow.actualizar_telemetria` |
| **CU-07: Alternar modo de operación** | `PanelHMI.alternarModo(modoManual)` / `ControladorRiego.activarModoManual` | `core/state_machine/controller.py:ControladorRiego.alternar_modo` |
| **CU-08: Activar riego manual** | `Usuario.activarRiegoManual(zonaId, duracion)` | `core/state_machine/controller.py:ControladorRiego.ejecutar_ciclo_riego_manual` |
| **CU-09 / CU-10: Consultar histórico y reporte** | `APIRest.consultarHistorico` / `AnalisisHistorico.generarReporte` | `presentation/api/server.py:consultar_historico` y `core/services/analysis_service.py:generar_reporte` |
| **CU-11 / CU-12: Recibir lectura y ciclo automático** | `ControladorRiego.recibirLectura` / `ejecutarCicloRiego` | `core/state_machine/controller.py:recibir_telemetria`, `recibir_lectura`, `_ejecutar_ciclo_automatico` |
| **CU-13 / CU-14: Evaluar estrategia / Riego predictivo** | `EstrategiaRiego.evaluar(valorLectura)` | `core/strategies/umbral_fijo.py`, `programada.py`, `predictiva.py` |
| **CU-15 / CU-16: Consultar agente RAG y contexto** | `AgentePredictivoRAG.predecir` / `recuperarContexto` | `intelligence/gemini_agent.py`, `intelligence/predictive_agent.py`, `intelligence/rag_engine.py` |
| **CU-17 / CU-18: Activar actuador y registrar evento** | `Actuador.activar(duracion)` / `RepositorioDatos.guardarEvento` | `core/models/actuador.py:Actuador.activar` e `infrastructure/persistence/repository.py:guardar_evento` |

---

## 3. Diagrama de Clases UML (Estereotipos BCE: Boundary, Control, Entity)

```mermaid
classDiagram
    class Tecnico {
        <<actor>>
        +UUID id
        +str nombre
        +str especialidad
        +calibrarSensor(sensorId, offset) bool
        +configurarEstrategia(zonaId, estrategiaId) bool
        +desplegarNodo(nodoId) bool
    }

    class Usuario {
        <<actor>>
        +UUID id
        +str nombre
        +str rolAsignado
        +monitorearZona(zonaId) dict
        +activarRiegoManual(zonaId, duracionSegundos) bool
        +consultarHistorico(zonaId, fechaInicio, fechaFin) list
    }

    class APIRest {
        <<boundary>>
        +UUID id
        +int puerto
        +str endpointActivo
        +consultarHistorico(zonaId, fechaInicio, fechaFin) list
    }

    class PanelHMI {
        <<boundary>>
        +UUID id
        +str estadoPantalla
        +bool modoManual
        +mostrarEstado(mensaje) void
        +alternarModo(modoManual) void
        +onBotonRiegoPresionado(duracion) void
    }

    class ControladorRiego {
        <<control>>
        +UUID id
        +bool modoManual
        +bool estadoRiego
        +EstadoSistema estado
        +recibirLectura(sensorId, valor) DecisionRiego
        +recibir_telemetria(telemetria) DecisionRiego
        +establecerEstrategia(estrategia) void
        +ejecutarCicloRiego(zonaId) DecisionRiego
        +activarModoManual() void
    }

    class EstrategiaRiego {
        <<control / abstract>>
        #UUID id
        #str tipo
        +evaluar(contexto, zona)* DecisionRiego
    }

    class EstrategiaProgramadaHorario {
        <<control>>
        +list horarios_riego
        +int duracion_base
        +evaluar(contexto, zona) DecisionRiego
    }

    class EstrategiaUmbralFija {
        <<control>>
        +float umbral_minimo
        +int duracion_base
        +evaluar(contexto, zona) DecisionRiego
    }

    class EstrategiaPredictiva {
        <<control>>
        +IAgentePredictivo agente_predictivo
        +EstrategiaUmbralFija estrategia_respaldo
        +evaluar(contexto, zona) DecisionRiego
    }

    class AgentePredictivoRAG {
        <<control>>
        +UUID id
        +entrenar(historicoDatos) dict
        +recuperarContexto(consulta) tuple
        +predecir(valorActual) DecisionRiego
        +predecir_demanda(contexto) DecisionRiego
    }

    class AnalisisHistorico {
        <<control>>
        +UUID id
        +int diasAnalizados
        +calcularTendencias(sensorId) dict
        +generarReporte(zonaId) dict
    }

    class RepositorioOperativo {
        <<control>>
        +UUID id
        +str dbPath
        +guardarLectura(sensorId, valor) void
        +guardarEvento(zonaId, duracion) void
        +obtenerHistorico(sensorId, limite) list
    }

    class FuenteDocumentalExterna {
        <<entity>>
        +UUID id
        +str fuente
        +consultar(tema) str
    }

    class Prediccion {
        <<entity>>
        +UUID id
        +float valorEstimado
        +float confianza
        +datetime fechaGeneracion
        +esConfiable() bool
    }

    class ZonaCultivo {
        <<entity>>
        +str zona_id
        +str nombre_zona
        +str especie
        +float hc
        +float theta_fc
        +float theta_wp
        +str etapa_fenologica
        +esDeficitario(humedadActual) bool
        +calcular_dosis_optima(humedadActual) tuple
    }

    class NodoESP32 {
        <<entity>>
        +str id
        +str zona_id
        +str identificador_dispositivo
        +reiniciar() bool
    }

    class Sensor {
        <<entity / abstract>>
        #str sensor_id
        #str nodo_id
        #str tipo
        #str unidad_medida
        +leer()* float
    }

    class SensorHumedadSuelo {
        +float r_seco
        +float r_agua
        +convertir_adc_a_porcentaje(lectura_adc) float
    }

    class SensorLuz {
        +float sensibilidad
    }

    class SensorTemperatura {
        +float offset
    }

    class Actuador {
        <<entity>>
        +str actuador_id
        +str nodo_id
        +str tipo
        +bool estado_actual
        +activar(duracion_segundos) bool
        +desactivar() bool
    }

    class LecturaSensor {
        <<entity>>
        +str id
        +str sensor_id
        +float valor
        +datetime fecha_hora
        +str calidad
        +es_valida() tuple
    }

    class EventoRiego {
        <<entity>>
        +str id
        +str zona_id
        +str actuador_id
        +str estrategia_id
        +datetime hora_inicio
        +int duracion_segundos
        +str origen
        +resumen() str
    }

    Tecnico --> Sensor : calibra
    Tecnico --> ControladorRiego : configura
    Tecnico --> NodoESP32 : despliega / reinicia
    Usuario --> PanelHMI : opera
    Usuario --> APIRest : consulta
    PanelHMI --> ControladorRiego : controla / observa
    APIRest --> RepositorioOperativo : lee
    APIRest --> AnalisisHistorico : solicita reporte
    ControladorRiego --> EstrategiaRiego : delega decisión
    ControladorRiego --> ZonaCultivo : supervisa
    ControladorRiego --> Actuador : acciona
    ControladorRiego --> RepositorioOperativo : persiste
    EstrategiaRiego <|-- EstrategiaProgramadaHorario
    EstrategiaRiego <|-- EstrategiaUmbralFija
    EstrategiaRiego <|-- EstrategiaPredictiva
    EstrategiaPredictiva --> AgentePredictivoRAG : invoca Nivel 3
    EstrategiaPredictiva --> EstrategiaUmbralFija : fallback G1
    AgentePredictivoRAG --> FuenteDocumentalExterna : recupera RAG
    AgentePredictivoRAG --> Prediccion : emite
    AgentePredictivoRAG --> AnalisisHistorico : consulta tendencias
    ZonaCultivo "1" *-- "1..*" NodoESP32
    ZonaCultivo "1" *-- "1..*" Actuador
    NodoESP32 "1" *-- "1..*" Sensor
    Sensor <|-- SensorHumedadSuelo
    Sensor <|-- SensorLuz
    Sensor <|-- SensorTemperatura
    Sensor "1" --> "0..*" LecturaSensor : genera
    Actuador "1" --> "0..*" EventoRiego : ejecuta
```

---

## 4. Diagrama de Máquina de Estados UML (FSM Jerárquica)

Modela el comportamiento reactivo, las transiciones entre modos y la tolerancia a fallos del `ControladorRiego` ([core/state_machine/states.py](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/state_machine/states.py) y [controller.py](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/state_machine/controller.py)):

```mermaid
stateDiagram-v2
    [*] --> INICIALIZANDO : Arranque del sistema

    INICIALIZANDO --> MODO_AUTOMATICO : Autotest OK (Sensores, BD y Broker listos)
    INICIALIZANDO --> FALLO_INICIALIZACION : Error de sensor o enlace M2M
    FALLO_INICIALIZACION --> INICIALIZANDO : [F1: reintentos < 3] Reintentar
    FALLO_INICIALIZACION --> APAGADO : [F1: reintentos >= 3] Fallo crítico de hardware

    state MODO_AUTOMATICO {
        [*] --> MONITOREANDO
        MONITOREANDO --> EVALUANDO_ESTRATEGIA : Lectura válida recibida
        EVALUANDO_ESTRATEGIA --> MONITOREANDO : Sin déficit hídrico (No regar)
        EVALUANDO_ESTRATEGIA --> RIEGO_CONVENCIONAL : [G1: Umbral fijo / Horario] Déficit detectado
        EVALUANDO_ESTRATEGIA --> RIEGO_PREDICTIVO : [G2: Estrategia Predictiva activa] Invoca Agente RAG
        RIEGO_PREDICTIVO --> FALLO_MOTOR_PREDICTIVO : Timeout / Excepción / Sin evidencia
        FALLO_MOTOR_PREDICTIVO --> RIEGO_CONVENCIONAL : Fallback seguro a Umbral Fijo [G1]
        RIEGO_CONVENCIONAL --> EJECUTANDO_RIEGO : Orden validada por Guardrails
        RIEGO_PREDICTIVO --> EJECUTANDO_RIEGO : Propuesta RAG validada por Guardrails
        EJECUTANDO_RIEGO --> REGISTRANDO_EVENTO : Confirmación de actuador OK
        REGISTRANDO_EVENTO --> MONITOREANDO : Escritura en SQLite OK + Post-verificación F30
    }

    state MODO_MANUAL {
        [*] --> ESPERANDO_COMANDO
        ESPERANDO_COMANDO --> RIEGO_MANUAL_ACTIVO : Operador presiona Regar (validado < saturación)
        RIEGO_MANUAL_ACTIVO --> ESPERANDO_COMANDO : Tiempo cumplido o Detener Riego
    }

    MODO_AUTOMATICO --> MODO_MANUAL : Operador activa Modo Manual
    MODO_MANUAL --> MODO_AUTOMATICO : Operador activa Modo Automático

    MODO_AUTOMATICO --> FALLO_PERSISTENCIA : Error de bloqueo SQLite al guardar
    FALLO_PERSISTENCIA --> MODO_AUTOMATICO : Encolado en LocalBuffer (Outbox) exitoso

    MODO_AUTOMATICO --> FALLO_TELEMETRIA : Watchdog M2M sin datos (> timeout)
    FALLO_TELEMETRIA --> MODO_AUTOMATICO : Telemetría restablecida [reintentos < 3]
    FALLO_TELEMETRIA --> MODO_DEGRADADO : [F3: reintentos >= 3] Conmuta a Serial y Umbral Fijo
    MODO_DEGRADADO --> MODO_AUTOMATICO : Enlace nominal recuperado
    MODO_DEGRADADO --> PARADA_EMERGENCIA : [F4: degradación prolongada >= umbral crítico]

    MODO_AUTOMATICO --> FALLO_ACTUADOR : Sin confirmación física de bomba/relé
    FALLO_ACTUADOR --> MODO_AUTOMATICO : Reintento exitoso en ciclo
    FALLO_ACTUADOR --> PARADA_EMERGENCIA : [F2: fallo persiste tras reintento] Cortar relé

    MODO_AUTOMATICO --> PARADA_EMERGENCIA : Botón E-Stop / Inundación detectada
    MODO_MANUAL --> PARADA_EMERGENCIA : Botón E-Stop / Fallo actuador

    PARADA_EMERGENCIA --> MODO_AUTOMATICO : Reset explícito del operador en HMI
    PARADA_EMERGENCIA --> APAGADO : Cierre de estación
    APAGADO --> [*]
```

### Tabla de Guardas Formales de la Máquina de Estados

| Guarda | Nombre | Condición Lógica | Acción Asociada |
| :---: | :--- | :--- | :--- |
| **`G1`** | Riego Convencional | `estrategia in (UMBRAL_FIJO, PROGRAMADA)` o fallback desde Nivel 3 | Evalúa umbral estático $H_c$ o ventana horaria con bloqueo de saturación. |
| **`G2`** | Riego Predictivo | `estrategia == PREDICTIVA_RAG` y `invoca_nivel3 == True` | Invoca `AgenteGeminiPredictivo` / `AgentePredictivoRAG` con arnés de 9 herramientas. |
| **`F1`** | Reintento de Inicialización | `reintentos_inicializacion < 3` | Reintenta conexión a BD/sensores; si $\ge 3$, transiciona a `APAGADO` seguro. |
| **`F2`** | Persistencia de Fallo de Actuador | Primer fallo de `actuador.activar()` $\rightarrow$ reintenta 1 vez; si vuelve a fallar | Dispara `PARADA_EMERGENCIA` y fuerza `actuador.desactivar()`. |
| **`F3`** | Agotamiento de Telemetría | `reintentos_telemetria >= max_reintentos_telemetria` (3) | Entra en `MODO_DEGRADADO`, levanta enlace USB Serial y degrada a `EstrategiaUmbralFija`. |
| **`F4`** | Degradación Prolongada | `reintentos_telemetria >= 2 * max_reintentos_telemetria` (6) | Escala de `MODO_DEGRADADO` a `PARADA_EMERGENCIA` por pérdida total de supervisión. |

---

## 5. Diagrama de Secuencia End-to-End (Ciclo Predictivo RAG + Guardrails + Post-Verificación)

```mermaid
sequenceDiagram
    autonumber
    participant ESP as Nodo ESP32 / Simulador
    participant BRG as M2MBridge + FiltroEdafolico
    participant REP as RepositorioOperativo (SQLite)
    participant CTL as ControladorRiego (FSM)
    participant STR as EstrategiaPredictiva
    participant AGT as AgenteGeminiPredictivo (RAG)
    participant ACT as Actuador (Bomba R385)
    participant HMI as Panel HMI (PySide6)

    ESP->>BRG: Trama JSON {"humedad_suelo": 14.8, "temperatura": 33.0, ...}
    BRG->>BRG: Compensación Térmica + Hampel MAD + Kalman 1D
    BRG->>REP: guardar_lectura(lectura_filtrada)
    BRG->>CTL: recibir_telemetria(estado_zona)
    CTL->>CTL: Validar telemetría + diagnosticar() [Contrato Nivel 2]
    CTL->>STR: evaluar(ContextoEvaluacion, ZonaCultivo)
    STR->>AGT: predecir_demanda(contexto)
    AGT->>AGT: consultar_tendencia() + predecir_tiempo_a_umbral()
    AGT->>AGT: consultar_pronostico() [Open-Meteo ET0]
    AGT->>AGT: buscar_conocimiento() [BGE-M3 Top-4 en conocimiento.db]
    AGT->>AGT: Validar Guardrail Determinista Quíntuple (Citas, [tmin, tmax], Δmin, Saturación, Vol. Diario)
    AGT->>REP: guardar_decision_auditoria(trazabilidad)
    AGT-->>STR: DecisionRiego(requiere_riego=True, duracion=12s, pulsos=[4.5, 4.5, 4.5])
    STR-->>CTL: DecisionRiego
    CTL->>ACT: activar(duracion_segundos=12)
    ACT->>ESP: Comando M2M {"accion": "ACTIVAR_RIEGO", "duracion_segundos": 12}
    ACT-->>CTL: Confirmación True
    CTL->>REP: guardar_evento(EventoRiego)
    CTL->>HMI: Signal evento_riego_registrado + estado_cambiado
    Note over ESP,CTL: Transcurridos X minutos (Etapa E13 - Post-verificación F30)
    ESP->>BRG: Nueva lectura post-riego {"humedad_suelo": 17.4}
    BRG->>CTL: recibir_telemetria(...)
    CTL->>CTL: verificar_respuesta_post_riego() -> Δθ = +2.6% >= 1.0% (OK)
```

---

## 6. Diagramas de Procesos por Estrategia (`ST1`, `ST2`, `ST3`)

### 6.1. Proceso `ST1`: Estrategia Programada por Horario (`EstrategiaProgramadaHorario`)
- **Entrada:** Hora actual del sistema (`UTC` / local) y lectura validada de humedad edáfica $\theta$.
- **Monitor de Seguridad Transversal:** Antes de activar la bomba, verifica que la lectura no esté en fallo, que $\theta < \theta_{\text{sat}}$ (sin saturación) y que se haya cumplido el intervalo mínimo de infiltración $\Delta_{\min}$. Si hay saturación o anomalía, **corta o inhibe el riego sin importar el origen** y notifica a la interfaz HMI.

### 6.2. Proceso `ST2`: Estrategia de Umbral Fijo Autónomo (`EstrategiaUmbralFija`)
- **Entrada:** Lecturas validadas de suelo ($\theta$), aire ($T, HR$) y radiación ($\text{lux}$).
- **Lógica de Control:**
  1. Evalúa calidad de sonda (`calidad_sonda_unica`, `F30`). Si es `"FALLO"`, bloquea el riego.
  2. Si $\theta \ge H_{\max}$ o $\theta \ge \theta_{\text{sat}}$, inhibe por humedad suficiente/saturación.
  3. Si $\theta \le H_c$ ($\theta_{\text{umbral}}$) y $\Delta t_{\text{riego}} \ge \Delta_{\min}$, calcula la lámina de reposición $D_r$ (`F07`), el volumen bruto (`F28`) y el tren de pulsos fraccionados (`F32`) respetando la infiltración básica $I_b$.

### 6.3. Proceso `ST3`: Estrategia Predictiva RAG de 6 Bloques (`EstrategiaPredictiva`)
Conforme al diagrama `proceso_3.png`, el flujo predictivo completo consta de **6 bloques cerrados**:
1. **Bloque 1 — Captura Inicial:** Sensores de entrada $\rightarrow$ `RepositorioOperativo` $\rightarrow$ `AnalisisHistorico` $\rightarrow$ instantánea `estado_zona`.
2. **Bloque 2 — Telemetría, Alertas en GUI y Consulta Externa:** Visualización en `PanelHMI` y exposición de `consultarHistorico` vía `APIRest` para el Técnico Agrícola.
3. **Bloque 3 — Análisis Predictivo y Generación de Propuesta:** `AgenteGeminiPredictivo` / `AgentePredictivoRAG` + `OpenMeteoClient` $\rightarrow$ Validador de Evidencia (citas reales de la sesión, duración en $[t_{\min}, t_{\max}]$, $\Delta_{\min}$, volumen máximo diario). Si no hay evidencia o falla el validador $\rightarrow$ conmuta automáticamente a `EstrategiaUmbralFija` de respaldo.
4. **Bloque 4 — Interfaz y Decisión Humana (HITL):** Cuando el contrato diagnóstico detecta `SONDA_SOSPECHOSA` o `TEMPERATURA_CRITICA`, retiene la propuesta en un `TicketHITL` para aprobación o rechazo explícito del agricultor en la HMI.
5. **Bloque 5 — Control de Seguridad y Ejecución:** El monitor de seguridad verifica ausencia de saturación/anomalías, acciona el `Actuador` y persiste tanto `evento_riego` como `decisiones_auditoria`.
6. **Bloque 6 — Verificación Post-Riego y Cierre (`E13`):** Las lecturas posteriores de los sensores verifican el incremento efectivo de humedad ($\Delta\theta \ge 1.0\text{ pp}$, ecuación `F30`) y el enfriamiento microclimático, confirmando el cierre exitoso del ciclo en la HMI o emitiendo alarma de obstrucción/desacople de sonda.
