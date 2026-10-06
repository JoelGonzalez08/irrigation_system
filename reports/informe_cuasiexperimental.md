# Informe de Validación Cuasiexperimental del Sistema de Riego Predictivo
**Zona Evaluada:** `EXP-ZONA-01` | **Especie:** Lactuca sativa L. (Lechuga)
**Periodo de Prueba:** 48.0 horas (288 pasos temporales de 10 min)

## 1. Tabla Comparativa de Indicadores de Rendimiento (Tabla 10)

| Métrica / Indicador | C1: Convencional (Horario Fijo) | C2: Reactivo (Umbral Hc) | C3: Predictivo (RAG + dH/dt) |
| :--- | :---: | :---: | :---: |
| **Volumen Total ($V_{tot}$)** | 1.80 L (1800 ml) | 1.12 L (1125 ml) | 1.50 L (1500 ml) |
| **Activaciones Bomba ($N$)** | 4 ciclos | 3 ciclos | 5 ciclos |
| **Estabilidad Hídrica ($E$) [Eq. 5]** | **68.4%** | **6.9%** | **81.6%** |
| **Estrés Hídrico ($H \le H_c$)** | 0.0% (0 pasos) | 1.0% (3 pasos) | 0.0% (0 pasos) |
| **Humedad Media ($\%$)** | 72.1% | 49.0% | 63.9% |
| **Rango Registrado [$H_{min}, H_{max}$]** | [59.4%, 83.9%] | [39.8%, 64.9%] | [55.5%, 72.3%] |
| **Desviación Estándar ($\sigma_H$)** | 5.61 | 5.73 | 4.12 |
| **Ahorro Hídrico Relativo ($A$) [Eq. 6]** | Línea Base (0.0%) | +37.5% | **+16.7%** |

## 2. Contrastación de la Hipótesis del Proyecto
**Resultado:** `CONFIRMADA CIENTÍFICAMENTE`

- **Ahorro de Agua C3 vs C1:** `+16.7%`
- **Incremento de Estabilidad C3 vs C1:** `+13.2% puntos porcentuales`
- **Incremento de Estabilidad C3 vs C2:** `+74.7% puntos porcentuales`

### Conclusión y Análisis Agronómico:
La estrategia predictiva C3 demostró una reducción del consumo hídrico del +16.7% respecto a la programación convencional C1, alcanzando un índice de estabilidad hídrica E = 81.6% en la banda óptima de la especie [60.0%, 75.0%] (superior en +13.2% puntos a C1 y en +74.7% puntos a C2). Adicionalmente, eliminó el estrés hídrico (0.0% frente a 1.0% en C2 reactivo), validando plenamente la superioridad fisiológica y la viabilidad técnica del modelo predictivo.
