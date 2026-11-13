"""Motor de Recuperación Aumentada (RAG) agronómico con arquitectura desacoplada de 3 capas.

Soporta:
- Capa 1 (Estática - Agronomía): Manuales FAO-56, tablas USDA Saxton & Rawls (2006) y literatura de especies (.md y .pdf).
- Capa 2 (Sistema - Reglas del Motor y Hardware): Fórmulas F01-F34, variables D1-D20, etapas fenológicas y mitigaciones físicas.
- Adaptadores desacoplados `IVectorStore` (SQLite local por defecto / Supabase pgvector) e `IObjectStore` (Local / MinIO).
- Conforme a la Sección 11.3: fragmentos de 1200 caracteres, solape de 150, umbral 0.35 y top 4 fragmentos.
"""
import glob
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from infrastructure.persistence import RepositorioConocimiento
from .chunking import fragmentar_texto
from .embedding_service import EmbeddingService
from .ingestion.pdf_loader import PDFIngestionPipeline
from .storage_adapters import (
    IObjectStore,
    IVectorStore,
    LocalFileSystemStore,
    SQLiteVectorStore,
    crear_adaptadores_almacenamiento,
)

logger = logging.getLogger("RAGEngine")


def _inferir_categoria_documento(nombre_archivo: str) -> str:
    """Clasifica automáticamente un archivo Markdown en Capa 1 (Agronomía) o Capa 2 (Sistema/Hardware)."""
    nombre_lower = nombre_archivo.lower()
    if any(k in nombre_lower for k in ("reglas_motor", "fichas_sensores", "calibracion", "hardware", "sistema")):
        return "SISTEMA_REGLAS"
    return "ESTATICA_AGRONOMIA"


