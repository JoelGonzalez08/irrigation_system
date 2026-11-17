# 05. Protocolo de Validación Cuasiexperimental y Métricas de Desempeño

## 1. Diseño Cuasiexperimental de Series Temporales (`C1`, `C2`, `C3`)

Para validar empíricamente y mediante simulación determinista la superioridad del enfoque predictivo ciberfísico frente a los métodos tradicionales, el módulo [`core/services/experimental_validator.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/core/services/experimental_validator.py) implementa un diseño cuasiexperimental bajo un **mismo perfil agroclimático reproducible** (semilla fija, ciclos diurnos/nocturnos de radiación y temperatura, y perturbaciones estocásticas controladas):

| Condición | Estrategia Evaluada | Regla de Decisión | Limitación Estructural |
| :---: | :--- | :--- | :--- |
| **`C1`** | **Riego Programado por Horario (`EstrategiaProgramadaHorario`)** | Activa un pulso fijo en ventanas horarias preestablecidas (`06:00` y `18:00`), salvo bloqueo de seguridad por saturación. | Ciego a la demanda evaporativa real ($ET_c, VPD$); genera déficit en mediodías cálidos o sobrerriego en días nublados. |
| **`C2`** | **Control Reactivo por Umbral Fijo (`EstrategiaUmbralFija`)** | Dispara el riego únicamente después de que la humedad cae a $\theta \le H_c$ ($\theta_{\text{umbral}}$). | Puramente reactivo: actúa cuando el cultivo ya entró en incipiente estrés hídrico o cuando el pico radiativo del mediodía acelera la desecación. |
| **`C3`** | **Control Predictivo Ciberfísico RAG (`EstrategiaPredictiva`)** | Combina la compuerta diagnóstica de Nivel 2, la proyección de tasa de secado ($\hat{r}$, $t_{\text{umbral}}$), el pronóstico $ET_0$ y el Agente RAG con Guardrail Determinista. | Anticipa la caída hacia $H_c$ aplicando pulsos fraccionados preventivos y pospone el riego si se prevé precipitación o baja demanda. |

---

## 2. Indicadores Clave de Desempeño (KPIs) y Fórmulas de Evaluación

El validador calcula automáticamente cinco métricas cuantitativas para cada condición experimental:

1. **Volumen Hídrico Total Consumido ($V_{\text{total}}$, $\text{mL}$):**
   $$V_{\text{total}} = \sum_{k=1}^{N_{\text{riegos}}} Q \cdot \Delta t_k$$
2. **Ahorro Hídrico Relativo ($\Delta V\%$) de `C3` frente a `C1` y `C2`:**
   $$\Delta V_{C3 \text{ vs } C2} (\%) = \frac{V_{\text{total}, C2} - V_{\text{total}, C3}}{V_{\text{total}, C2}} \times 100$$
3. **Indicador de Estabilidad Hídrica en Banda Óptima ($E\%$, Ecuación 5):**
   Porcentaje del tiempo total de operación en el que la humedad del suelo permanece dentro de la banda de confort agronómico $[H_{\min}, H_{\max}]$ (o $[\theta_{\text{umbral}}, \theta_{FC}]$):
   $$E (\%) = \frac{1}{M} \sum_{j=1}^{M} \mathbb{I}\!\left(\theta_j \in [H_{\min}, H_{\max}]\right) \times 100$$
4. **Excursiones Críticas bajo $H_c$ ($N_{\text{violaciones}}$):**
   Número de pasos temporales en los que el cultivo sufrió déficit hídrico severo ($\theta_j < H_c$).
5. **Trazabilidad y Cero Alucinaciones ($T_{\text{auditoría}} = 100\%$):**
   Proporción de decisiones predictivas en `C3` respaldadas por fragmentos reales del corpus vectorial y validadas por los guardrails deterministas.

---

## 3. Evaluación del Modelo Numérico de Tasa de Secado (`ModeloTasaSecado`)

El regresor [`intelligence/drying_rate_model.py`](file:///c:/Users/soulg/OneDrive/Desktop/Programaci%C3%B3n/irrigation_system/intelligence/drying_rate_model.py) se entrena con partición **estrictamente cronológica (80% entrenamiento pasado / 20% prueba futura, sin *shuffle*)** para impedir fuga de información temporal (*data leakage*):

- **Algoritmo:** `GradientBoostingRegressor(n_estimators=100, learning_rate=0.08, max_depth=3, min_samples_split=4, random_state=42)`.
- **Vector de Características ($X$):** `["humedad_suelo", "temperatura", "luminosidad", "hora_del_dia", "minutos_desde_ultimo_riego"]`.
- **Variable Objetivo ($y$):** `caida_humedad_1h` ($\text{\%/h}$), excluyendo automáticamente cualquier ventana con evento de riego activo.
- **Reentrenamiento Continuo MLOps (`MLOpsRetrainingWorker`):** Evalúa periódicamente el modelo *Challenger* contra el *Champion* en memoria y solo lo promueve (*Hot-Reload* con `threading.RLock`) si alcanza $R^2 > 0.35$ y mejora o iguala el MSE previo.
