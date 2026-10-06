"""Motor de Recuperación Aumentada (RAG) agronómico con búsqueda vectorial y fuerza bruta.
Conforme a la Sección 11.3: fragmentos de 1200 caracteres, solape de 150, umbral 0.35 y top 4 fragmentos.
"""
import glob
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from infrastructure.persistence import RepositorioConocimiento
from .chunking import fragmentar_texto
from .embedding_service import EmbeddingService

logger = logging.getLogger("RAGEngine")


class RAGEngine:
    """Motor de indexación y recuperación vectorial de evidencia agronómica."""

    def __init__(
        self,
        repositorio_conocimiento: RepositorioConocimiento,
        embedding_service: Optional[EmbeddingService] = None,
        top_k: int = 4,
        umbral_similitud: float = 0.35
    ):
        self.repo = repositorio_conocimiento
        self.embeddings = embedding_service or EmbeddingService(modelo_nombre="BGE-M3", dimension=384)
        self.top_k = top_k
        self.umbral_similitud = umbral_similitud

    def indexar_documento(self, titulo: str, url_o_fuente: str, contenido_texto: str) -> bool:
        """Ingesta idempotente: divide en fragmentos, vectoriza y persiste en conocimiento.db."""
        doc_id, modificado = self.repo.guardar_documento_idempotente(titulo, url_o_fuente, contenido_texto)
        if not modificado:
            logger.info(f"[RAG] Documento '{titulo}' ya indexado y sin modificaciones (Idempotente).")
            return False

        # Fragmentar con 1200 caracteres de largo y 150 de solape (Sección 11.3)
        fragmentos = fragmentar_texto(
            texto=contenido_texto,
            max_chars=1200,
            overlap_chars=150,
            meta_base={"titulo": titulo, "fuente": url_o_fuente}
        )

        if not fragmentos:
            return False

        # Guardar fragmentos en lote
        self.repo.guardar_fragmentos_batch(doc_id, fragmentos)

        # Generar y guardar embeddings
        for frag in fragmentos:
            vector = self.embeddings.vectorizar_texto(frag["contenido"])
            self.repo.guardar_embedding(
                fragmento_id=frag["id"],
                modelo=self.embeddings.modelo_nombre,
                vector=vector
            )

        logger.info(f"[RAG] Indexado documento '{titulo}' con {len(fragmentos)} fragmentos y vectores BGE-M3.")
        return True

    def cargar_corpus_predeterminado(self, directorio_base: Optional[str] = None) -> int:
        """Carga automáticamente todos los archivos markdown de la base de conocimiento."""
        if directorio_base is None:
            directorio_base = os.path.join(os.path.dirname(__file__), "knowledge_base")

        archivos = glob.glob(os.path.join(directorio_base, "*.md"))
        documentos_cargados = 0

        for ruta in archivos:
            nombre = os.path.basename(ruta).replace(".md", "").replace("_", " ").title()
            try:
                with open(ruta, "r", encoding="utf-8") as f:
                    contenido = f.read()
                cambio = self.indexar_documento(
                    titulo=f"Manual: {nombre}",
                    url_o_fuente=f"local://knowledge_base/{os.path.basename(ruta)}",
                    contenido_texto=contenido
                )
                if cambio:
                    documentos_cargados += 1
            except Exception as e:
                logger.error(f"Error cargando archivo agronómico {ruta}: {e}")

        return documentos_cargados

    def buscar_conocimiento(
        self,
        query: str,
        top_k: Optional[int] = None,
        umbral_similitud: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """Recupera los fragmentos más relevantes calculando similitud coseno por fuerza bruta (Sección 11.3).
        
        Descarta similitudes inferiores a 0.35 y devuelve hasta top_k (por defecto 4).
        """
        k = top_k or self.top_k
        umbral = umbral_similitud or self.umbral_similitud

        # Vectorizar la consulta
        vector_query = self.embeddings.vectorizar_texto(query)

        # Cargar todos los fragmentos y sus vectores desde SQLite
        sql = """
        SELECT f.id, f.contenido, f.orden, f.meta_json, d.titulo, d.url_o_fuente, e.vector_blob
        FROM fragmento f
        JOIN documento_fuente d ON f.documento_id = d.id
        JOIN embedding e ON e.fragmento_id = f.id;
        """
        conn = self.repo._get_connection()
        try:
            rows = conn.execute(sql).fetchall()
        finally:
            conn.close()

        if not rows:
            return []

        resultados: List[Tuple[float, Dict[str, Any]]] = []

        # Cálculo de similitud coseno por fuerza bruta (apto para cientos o pocos miles de fragmentos)
        for r in rows:
            vector_frag = self.embeddings.blob_a_vector(r["vector_blob"])
            sim = self.embeddings.similitud_coseno(vector_query, vector_frag)

            # Filtrar por umbral mínimo (Sección 11.3: 0.35)
            if sim >= umbral:
                item = {
                    "fragmento_id": r["id"],
                    "contenido": r["contenido"],
                    "titulo": r["titulo"],
                    "fuente": r["url_o_fuente"],
                    "similitud": round(sim, 4)
                }
                resultados.append((sim, item))

        # Ordenar por similitud descendente y recortar a top_k
        resultados.sort(key=lambda x: x[0], reverse=True)
        top_items = [item for _, item in resultados[:k]]
        return top_items

    def recuperar_contexto_formateado(self, query: str) -> Tuple[str, List[str]]:
        """Devuelve el contexto formateado para el prompt y la lista de IDs recuperados para validación determinista."""
        fragmentos = self.buscar_conocimiento(query)
        if not fragmentos:
            return "No se encontró evidencia agronómica suficiente que supere el umbral de similitud (0.35).", []

        partes = []
        ids_recuperados = []
        for i, f in enumerate(fragmentos, start=1):
            ids_recuperados.append(f["fragmento_id"])
            partes.append(
                f"[Fragmento {i} | ID: {f['fragmento_id']} | Fuente: {f['titulo']} | Similitud: {f['similitud']:.2f}]\n"
                f"{f['contenido']}\n"
            )

        contexto_str = "\n".join(partes)
        return contexto_str, ids_recuperados
