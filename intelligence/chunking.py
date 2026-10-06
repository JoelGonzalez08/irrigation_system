"""Algoritmo de fragmentación de texto (Chunking) para el sistema RAG agronómico.
Conforme a la Sección 11.3: fragmentos de hasta 1200 caracteres con solape de 150 para no cortar ideas.
"""
from typing import Any, Dict, List
from uuid import uuid4


def fragmentar_texto(
    texto: str,
    max_chars: int = 1200,
    overlap_chars: int = 150,
    meta_base: Dict[str, Any] = None
) -> List[Dict[str, Any]]:
    """Divide un documento de texto en fragmentos con longitud máxima y solape definido.
    
    Retorna una lista de diccionarios con: id, contenido, orden, meta.
    """
    if not texto or not texto.strip():
        return []

    texto_limpio = texto.strip()
    fragmentos: List[Dict[str, Any]] = []
    inicio = 0
    total_len = len(texto_limpio)
    orden = 0

    while inicio < total_len:
        fin = inicio + max_chars

        if fin >= total_len:
            contenido_chunk = texto_limpio[inicio:total_len].strip()
            if contenido_chunk:
                fragmentos.append({
                    "id": str(uuid4()),
                    "contenido": contenido_chunk,
                    "orden": orden,
                    "meta": meta_base or {}
                })
            break

        # Intentar no cortar a mitad de una palabra buscando el último salto de línea o espacio
        corte = texto_limpio.rfind("\n\n", inicio, fin)
        if corte == -1 or corte <= inicio:
            corte = texto_limpio.rfind(". ", inicio, fin)
        if corte == -1 or corte <= inicio:
            corte = texto_limpio.rfind(" ", inicio, fin)
        if corte == -1 or corte <= inicio:
            corte = fin

        contenido_chunk = texto_limpio[inicio:corte].strip()
        if contenido_chunk:
            fragmentos.append({
                "id": str(uuid4()),
                "contenido": contenido_chunk,
                "orden": orden,
                "meta": meta_base or {}
            })
            orden += 1

        # Avanzar aplicando el solape de 150 caracteres
        inicio = max(inicio + 1, corte - overlap_chars)

    return fragmentos
