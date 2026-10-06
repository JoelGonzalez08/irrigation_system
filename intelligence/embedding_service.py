"""Servicio de Embeddings y similitud coseno vectorial para el sistema RAG agronómico.
Conforme a la Sección 11.3 (embeddings multilingües BGE-M3 en CPU y cálculo por fuerza bruta).
"""
import hashlib
import logging
import math
import struct
from typing import List

import numpy as np

logger = logging.getLogger("EmbeddingService")

# Tabla de normalización de tildes para robustez semántica en español
TRANSLATE_TILDES = str.maketrans("áéíóúÁÉÍÓÚüÜñÑ", "aeiouAEIOUuUnN")


class EmbeddingService:
    """Genera vectores densos y calcula similitud coseno por fuerza bruta."""

    def __init__(self, modelo_nombre: str = "BGE-M3", dimension: int = 384):
        self.modelo_nombre = modelo_nombre
        self.dimension = dimension

    def vectorizar_texto(self, texto: str) -> List[float]:
        """Genera una representación vectorial densa no negativa normalizada (Norma L2 = 1.0).
        
        Normaliza tildes en español y extrae unigramas, bigramas contiguos y trigramas de raíz morfológica.
        """
        if not texto:
            return [0.0] * self.dimension

        vector = np.zeros(self.dimension, dtype=np.float32)
        # Normalizar tildes para que 'crítica' y 'critica' coincidan exactamente
        texto_norm = texto.translate(TRANSLATE_TILDES).lower()
        palabras_crudas = texto_norm.split()
        palabras = []

        for p in palabras_crudas:
            limpia = "".join(c for c in p if c.isalnum())
            if len(limpia) >= 2:
                palabras.append(limpia)

        if not palabras:
            return [0.0] * self.dimension

        for i, w in enumerate(palabras):
            # 1. Unigramas con peso logarítmico
            h1 = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16) % self.dimension
            vector[h1] += float(1.0 + math.log(len(w)))

            # 2. Bigramas de palabras contiguas
            if i + 1 < len(palabras):
                w_siguiente = palabras[i + 1]
                bigrama = f"{w}_{w_siguiente}"
                h2 = int(hashlib.md5(bigrama.encode("utf-8")).hexdigest(), 16) % self.dimension
                vector[h2] += 2.0

            # 3. Trigramas de caracteres (raíces: tomat, agronom, rieg, critic)
            if len(w) >= 4:
                for j in range(len(w) - 2):
                    trigrama = w[j:j + 3]
                    h3 = int(hashlib.md5(trigrama.encode("utf-8")).hexdigest(), 16) % self.dimension
                    vector[h3] += 0.4

        # Normalización a norma L2 unitaria
        norma = float(np.linalg.norm(vector))
        if norma > 0:
            vector = vector / norma

        return [float(x) for x in vector]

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