class RAGEngine:
    """Motor de indexación y recuperación vectorial de evidencia agronómica y reglas del sistema."""

    def __init__(
        self,
        repositorio_conocimiento: RepositorioConocimiento,
        embedding_service: Optional[EmbeddingService] = None,
        top_k: int = 4,
        umbral_similitud: float = 0.35,
        vector_store: Optional[IVectorStore] = None,
        object_store: Optional[IObjectStore] = None,
    ):
        self.repo = repositorio_conocimiento
        self.embeddings = embedding_service or EmbeddingService(modelo_nombre="BGE-M3", dimension=384)
        self.top_k = top_k
        self.umbral_similitud = umbral_similitud

        if vector_store is not None and object_store is not None:
            self.vector_store = vector_store
            self.object_store = object_store
        else:
            vs_default, os_default = crear_adaptadores_almacenamiento(
                repositorio_conocimiento=self.repo,
                embedding_service=self.embeddings,
            )
            self.vector_store = vector_store or vs_default
            self.object_store = object_store or os_default

        self.pdf_pipeline = PDFIngestionPipeline(object_store=self.object_store)

    def indexar_documento(
        self,
        titulo: str,
        url_o_fuente: str,
        contenido_texto: str,
        categoria: str = "ESTATICA_AGRONOMIA",
        meta_extra: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Ingesta idempotente: divide en fragmentos, vectoriza y persiste en el Vector Store activo."""
        meta_base: Dict[str, Any] = {
            "titulo": titulo,
            "fuente": url_o_fuente,
            "categoria": categoria,
        }
        if meta_extra:
            meta_base.update(meta_extra)

        fragmentos = fragmentar_texto(
            texto=contenido_texto,
            max_chars=1200,
            overlap_chars=150,
            meta_base=meta_base,
        )
        if not fragmentos:
            return False

        vectores = self.embeddings.vectorizar_lote([frag["contenido"] for frag in fragmentos])
        modificado = self.vector_store.indexar_fragmentos(
            titulo=titulo,
            url_o_fuente=url_o_fuente,
            contenido_texto=contenido_texto,
            fragmentos=fragmentos,
            vectores=vectores,
        )
        if modificado:
            logger.info(
                f"[RAG] Indexado documento '{titulo}' [{categoria}] con {len(fragmentos)} fragmentos BGE-M3."
            )
        else:
            logger.info(f"[RAG] Documento '{titulo}' ya indexado y sin modificaciones (Idempotente).")
        return modificado

    def indexar_pdfs_manuales(self, directorio_pdfs: Optional[str] = None) -> int:
        """Ingesta automática de todos los manuales .pdf depositados en `data/manuales_pdf/` o MinIO."""
        pipeline = (
            PDFIngestionPipeline(LocalFileSystemStore(directorio_pdfs))
            if directorio_pdfs
            else self.pdf_pipeline
        )
        cargados = 0
        rutas_pdf = pipeline.object_store.listar_documentos(extension=".pdf")
        for ruta_pdf in rutas_pdf:
            nombre = os.path.basename(ruta_pdf)
            uri_origen = f"pdf://manuales_pdf/{nombre}"

            # Comprobar si ya existe el documento indexado en el vector store para no re-parsear
            conn = self.repo._get_connection()
            try:
                row = conn.execute(
                    "SELECT id FROM documento_fuente WHERE url_o_fuente = ?;", (uri_origen,)
                ).fetchone()
            finally:
                conn.close()

            if row:
                continue

            raw = pipeline.object_store.obtener_bytes(ruta_pdf)
            if not raw:
                continue

            doc_pdf = pipeline.extraer_desde_bytes(
                raw_bytes=raw,
                nombre_archivo=nombre,
                uri_origen=uri_origen,
                categoria="ESTATICA_AGRONOMIA",
            )
            fragmentos = pipeline.fragmentar_documento_pdf(doc_pdf, max_chars=1200, overlap_chars=150)
            if not fragmentos:
                continue
            vectores = self.embeddings.vectorizar_lote([f["contenido"] for f in fragmentos])
            modificado = self.vector_store.indexar_fragmentos(
                titulo=doc_pdf.titulo,
                url_o_fuente=doc_pdf.uri_origen,
                contenido_texto=doc_pdf.texto_completo_integrado,
                fragmentos=fragmentos,
                vectores=vectores,
            )
            if modificado:
                cargados += 1
        return cargados

    def cargar_corpus_predeterminado(
        self,
        directorio_base: Optional[str] = None,
        incluir_pdfs: bool = True,
    ) -> int:
        """Carga automáticamente todos los archivos Markdown de `knowledge_base/` y PDFs de `data/manuales_pdf/`."""
        if directorio_base is None:
            directorio_base = os.path.join(os.path.dirname(__file__), "knowledge_base")

        archivos = sorted(glob.glob(os.path.join(directorio_base, "*.md")))
        documentos_cargados = 0

        for ruta in archivos:
            nombre_archivo = os.path.basename(ruta)
            nombre = nombre_archivo.replace(".md", "").replace("_", " ").title()
            categoria = _inferir_categoria_documento(nombre_archivo)
            try:
                with open(ruta, "r", encoding="utf-8") as f:
                    contenido = f.read()
                cambio = self.indexar_documento(
                    titulo=f"Manual: {nombre}",
                    url_o_fuente=f"local://knowledge_base/{nombre_archivo}",
                    contenido_texto=contenido,
                    categoria=categoria,
                    meta_extra={"documento": nombre_archivo},
                )
                if cambio:
                    documentos_cargados += 1
            except Exception as e:
                logger.error(f"Error cargando archivo agronómico {ruta}: {e}")

        if incluir_pdfs:
            try:
                documentos_cargados += self.indexar_pdfs_manuales()
            except Exception as e:
                logger.warning(f"[RAG] Error no crítico al escanear manuales PDF: {e}")

        return documentos_cargados

    def buscar_conocimiento(
        self,
        query: str,
        top_k: Optional[int] = None,
        umbral_similitud: Optional[float] = None,
        categoria: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Recupera los fragmentos más relevantes calculando similitud coseno (Sección 11.3).

        Descarta similitudes inferiores a `umbral_similitud` (0.35 por defecto) y devuelve hasta `top_k` (4).
        Permite filtrar opcionalmente por `categoria` (`ESTATICA_AGRONOMIA` o `SISTEMA_REGLAS`).
        """
        k = top_k or self.top_k
        umbral = umbral_similitud if umbral_similitud is not None else self.umbral_similitud
        vector_query = self.embeddings.vectorizar_texto(query)
        return self.vector_store.buscar_similares(
            vector_query=vector_query,
            top_k=k,
            umbral_similitud=umbral,
            filtro_categoria=categoria,
        )

    def recuperar_contexto_formateado(
        self,
        query: str,
        categoria: Optional[str] = None,
    ) -> Tuple[str, List[str]]:
        """Devuelve el contexto formateado para el prompt y la lista de IDs recuperados para validación determinista."""
        fragmentos = self.buscar_conocimiento(query, categoria=categoria)
        if not fragmentos:
            return "No se encontró evidencia agronómica suficiente que supere el umbral de similitud (0.35).", []

        partes = []
        ids_recuperados = []
        for i, f in enumerate(fragmentos, start=1):
            ids_recuperados.append(f["fragmento_id"])
            cat = f.get("categoria", "ESTATICA_AGRONOMIA")
            partes.append(
                f"[Fragmento {i} | ID: {f['fragmento_id']} | Capa: {cat} | Fuente: {f['titulo']} | Similitud: {f['similitud']:.2f}]\n"
                f"{f['contenido']}\n"
            )

        contexto_str = "\n".join(partes)
        return contexto_str, ids_recuperados
