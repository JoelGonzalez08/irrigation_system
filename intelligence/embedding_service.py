"""Servicio Híbrido de Embeddings de Baja Latencia para el sistema RAG Agéntico.

Combina:
1. Vectorización morfológica ultrarrápida en CPU (< 1 ms, unigramas, bigramas y trigramas L2) con caché en RAM.
2. Acople opcional con Google Gemini Neural Embeddings (`text-embedding-004`, `batchEmbedContents`) con
   Circuit Breaker automático (timeout 1.2s) para no sacrificar jamás la latencia ni bloquear el lazo de control.
"""
import hashlib
import logging
import math
import os
import struct
from typing import Dict, List, Optional, Tuple

import numpy as np
import requests

from config import settings

logger = logging.getLogger("EmbeddingService")

# Tabla de normalización de tildes para robustez semántica en español
TRANSLATE_TILDES = str.maketrans("áéíóúÁÉÍÓÚüÜñÑ", "aeiouAEIOUuUnN")


class EmbeddingService:
    """Genera vectores densos normalizados (L2 = 1.0) con caché en memoria y acople Gemini de baja latencia."""

    # Caché global en RAM por proceso: evita recalcular o pedir por red textos ya vectorizados (latencia ~0.05 ms)
    _MEM_CACHE: Dict[Tuple[int, str, bool], List[float]] = {}
    _CIRCUIT_BREAKER_OPEN: bool = False

    GEMINI_EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004"

    def __init__(
        self,
        modelo_nombre: str = "BGE-M3",
        dimension: int = 384,
        usar_api_gemini: Optional[bool] = None,
        api_key: Optional[str] = None,
        timeout_seconds: float = 1.2,
    ):
        self.modelo_nombre = modelo_nombre
        self.dimension = dimension
        self.timeout_seconds = timeout_seconds
        self.api_key = (
            api_key
            or getattr(settings, "GEMINI_API_KEY", None)
            or getattr(settings, "LLM_API_KEY", None)
            or os.environ.get("GEMINI_API_KEY")
        )
        # Por defecto prioriza latencia cero (< 1 ms); puede activarse explícitamente con EMBEDDING_USE_GEMINI_API=True
        if usar_api_gemini is None:
            env_flag = os.environ.get("EMBEDDING_USE_GEMINI_API", "false").lower() in ("1", "true", "yes")
            self.usar_api_gemini = bool(env_flag and self.api_key)
        else:
            self.usar_api_gemini = bool(usar_api_gemini and self.api_key)

    def _vectorizar_local_morfologico(self, texto: str) -> np.ndarray:
        """Vectorizador léxico-morfológico determinista en CPU (< 1 ms)."""
        vector = np.zeros(self.dimension, dtype=np.float32)
        texto_norm = texto.translate(TRANSLATE_TILDES).lower()
        palabras_crudas = texto_norm.split()
        palabras = [
            "".join(c for c in p if c.isalnum())
            for p in palabras_crudas
        ]
        palabras = [p for p in palabras if len(p) >= 2]

        if not palabras:
            return vector

        for i, w in enumerate(palabras):
            # 1. Unigramas con peso logarítmico
            h1 = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16) % self.dimension
            vector[h1] += float(1.0 + math.log(len(w)))

            # 2. Bigramas de palabras contiguas
            if i + 1 < len(palabras):
                bigrama = f"{w}_{palabras[i + 1]}"
                h2 = int(hashlib.md5(bigrama.encode("utf-8")).hexdigest(), 16) % self.dimension
                vector[h2] += 2.0

            # 3. Trigramas de caracteres (raíces morfológicas)
            if len(w) >= 4:
                for j in range(len(w) - 2):
                    trigrama = w[j:j + 3]
                    h3 = int(hashlib.md5(trigrama.encode("utf-8")).hexdigest(), 16) % self.dimension
                    vector[h3] += 0.4

        norma = float(np.linalg.norm(vector))
        if norma > 0:
            vector = vector / norma
        return vector

    def _solicitar_embedding_gemini_remoto(self, textos: List[str]) -> Optional[List[np.ndarray]]:
        """Invoca batchEmbedContents de Google Gemini (text-embedding-004) con Circuit Breaker de 1.2s."""
        if not self.usar_api_gemini or not self.api_key or EmbeddingService._CIRCUIT_BREAKER_OPEN:
            return None

        url = f"{self.GEMINI_EMBED_URL}:batchEmbedContents?key={self.api_key}"
        requests_payload = [
            {
                "model": "models/text-embedding-004",
                "content": {"parts": [{"text": t[:2000]}]},
                "outputDimensionality": self.dimension,
            }
            for t in textos
        ]
        try:
            resp = requests.post(
                url,
                json={"requests": requests_payload},
                timeout=self.timeout_seconds,
            )
            if resp.status_code != 200:
                EmbeddingService._CIRCUIT_BREAKER_OPEN = True
                return None

            data = resp.json()
            embeddings_raw = data.get("embeddings", [])
            if len(embeddings_raw) != len(textos):
                return None

            vectores_np: List[np.ndarray] = []
            for item in embeddings_raw:
                vals = item.get("values", [])
                arr = np.array(vals[: self.dimension], dtype=np.float32)
                if len(arr) < self.dimension:
                    arr = np.pad(arr, (0, self.dimension - len(arr)))
                norma = float(np.linalg.norm(arr))
                if norma > 0:
                    arr = arr / norma
                vectores_np.append(arr)
            return vectores_np
        except Exception as e:
            logger.debug(f"[EmbeddingService] Circuit Breaker activado hacia modo instantáneo local ({e}).")
            EmbeddingService._CIRCUIT_BREAKER_OPEN = True
            return None

    def vectorizar_texto(self, texto: str) -> List[float]:
        """Genera una representación vectorial densa normalizada (Norma L2 = 1.0) con caché en RAM."""
        if not texto:
            return [0.0] * self.dimension

        cache_key = (self.dimension, texto, self.usar_api_gemini)
        cached = EmbeddingService._MEM_CACHE.get(cache_key)
        if cached is not None:
            return cached

        v_local = self._vectorizar_local_morfologico(texto)
        v_remoto_list = self._solicitar_embedding_gemini_remoto([texto])
        if v_remoto_list and len(v_remoto_list) == 1:
            # Fusión híbrida normalizada: combina semántica neuronal con anclaje léxico
            v_hibrido = (0.65 * v_remoto_list[0]) + (0.35 * v_local)
            norma = float(np.linalg.norm(v_hibrido))
            if norma > 0:
                v_hibrido = v_hibrido / norma
            resultado = [float(x) for x in v_hibrido]
        else:
            resultado = [float(x) for x in v_local]

        EmbeddingService._MEM_CACHE[cache_key] = resultado
        return resultado

    def vectorizar_lote(self, textos: List[str]) -> List[List[float]]:
        """Vectoriza una lista de fragmentos en lote aprovechando caché en RAM y batching."""
        if not textos:
            return []

        resultados: List[Optional[List[float]]] = [None] * len(textos)
        indices_pendientes: List[int] = []
        textos_pendientes: List[str] = []

        for idx, t in enumerate(textos):
            if not t:
                resultados[idx] = [0.0] * self.dimension
                continue
            cache_key = (self.dimension, t, self.usar_api_gemini)
            cached = EmbeddingService._MEM_CACHE.get(cache_key)
            if cached is not None:
                resultados[idx] = cached
            else:
                indices_pendientes.append(idx)
                textos_pendientes.append(t)

        if not indices_pendientes:
            return [r for r in resultados if r is not None]

        remotos = self._solicitar_embedding_gemini_remoto(textos_pendientes)
        for pos, idx_real in enumerate(indices_pendientes):
            texto_actual = textos_pendientes[pos]
            v_local = self._vectorizar_local_morfologico(texto_actual)
            if remotos and pos < len(remotos):
                v_hib = (0.65 * remotos[pos]) + (0.35 * v_local)
                norma = float(np.linalg.norm(v_hib))
                if norma > 0:
                    v_hib = v_hib / norma
                vec_final = [float(x) for x in v_hib]
            else:
                vec_final = [float(x) for x in v_local]

            cache_key = (self.dimension, texto_actual, self.usar_api_gemini)
            EmbeddingService._MEM_CACHE[cache_key] = vec_final
            resultados[idx_real] = vec_final

        return [r if r is not None else [0.0] * self.dimension for r in resultados]

    @staticmethod
    def vector_a_blob(vector: List[float]) -> bytes:
        """Serializa una lista de floats a un BLOB binario compacto."""
        return struct.pack(f"{len(vector)}f", *vector)

    @staticmethod
    def blob_a_vector(blob: bytes) -> List[float]:
        """Deserializa un BLOB binario a una lista de floats."""
        n_floats = len(blob) // 4
        return list(struct.unpack(f"{n_floats}f", blob))

    @staticmethod
    def similitud_coseno(v1: List[float], v2: List[float]) -> float:
        """Calcula la similitud coseno entre dos vectores densos: (v1 . v2) / (||v1|| * ||v2||)."""
        if not v1 or not v2 or len(v1) != len(v2):
            return 0.0

        dot_product = sum(a * b for a, b in zip(v1, v2))
        norm_v1 = math.sqrt(sum(a * a for a in v1))
        norm_v2 = math.sqrt(sum(b * b for b in v2))

        if norm_v1 == 0 or norm_v2 == 0:
            return 0.0

        sim = dot_product / (norm_v1 * norm_v2)
        return float(max(-1.0, min(1.0, sim)))
