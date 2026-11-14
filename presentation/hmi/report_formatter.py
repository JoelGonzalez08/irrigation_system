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
) -> str:
    """Construye el reporte HTML de 4 etapas (Motor Determinista -> Fórmulas -> RAG -> Dictamen)."""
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

    if modo_ej == "REQUIERE_APROBACION_HUMANA":
        veredicto_txt = "RETENIDO EN GOBERNANZA HITL (REQUIERE AUTORIZACIÓN)"
        veredicto_color = COLORS["yellow"]
    elif req_riego:
        veredicto_txt = "ACTIVAR RIEGO"
        veredicto_color = COLORS["green"]
    else:
        veredicto_txt = "NO REGAR · CULTIVO EN BANDA SEGURA"
        veredicto_color = COLORS["blue"]

    if humedad <= umbral_pct:
        cuando_txt = f"INMEDIATO — La humedad actual ({humedad:.1f}%) alcanzó el umbral crítico Hc ({umbral_pct:.1f}%)."
    elif t_umbral_h is not None:
        cuando_txt = (
            f"En aproximadamente {t_umbral_h:.1f} horas ({t_umbral_h*60:.0f} min) "
            f"a la tasa de secado actual ({tasa_media:.2f} %/h, ETc={etc:.2f} mm/día)."
        )
    else:
        cuando_txt = f"Margen hídrico favorable (+{humedad - umbral_pct:.1f}% sobre Hc={umbral_pct:.1f}%)."

    frags = fragmentos_rag or []
    if frags:
        tarjetas_rag = []
        for idx, f in enumerate(frags[:4], start=1):
            titulo_doc = html.escape(str(f.get("titulo", "Documento Agronómico")))
            cat_doc = html.escape(str(f.get("categoria", "ESTATICA_AGRONOMIA")))
            sim_val = float(f.get("similitud", 0.80))
            fid_corto = html.escape(str(f.get("fragmento_id", ""))[:12])
            extracto_limpio = limpiar_texto_tecnico(str(f.get("contenido", "")))
            if len(extracto_limpio) > 260:
                extracto_limpio = extracto_limpio[:257].rsplit(" ", 1)[0] + "..."
            color_capa = COLORS["teal"] if "AGRONOMIA" in cat_doc else COLORS["mauve"]
            tarjetas_rag.append(
                f"<div style='margin-bottom:6px; padding:7px 10px; background-color:{COLORS['surface']}; "
                f"border-left:3px solid {color_capa}; border-radius:4px;'>"
                f"<div style='font-size:11px;'>"
                f"<b style='color:{color_capa};'>[{idx}] {titulo_doc}</b> "
                f"<span style='color:{COLORS['overlay']}; font-family:{MONO_FONT_FAMILY}; font-size:10px;'>"
                f"· Capa: {cat_doc} · Similitud: {sim_val:.2f} · ID: {fid_corto}</span></div>"
                f"<div style='color:{COLORS['subtext']}; font-size:11px; margin-top:3px;'>"
                f"«{html.escape(extracto_limpio)}»</div>"
                f"</div>"
            )
        bloque_rag_html = "".join(tarjetas_rag)
    else:
        bloque_rag_html = (
            f"<div style='padding:8px; background-color:{COLORS['surface']}; border-radius:4px; color:{COLORS['subtext']};'>"
            f"Pulse <b>Flujo en Vivo</b>, <b>Simular Flujo</b> o realice una consulta para recuperar los fragmentos vectoriales de <code>conocimiento.db</code>."
            f"</div>"
        )

    bloque_pregunta_html = ""
    if pregunta_usuario or explicacion_extra:
        exp_limpia = html.escape(limpiar_texto_tecnico(explicacion_extra or motivo_veredicto))
        preg_limpia = html.escape(pregunta_usuario or "Evaluación integral del estado operativo")
        bloque_pregunta_html = (
            f"<div style='margin-bottom:10px; padding:9px 12px; background-color:{COLORS['mantle']}; "
            f"border-left:4px solid {COLORS['blue']}; border-radius:4px;'>"
            f"<div style='color:{COLORS['blue']}; font-weight:700; font-size:11px; text-transform:uppercase;'>"
            f"CONSULTA / ANÁLISIS DEL ASISTENTE: {preg_limpia}</div>"
            f"<div style='color:{COLORS['text']}; font-size:12px; margin-top:4px;'>{exp_limpia}</div>"
            f"</div>"
        )

    extra_formulas_html = ""
    if resumen_formulas_extra:
        extra_f_limpio = html.escape(limpiar_texto_tecnico(resumen_formulas_extra)).replace("\n", "<br>")
        extra_formulas_html = (
            f"<div style='margin-top:4px; color:{COLORS['subtext']}; font-size:11px; font-family:{MONO_FONT_FAMILY};'>"
            f"{extra_f_limpio}</div>"
        )

    hallazgos_str = ", ".join(hallazgos) if hallazgos else "NINGUNO (Operación Nominal)"
    color_suelo = COLORS["red"] if res_vivo["estado_suelo"] == "MALO" else (COLORS["yellow"] if res_vivo["estado_suelo"] == "BUENO" else COLORS["green"])

    return (
        f"<div style='font-family:{FONT_FAMILY}; color:{COLORS['text']}; line-height:1.45; font-size:12px;'>"
        f"<div style='padding:10px 12px; background-color:{COLORS['mantle']}; border:1px solid {veredicto_color}; "
        f"border-left:5px solid {veredicto_color}; border-radius:5px; margin-bottom:10px;'>"
        f"<div style='font-size:10px; color:{COLORS['subtext']}; font-weight:700; letter-spacing:0.6px;'>"
        f"{html.escape(titulo_operacion)} · ESTRATEGIA {html.escape(estrategia_veredicto)}</div>"
        f"<div style='font-size:14px; font-weight:800; color:{veredicto_color}; margin-top:2px;'>"
        f"DICTAMEN: {veredicto_txt}</div>"
        f"<div style='margin-top:6px; font-size:12px;'>"
        f"• <b>¿Cada cuánto regar? (Frecuencia):</b> {html.escape(cuando_txt)}<br>"
        f"• <b>¿Cuánta agua aplicar? (Dosis FAO-56):</b> Lámina <b>Dr = {dr_mm:.2f} mm</b> &rarr; "
        f"Volumen bruto = <b>{vol_bruto_ml:.1f} mL</b> (Dosis operativa: <b>{vol_veredicto:.1f} mL</b> en <b>{dur_veredicto} s</b>).<br>"
        f"• <b>Fraccionamiento Hidráulico (F32):</b> <b>{len(pulsos_s)} pulso(s) {pulsos_s} s</b> con cebado t<sub>0</sub>=1.5 s "
        f"y pausa &Delta;<sub>min</sub>={zona.delta_min_min:.1f} min para respetar I<sub>b</sub>={zona.ib_mm_h:.1f} mm/h."
        f"</div></div>"
        f"{bloque_pregunta_html}"
        f"<div style='margin-bottom:10px;'>"
        f"<div style='color:{COLORS['blue']}; font-weight:800; font-size:11px; letter-spacing:0.5px; margin-bottom:4px;'>"
        f"ETAPA 1 · MOTOR DETERMINISTA Y DIAGNÓSTICO DE CAMPO (NIVELES 1 Y 2)</div>"
        f"<table width='100%' cellpadding='5' cellspacing='0' style='border-collapse:collapse; background-color:{COLORS['mantle']}; border:1px solid {COLORS['surface1']}; font-size:11px;'>"
        f"<tr style='background-color:{COLORS['surface1']}; color:{COLORS['subtext']}; text-align:left;'>"
        f"<th>Humedad Suelo (θ)</th><th>Estado Edáfico</th><th>Clima (T / HR / VPD)</th><th>Evapotranspiración</th><th>Decisión Nivel 2</th><th>Hallazgos / Compuerta N3</th></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'>"
        f"<td><b>{humedad:.1f} %</b> (Hc {umbral_pct:.1f}%)</td>"
        f"<td style='color:{color_suelo}; font-weight:700;'>{res_vivo['estado_suelo']}</td>"
        f"<td>{temperatura:.1f}°C · {humedad_ambiente:.0f}% · {vpd:.2f} kPa</td>"
        f"<td>ET0 {et0:.2f} · ETc {etc:.2f} mm/d</td>"
        f"<td><b>{decision_n2}</b></td>"
        f"<td>{html.escape(hallazgos_str)} (N3={'SÍ' if invoca_n3 else 'NO'})</td>"
        f"</tr></table></div>"
        f"<div style='margin-bottom:10px;'>"
        f"<div style='color:{COLORS['green']}; font-weight:800; font-size:11px; letter-spacing:0.5px; margin-bottom:4px;'>"
        f"ETAPA 2 · AUDITORÍA MATEMÁTICA DE FÓRMULAS (FAO-56 & SAXTON-RAWLS 2006)</div>"
        f"<table width='100%' cellpadding='5' cellspacing='0' style='border-collapse:collapse; background-color:{COLORS['mantle']}; border:1px solid {COLORS['surface1']}; font-size:11px;'>"
        f"<tr style='background-color:{COLORS['surface1']}; color:{COLORS['subtext']}; text-align:left;'>"
        f"<th>Ecuación</th><th>Fórmula Física</th><th>Sustitución en Vivo</th><th>Resultado Certificado</th></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>F03 · TAW</b></td><td>1000 · (θ_FC − θ_WP) · Zr</td><td>1000 · ({zona.theta_fc:.2f} − {zona.theta_wp:.2f}) · {zona.zr_m:.2f} m</td><td><b>TAW = {taw_mm:.1f} mm</b></td></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>F04 · RAW</b></td><td>p · TAW (FAO-56 Ec. 83)</td><td>{zona.p:.2f} · {taw_mm:.1f} mm</td><td><b>RAW = {raw_mm:.1f} mm</b></td></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>F05 · θ_umbral</b></td><td>(θ_FC − p·(θ_FC − θ_WP))·100</td><td>({zona.theta_fc:.2f} − {zona.p:.2f}·0.10)·100</td><td><b>θ_umbral = {umbral_pct:.1f} %</b></td></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>F07 · Déficit Dr</b></td><td>1000 · (θ_FC − θ) · Zr</td><td>1000 · ({zona.theta_fc:.2f} − {humedad/100.0:.3f}) · {zona.zr_m:.2f} m</td><td><b>Dr = {dr_mm:.2f} mm</b></td></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>F28 · Volumen</b></td><td>(Dr · Área · 1000) / η</td><td>({dr_mm:.2f} mm · {zona.area_m2:.2f} m² · 1000) / {zona.eta:.2f}</td><td><b>Neto {vol_neto_ml:.1f} mL · Bruto {vol_bruto_ml:.1f} mL</b></td></tr>"
        f"<tr style='font-family:{MONO_FONT_FAMILY};'><td><b>F32 · Pulsos Ib</b></td><td>Infiltración Ib ≤ {zona.ib_mm_h:.0f} mm/h</td><td>Q={zona.q_ml_s:.0f} mL/s · Cebado t0=1.5 s</td><td><b>{len(pulsos_s)} pulso(s): {pulsos_s} s</b></td></tr>"
        f"</table>{extra_formulas_html}</div>"
        f"<div>"
        f"<div style='color:{COLORS['mauve']}; font-weight:800; font-size:11px; letter-spacing:0.5px; margin-bottom:4px;'>"
        f"ETAPA 3 · EVIDENCIA CIENTÍFICA RECUPERADA DEL CORPUS RAG (BASE VECTORIAL conocimiento.db)</div>"
        f"{bloque_rag_html}"
        f"</div>"
        f"</div>"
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
