# FAO-56: Evapotranspiración del Cultivo y Demanda Hídrica

> **Referencia:** Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). *Crop evapotranspiration: Guidelines for computing crop water requirements* (FAO Irrigation and Drainage Paper No. 56). Roma: FAO.

---

## 1. Concepto Fundamental de Evapotranspiración

La demanda de agua del cultivo se relaciona con la evapotranspiración de referencia ($ET_0$) mediante el coeficiente de cultivo ($K_c$) según cada etapa fenológica:
$$ET_c = K_c \cdot ET_0$$

Donde:
* $ET_0$ es la tasa de evapotranspiración de una superficie de referencia de pasto verde bien regado (mm/día).
* $K_c$ es el coeficiente específico del cultivo que integra las características biológicas, resistencia estomática y desarrollo foliar.
* $ET_c$ es la evapotranspiración del cultivo bajo condiciones estándar óptimas (mm/día).

---

## 2. Coeficientes de Cultivo ($K_c$) por Etapas Fenológicas

El desarrollo de un cultivo bajo cubierta se divide en cuatro etapas principales:
1. **Etapa Inicial ($K_{c, ini}$):** Desde la siembra o trasplante hasta que el follaje cubre cerca del 10 % del suelo. En esta fase la transpiración es baja y predomina la evaporación directa del sustrato. Valores típicos: $0.40 - 0.70$.
2. **Etapa de Desarrollo ($K_{c, dev}$):** Rápido crecimiento foliar y radicular, desde el 10 % de cobertura hasta la floración o inicio de cuajado. El coeficiente asciende linealmente.
3. **Etapa de Media Estación ($K_{c, mid}$):** Cobertura foliar plena y fructificación. Se alcanza el pico máximo de demanda hídrica. Valores típicos: $1.05 - 1.20$.
4. **Etapa Final ($K_{c, end}$):** Maduración y senescencia previa a la cosecha. La transpiración decae progresivamente. Valores típicos: $0.65 - 0.85$.

---

## 3. Dinámica del Agua en el Suelo y Umbrales Críticos

El agua disponible en el suelo para las plantas se clasifica en:
* **Capacidad de Campo (CC):** Cantidad máxima de agua que el sustrato retiene tras drenar el exceso de agua gravitacional.
* **Punto de Marchitez Permanente (PMP):** Límite inferior donde la planta ya no puede extraer agua contra la tensión del suelo.
* **Agua Total Disponible (TAW):** Diferencia entre CC y PMP.
* **Agua Fácilmente Aprovechable (RAW):** Porción de TAW que el cultivo puede extraer sin experimentar estrés fisiológico:
  $$RAW = p \cdot TAW$$
  donde $p$ es la fracción de agotamiento admisible (típicamente $p = 0.40 - 0.50$ para hortalizas sensibles).

Cuando la humedad del suelo cae por debajo del umbral crítico $H_c$, la planta entra en estrés hídrico, cerrando sus estomas y reduciendo drásticamente su fotosíntesis y rendimiento agronómico.
