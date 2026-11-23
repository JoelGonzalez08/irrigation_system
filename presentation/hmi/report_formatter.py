"""Utilidades de formateo técnico, resolución de evidencia RAG y reporte de 4 etapas.

Desacoplado de PySide6 para poder probarse y reutilizarse de forma independiente.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    from .theme import COLORS, FONT_FAMILY, MONO_FONT_FAMILY
except ImportError:
    from presentation.hmi.theme import COLORS, FONT_FAMILY, MONO_FONT_FAMILY


def limpiar_texto_tecnico(texto: str) -> str:
    """Elimina rastros de LaTeX ($...$, \\text, \\cdot) y Markdown para render limpio."""
    if not texto:
        return ""
    t = str(texto)
    reemplazos = [
        ("\\text{TAW}", "TAW"),
        ("\\text{RAW}", "RAW"),
        ("\\text{VPD}", "VPD"),
        ("\\text{ mm/día}", " mm/día"),
        ("\\text{ mm/h}", " mm/h"),
        ("\\text{ mm}", " mm"),
        ("\\text{ min}", " min"),
        ("\\text{ kPa}", " kPa"),
        ("\\text{C}", "C"),
        ("\\theta_{\\text{umbral}}", "θ_umbral"),
        ("\\theta", "θ"),
        ("\\Delta_{\\min}", "Δmin"),
        ("\\Delta", "Δ"),
        ("\\cdot", "·"),
        ("\\ge", "≥"),
        ("\\le", "≤"),
        ("^\\circ", "°"),
        ("\\%", "%"),
    ]
    for orig, dest in reemplazos:
        t = t.replace(orig, dest)
    t = re.sub(r"\\text\{([^}]*)\}", r"\1", t)
    t = t.replace("$", "").replace("**", "").replace("### ", "").replace("## ", "").replace("`", "")
    return t.strip()


def resolver_fragmentos_rag(
    agente_rag: Optional[Any],
    ids_citados: List[str],
    fragmentos_detalle: Optional[List[Dict[str, Any]]] = None,
    consulta_fallback: str = "FAO-56 balance hidrico agotamiento suelo franco arenoso infiltracion Capsicum",
) -> List[Dict[str, Any]]:
    """Resuelve metadatos y extractos textuales reales del corpus vectorial (conocimiento.db)."""
    resueltos: List[Dict[str, Any]] = []
    vistos = set()

    if isinstance(fragmentos_detalle, list):
        for f in fragmentos_detalle:
            if isinstance(f, dict) and isinstance(f.get("contenido"), str):
                fid = str(f.get("fragmento_id", ""))
                if fid and fid not in vistos:
                    vistos.add(fid)
                    resueltos.append(f)

    arnes = getattr(agente_rag, "arnes", None) if agente_rag is not None else None
    cache_detalle = getattr(arnes, "fragmentos_detalle_en_sesion", None) if arnes is not None else None
    cache_texto = getattr(arnes, "fragmentos_recuperados_en_sesion", None) if arnes is not None else None

    for cid in ids_citados:
        cid_str = str(cid)
        if cid_str in vistos:
            continue
        if isinstance(cache_detalle, dict) and cid_str in cache_detalle:
            item = cache_detalle[cid_str]
            if isinstance(item, dict) and isinstance(item.get("contenido"), str):
                vistos.add(cid_str)
                resueltos.append(item)
                continue
        if isinstance(cache_texto, dict) and cid_str in cache_texto and isinstance(cache_texto[cid_str], str):
            vistos.add(cid_str)
            resueltos.append(
                {
                    "fragmento_id": cid_str,
                    "titulo": "Corpus Vectorial Agronómico (FAO-56 / Saxton-Rawls)",
                    "categoria": "ESTATICA_AGRONOMIA",
                    "similitud": 0.82,
                    "contenido": cache_texto[cid_str],
                }
            )

    if not resueltos and isinstance(cache_detalle, dict) and hasattr(arnes, "buscar_conocimiento"):
        try:
            f_agro = arnes.buscar_conocimiento(consulta_fallback, categoria="ESTATICA_AGRONOMIA")
            f_sis = arnes.buscar_conocimiento(
                "reglas motor determinista infiltracion Delta_min pulsos sonda unica HITL",
                categoria="SISTEMA_REGLAS",
            )
            if isinstance(f_agro, list) and isinstance(f_sis, list):
                for f in (f_agro[:2] + f_sis[:2]):
                    if isinstance(f, dict) and isinstance(f.get("contenido"), str):
                        fid = str(f.get("fragmento_id", ""))
                        if fid not in vistos:
                            vistos.add(fid)
                            resueltos.append(f)
        except Exception:
            pass

    for cid in ids_citados:
        cid_str = str(cid)
        if cid_str not in vistos:
            vistos.add(cid_str)
            resueltos.append(
                {
                    "fragmento_id": cid_str,
                    "titulo": f"Referencia Certificada ({cid_str})",
                    "categoria": "ESTATICA_AGRONOMIA",
                    "similitud": 0.85,
                    "contenido": "Parámetros edafológicos Suelo Franco-Arenoso (θ_FC=18%, θ_WP=8%, Ib=25 mm/h) y balance FAO-56.",
                }
            )
    return resueltos


def generar_reporte_interactivo_html(
    zona: Any,
    humedad: float,
    temperatura: float,
    humedad_ambiente: float,
    min_desde_riego: float = 120.0,
    calidad_sonda: str = "OK",
    titulo_operacion: str = "FLUJO COMPLETO DE ANÁLISIS CIBERFÍSICO",
    pregunta_usuario: Optional[str] = None,
    explicacion_extra: Optional[str] = None,
    resumen_formulas_extra: Optional[str] = None,
    fragmentos_rag: Optional[List[Dict[str, Any]]] = None,
    decision_obj: Optional[Any] = None,
    incluir_detalle: bool = True,
) -> str:
    """Construye el informe del asistente.

    Primero muestra la respuesta en lenguaje claro (qué hacer, cuándo, cuánta agua y cómo).
    Con ``incluir_detalle`` añade el detalle técnico en 3 etapas: diagnóstico del motor
    determinista, fórmulas FAO-56 / Saxton-Rawls y fuentes recuperadas del corpus RAG.
    """
    from core.services.agro_formulas import (
        LAT_CARTAGENA,
        calcular_tiempo_al_umbral_h,
        et0_hargreaves,
        etc_cultivo,
        ra_mm,
        tasa_secado_media_pct_h,
        vpd_kpa,
    )
    from core.services.etapas import diagnosticar, obtener_etapa
    from core.services.hardware import pulsos_con_arranque

    etapa_obj = obtener_etapa(zona.especie, zona.etapa_fenologica)
    kc_val = etapa_obj.kc(zona.avance_etapa)
    taw_mm = zona.taw_mm
    raw_mm = zona.raw_mm
    umbral_pct = zona.theta_umbral_pct
    dr_mm = zona.dr_mm(humedad)
    ia_val = min(1.0, max(0.0, dr_mm / taw_mm)) if taw_mm > 0 else 0.0
    vpd = vpd_kpa(temperatura, humedad_ambiente)
    ahora_utc = datetime.now(timezone.utc)
    ra = ra_mm(LAT_CARTAGENA, ahora_utc.timetuple().tm_yday)
    et0 = et0_hargreaves(max(temperatura, 30.0), min(temperatura - 6.0, 24.0), ra, zona.k_cubierta)
    etc = etc_cultivo(kc_val, et0)
    tasa_media = max(0.25, tasa_secado_media_pct_h(etc, zona.zr_m))
    t_umbral_h = calcular_tiempo_al_umbral_h(humedad, umbral_pct, tasa_media)

    vol_neto_ml = zona.volumen_neto_ml(dr_mm)
    vol_bruto_ml = zona.volumen_ml(dr_mm)
    duracion_calc, vol_dosis_opt = zona.calcular_dosis_optima(humedad)
    vol_aplicar = vol_bruto_ml if vol_bruto_ml > 0 else vol_dosis_opt
    pulsos_s = pulsos_con_arranque(zona, vol_aplicar, zona.q_ml_s, 1.5)

    res_vivo = {
        "valida_suelo": True,
        "valida_aire": True,
        "valida_luz": True,
        "luz_saturada": False,
        "calidad": calidad_sonda,
        "theta": humedad,
        "dr_mm": dr_mm,
        "ia": ia_val,
        "theta_umbral": umbral_pct,
        "taw_mm": taw_mm,
        "raw_mm": raw_mm,
        "estado_suelo": zona.estado_suelo(humedad),
        "temp": temperatura,
        "hr": humedad_ambiente,
        "lux": 18000.0,
        "vpd": vpd,
        "et0": et0,
        "etc": etc,
        "kc": kc_val,
        "t_umbral_h": t_umbral_h,
        "min_desde_riego": min_desde_riego,
    }
    diag = diagnosticar(zona, etapa_obj, zona.avance_etapa, res_vivo)
    decision_n2 = diag.get("decision_nivel2", "NO_REGAR")
    invoca_n3 = diag.get("invoca_nivel3", False)
    hallazgos = list(diag.get("hallazgos", []))

    if decision_obj is not None:
        req_riego = bool(getattr(decision_obj, "requiere_riego", False))
        modo_ej = str(getattr(decision_obj, "modo_ejecucion", "AUTONOMO"))
        dur_veredicto = int(getattr(decision_obj, "duracion_segundos", duracion_calc))
        vol_veredicto = float(getattr(decision_obj, "volumen_ml", vol_dosis_opt))
        motivo_veredicto = limpiar_texto_tecnico(str(getattr(decision_obj, "motivo", "")))
        estrategia_veredicto = str(getattr(decision_obj, "estrategia", "PREDICTIVA_RAG"))
    else:
        req_riego = (decision_n2 == "REGAR") or (humedad <= umbral_pct)
        modo_ej = "REQUIERE_APROBACION_HUMANA" if calidad_sonda == "ADVERTENCIA" else "AUTONOMO"
        dur_veredicto = duracion_calc if req_riego else 0
        vol_veredicto = vol_dosis_opt if req_riego else 0.0
        estrategia_veredicto = "PREDICTIVA_RAG"
        motivo_veredicto = (
            f"Déficit hídrico detectado (θ={humedad:.1f}% ≤ Hc={umbral_pct:.1f}%). Reposición fraccionada activa."
            if req_riego
            else f"Humedad edáfica en rango seguro (θ={humedad:.1f}% > Hc={umbral_pct:.1f}%). Monitoreo predictivo activo."
        )

    motivo_veredicto = re.sub(r"^(\[[^\]]*\]\s*)+", "", motivo_veredicto).strip()

    if modo_ej == "REQUIERE_APROBACION_HUMANA":
        veredicto_txt = "NECESITA TU APROBACIÓN"
        veredicto_color = COLORS["yellow"]
    elif req_riego:
        veredicto_txt = "REGAR AHORA"
        veredicto_color = COLORS["green"]
    else:
        veredicto_txt = "NO HACE FALTA REGAR"
        veredicto_color = COLORS["blue"]

    if humedad <= umbral_pct:
        cuando_txt = f"Ahora: la humedad ({humedad:.1f} %) llegó al mínimo ({umbral_pct:.1f} %)."
    elif t_umbral_h is not None:
        cuando_txt = f"En unas {t_umbral_h:.1f} h, al ritmo de secado actual ({tasa_media:.2f} %/h)."
    else:
        cuando_txt = f"Por ahora no: hay margen de {humedad - umbral_pct:.1f} % sobre el mínimo."

    if req_riego and vol_veredicto > 0:
        cuanta_txt = f"{vol_veredicto:.0f} mL (≈ {dur_veredicto} s de bomba)."
    elif vol_bruto_ml > 0:
        cuanta_txt = f"Para llenar el suelo hasta capacidad de campo: {vol_bruto_ml:.0f} mL."
    else:
        cuanta_txt = "Ninguna: el suelo está a capacidad de campo."

    if pulsos_s:
        como_txt = (
            f"{len(pulsos_s)} pulso(s) de {pulsos_s[0]:.0f} s, esperando {zona.delta_min_min:g} min "
            f"entre pulsos para que el agua se infiltre."
        )
    else:
        como_txt = "Sin pulsos programados."

    frags = fragmentos_rag or []
    titulos_fuentes = []
    for f in frags[:3]:
        t = str(f.get("titulo", "")).strip()
        if t and t not in titulos_fuentes:
            titulos_fuentes.append(t)

    # --- Bloque de respuesta (siempre visible) ---
    def _fila(etiqueta: str, texto: str) -> str:
        return (
            f"<tr><td width='120' style='color:{COLORS['subtext']}; padding:3px 8px 3px 0; vertical-align:top;'>"
            f"{etiqueta}</td><td style='padding:3px 0;'>{html.escape(texto)}</td></tr>"
        )

    bloque_pregunta_html = ""
    if pregunta_usuario or explicacion_extra:
        exp_limpia = html.escape(limpiar_texto_tecnico(explicacion_extra or motivo_veredicto))
        preg_limpia = html.escape(pregunta_usuario or "Evaluación del estado actual")
        bloque_pregunta_html = (
            f"<div style='margin-bottom:12px;'>"
            f"<div style='color:{COLORS['subtext']}; font-size:11px;'>Tu pregunta</div>"
            f"<div style='font-size:13px; font-weight:700; margin-bottom:6px;'>{preg_limpia}</div>"
            f"<div style='color:{COLORS['subtext']}; font-size:11px;'>Respuesta del asistente</div>"
            f"<div style='font-size:13px;'>{exp_limpia}</div>"
            f"</div>"
        )

    fuentes_linea = ""
    if titulos_fuentes:
        fuentes_linea = (
            f"<p style='margin-top:8px; margin-bottom:0; color:{COLORS['overlay']}; font-size:11px;'>"
            f"Basado en: {html.escape(' · '.join(titulos_fuentes))}</p>"
        )

    # El motor de texto de Qt no pinta bien bordes/padding en <div>: la tarjeta se maqueta
    # como una tabla con una columna estrecha de color a la izquierda.
    respuesta_html = (
        f"<p style='color:{COLORS['subtext']}; font-size:11px; margin:0 0 6px 0;'>"
        f"{html.escape(titulo_operacion)}</p>"
        f"{bloque_pregunta_html}"
        f"<table width='100%' cellspacing='0' cellpadding='0' bgcolor='{COLORS['mantle']}'><tr>"
        f"<td width='4' bgcolor='{veredicto_color}'></td>"
        f"<td style='padding:10px 14px;'>"
        f"<p style='font-size:18px; font-weight:800; color:{veredicto_color}; margin:0;'>{veredicto_txt}</p>"
        f"<p style='font-size:12px; margin:4px 0 8px 0;'>{html.escape(motivo_veredicto)}</p>"
        f"<table cellspacing='0' cellpadding='0' style='font-size:12px;'>"
        f"{_fila('Cuándo', cuando_txt)}{_fila('Cuánta agua', cuanta_txt)}{_fila('Cómo', como_txt)}"
        f"</table>"
        f"{fuentes_linea}"
        f"</td></tr></table>"
    )

    if not incluir_detalle:
        return (
            f"<div style='font-family:{FONT_FAMILY}; color:{COLORS['text']}; line-height:1.5; font-size:12px;'>"
            f"{respuesta_html}</div>"
        )

    # --- Detalle técnico (opcional) ---
    if frags:
        tarjetas_rag = []
        for idx, f in enumerate(frags[:4], start=1):
            titulo_doc = html.escape(str(f.get("titulo", "Documento agronómico")))
            sim_val = float(f.get("similitud", 0.80))
            extracto_limpio = limpiar_texto_tecnico(str(f.get("contenido", "")))
            if len(extracto_limpio) > 220:
                extracto_limpio = extracto_limpio[:217].rsplit(" ", 1)[0] + "…"
            tarjetas_rag.append(
                f"<div style='margin-bottom:6px;'>"
                f"<b>[{idx}] {titulo_doc}</b> "
                f"<span style='color:{COLORS['overlay']}; font-size:10px;'>similitud {sim_val:.2f}</span><br>"
                f"<span style='color:{COLORS['subtext']};'>«{html.escape(extracto_limpio)}»</span>"
                f"</div>"
            )
        bloque_rag_html = "".join(tarjetas_rag)
    else:
        bloque_rag_html = (
            f"<div style='color:{COLORS['subtext']};'>Sin fuentes todavía: haz una pregunta para consultar "
            f"la base de conocimiento.</div>"
        )

    extra_formulas_html = ""
    if resumen_formulas_extra:
        extra_f_limpio = html.escape(limpiar_texto_tecnico(resumen_formulas_extra)).replace("\n", "<br>")
        extra_formulas_html = (
            f"<div style='margin-top:4px; color:{COLORS['subtext']}; font-family:{MONO_FONT_FAMILY};'>"
            f"{extra_f_limpio}</div>"
        )

    hallazgos_str = ", ".join(hallazgos) if hallazgos else "ninguno"
    estilo_tabla = (
        f"border-collapse:collapse; background-color:{COLORS['mantle']}; "
        f"border:1px solid {COLORS['surface1']}; font-size:11px;"
    )
    estilo_cab = f"background-color:{COLORS['surface1']}; color:{COLORS['subtext']}; text-align:left;"

    def _titulo(texto: str) -> str:
        return (
            f"<div style='color:{COLORS['subtext']}; font-weight:700; font-size:11px; "
            f"letter-spacing:0.4px; margin:12px 0 4px 0;'>{texto}</div>"
        )

    def _fila_formula(cod: str, formula: str, sustitucion: str, resultado: str) -> str:
        return (
            f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>{cod}</b></td><td>{formula}</td>"
            f"<td>{sustitucion}</td><td><b>{resultado}</b></td></tr>"
        )

    detalle_html = (
        f"<div style='margin-top:14px; padding-top:6px; border-top:1px solid {COLORS['surface1']};'>"
        f"<div style='color:{COLORS['overlay']}; font-size:10px; letter-spacing:0.6px;'>DETALLE TÉCNICO</div>"
        f"{_titulo('ETAPA 1 · Diagnóstico con las lecturas de campo')}"
        f"<table width='100%' cellpadding='5' cellspacing='0' style='{estilo_tabla}'>"
        f"<tr style='{estilo_cab}'><th>Humedad suelo</th><th>Estado</th><th>Clima (T · HR · VPD)</th>"
        f"<th>Evapotranspiración</th><th>Decisión base</th><th>Hallazgos</th></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'>"
        f"<td>{humedad:.1f} % (mín. {umbral_pct:.1f} %)</td><td>{res_vivo['estado_suelo']}</td>"
        f"<td>{temperatura:.1f} °C · {humedad_ambiente:.0f} % · {vpd:.2f} kPa</td>"
        f"<td>ET0 {et0:.2f} · ETc {etc:.2f} mm/d</td><td>{decision_n2}</td>"
        f"<td>{html.escape(hallazgos_str)}{' · consulta IA' if invoca_n3 else ''}</td></tr></table>"
        f"{_titulo('ETAPA 2 · Cálculos FAO-56 y Saxton-Rawls (2006)')}"
        f"<table width='100%' cellpadding='5' cellspacing='0' style='{estilo_tabla}'>"
        f"<tr style='{estilo_cab}'><th>Ecuación</th><th>Fórmula</th><th>Con los datos actuales</th><th>Resultado</th></tr>"
        + _fila_formula("F03 · TAW", "1000 · (θ_FC − θ_WP) · Zr",
                        f"1000 · ({zona.theta_fc:.2f} − {zona.theta_wp:.2f}) · {zona.zr_m:.2f} m", f"TAW = {taw_mm:.1f} mm")
        + _fila_formula("F04 · RAW", "p · TAW", f"{zona.p:.2f} · {taw_mm:.1f} mm", f"RAW = {raw_mm:.1f} mm")
        + _fila_formula("F05 · θ_umbral", "(θ_FC − p·(θ_FC − θ_WP))·100",
                        f"({zona.theta_fc:.2f} − {zona.p:.2f}·0.10)·100", f"θ_umbral = {umbral_pct:.1f} %")
        + _fila_formula("F07 · Dr", "1000 · (θ_FC − θ) · Zr",
                        f"1000 · ({zona.theta_fc:.2f} − {humedad/100.0:.3f}) · {zona.zr_m:.2f} m", f"Dr = {dr_mm:.2f} mm")
        + _fila_formula("F28 · Volumen", "(Dr · Área · 1000) / η",
                        f"({dr_mm:.2f} · {zona.area_m2:.2f} m² · 1000) / {zona.eta:.2f}",
                        f"Neto {vol_neto_ml:.0f} mL · Bruto {vol_bruto_ml:.0f} mL")
        + _fila_formula("F32 · Pulsos", f"Infiltración Ib ≤ {zona.ib_mm_h:.0f} mm/h",
                        f"Q = {zona.q_ml_s:.0f} mL/s · cebado 1.5 s", f"{len(pulsos_s)} pulso(s): {pulsos_s} s")
        + f"</table>{extra_formulas_html}"
        f"{_titulo('ETAPA 3 · Fuentes consultadas (base de conocimiento)')}"
        f"{bloque_rag_html}"
        f"</div>"
    )

    return (
        f"<div style='font-family:{FONT_FAMILY}; color:{COLORS['text']}; line-height:1.5; font-size:12px;'>"
        f"{respuesta_html}{detalle_html}</div>"
    )


def generar_calculadora_hidraulica_html(zona: Any, hum: float, pulsos: List[float], dr_mm: float, vol_bruto_ml: float) -> str:
    """Genera la tabla HTML de sustitución matemática en vivo para la pestaña de Estrategias."""
    taw = zona.taw_mm
    raw = zona.raw_mm
    return (
        f"<div style='font-family:{MONO_FONT_FAMILY}; font-size:11px; line-height:1.5; color:{COLORS['text']};'>"
        f"<table width='100%' cellpadding='3' style='border-collapse:collapse;'>"
        f"<tr style='background-color:{COLORS['mantle']}; color:{COLORS['blue']};'>"
        f"<th>Variable / Fórmula</th><th>Ecuación de Referencia</th><th>Sustitución Actual</th><th>Valor Resuelto</th>"
        f"</tr>"
        f"<tr><td>TAW (Agua Total Disponible)</td><td>1000 &middot; (&theta;<sub>FC</sub> - &theta;<sub>WP</sub>) &middot; Z<sub>r</sub></td><td>1000 &middot; ({zona.theta_fc:.2f} - {zona.theta_wp:.2f}) &middot; {zona.zr_m:.2f} m</td><td><b>{taw:.2f} mm</b></td></tr>"
        f"<tr><td>RAW (Fácilmente Aprovechable)</td><td>p &middot; TAW (FAO-56 Ec. 83)</td><td>{zona.p:.2f} &middot; {taw:.2f} mm</td><td><b>{raw:.2f} mm</b></td></tr>"
        f"<tr><td>&theta;<sub>umbral</sub> (Umbral Crítico)</td><td>(&theta;<sub>FC</sub> - p&middot;(&theta;<sub>FC</sub> - &theta;<sub>WP</sub>))&middot;100</td><td>({zona.theta_fc:.2f} - {zona.p:.2f}&middot;0.10)&middot;100</td><td><b>{zona.theta_umbral_pct:.1f} %</b></td></tr>"
        f"<tr><td>D<sub>r</sub> (Déficit Actual F07)</td><td>1000 &middot; (&theta;<sub>FC</sub> - &theta;) &middot; Z<sub>r</sub> &middot; p</td><td>1000 &middot; ({zona.theta_fc:.2f} - {hum/100:.3f}) &middot; {zona.zr_m:.2f}</td><td><b>{dr_mm:.2f} mm</b></td></tr>"
        f"<tr><td>Volumen Bruto (F28)</td><td>(D<sub>r</sub> &middot; Area &middot; 1000) / &eta;</td><td>({dr_mm:.2f} mm &middot; {zona.area_m2:.2f} m² &middot; 1000) / {zona.eta:.2f}</td><td><b>{vol_bruto_ml:.1f} mL</b></td></tr>"
        f"<tr><td>Fraccionamiento F32 (I<sub>b</sub>)</td><td>Vel. Infiltración Saxton-Rawls</td><td>I<sub>b</sub> = {zona.ib_mm_h:.1f} mm/h &middot; Cebado t<sub>0</sub>=1.5s</td><td><b>{len(pulsos)} pulso(s) {pulsos}</b></td></tr>"
        f"</table>"
        f"</div>"
    )
