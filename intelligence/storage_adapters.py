"""Adaptadores desacoplados de Almacenamiento Vectorial (IVectorStore) y de Objetos (IObjectStore).

Implementa el patrón GoF Adapter / Repository para permitir que el RAG Agéntico de Nivel 3 opere:
1. En Modo Local (por defecto): SQLite (`conocimiento.db`) con vectores BGE-M3 + Sistema de Archivos Local.
2. En Modo Cloud (configurable vía `.env`): Supabase (`pgvector` vía REST/RPC) + MinIO (S3-compatible) con
   fallback transparente y automático al modo local si no hay conectividad o credenciales.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple
import requests

from config import settings
from infrastructure.persistence import RepositorioConocimiento
from .embedding_service import EmbeddingService

logger = logging.getLogger("StorageAdapters")


# =============================================================================
# 1. INTERFAZ Y ADAPTADORES DE BASE DE DATOS VECTORIAL (IVectorStore)
# =============================================================================
class IVectorStore(ABC):
    """Contrato abstracto para indexación y recuperación semántica de las 3 capas del RAG."""

    @abstractmethod
    def documento_existe_sin_cambios(self, titulo: str, url_o_fuente: str, contenido_texto: str) -> Tuple[str, bool]:
        """Verifica idempotencia por hash SHA-256. Retorna (doc_id, fue_modificado)."""

    @abstractmethod
    def guardar_fragmentos_y_vectores(
        self,
        doc_id: str,
        fragmentos: List[Dict[str, Any]],
        vectores: List[Any],
        modelo_nombre: str
    ) -> None:
        """Persiste en lote los fragmentos de texto y sus respectivos embeddings vectoriales."""

    @abstractmethod
    def buscar_similitud(
        self,
        vector_query: Any,
        top_k: int = 4,
        umbral_similitud: float = 0.35,
        categoria: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Recupera los top_k fragmentos cuya similitud coseno supere el umbral indicado."""

    def indexar_fragmentos(
        self,
        titulo: str,
        url_o_fuente: str,
        contenido_texto: str,
        fragmentos: List[Dict[str, Any]],
        vectores: List[Any],
        modelo_nombre: str = "BGE-M3",
    ) -> bool:
        """Verifica idempotencia y persiste fragmentos + vectores si hubo cambios."""
        doc_id, modificado = self.documento_existe_sin_cambios(titulo, url_o_fuente, contenido_texto)
        if not modificado:
            return False
        self.guardar_fragmentos_y_vectores(doc_id, fragmentos, vectores, modelo_nombre)
        return True

    def buscar_similares(
        self,
        vector_query: Any,
        top_k: int = 4,
        umbral_similitud: float = 0.35,
        filtro_categoria: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Alias compatible que delega en `buscar_similitud`."""
        return self.buscar_similitud(
            vector_query=vector_query,
            top_k=top_k,
            umbral_similitud=umbral_similitud,
            categoria=filtro_categoria,
        )


class SQLiteVectorStore(IVectorStore):
    """Implementación local embebida sobre SQLite (`conocimiento.db`) con cálculo vectorial BGE-M3."""

    def __init__(
        self,
        repositorio_conocimiento: RepositorioConocimiento,
        embedding_service: EmbeddingService
    ):
        self.repo = repositorio_conocimiento
        self.embeddings = embedding_service

    def documento_existe_sin_cambios(self, titulo: str, url_o_fuente: str, contenido_texto: str) -> Tuple[str, bool]:
        return self.repo.guardar_documento_idempotente(titulo, url_o_fuente, contenido_texto)

    def guardar_fragmentos_y_vectores(
        self,
        doc_id: str,
        fragmentos: List[Dict[str, Any]],
        vectores: List[Any],
        modelo_nombre: str
    ) -> None:
        self.repo.guardar_fragmentos_batch(doc_id, fragmentos)
        self.repo.guardar_embeddings_batch(fragmentos, vectores, modelo_nombre)

    def buscar_similitud(
        self,
        vector_query: Any,
        top_k: int = 4,
        umbral_similitud: float = 0.35,
        categoria: Optional[str] = None
    ) -> List[Dict[str, Any]]:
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
        for r in rows:
            meta: Dict[str, Any] = {}
            if r["meta_json"]:
                try:
                    meta = json.loads(r["meta_json"])
                except Exception:
                    meta = {}

            if categoria and meta.get("categoria") and meta.get("categoria") != categoria:
                continue

            vector_frag = self.embeddings.blob_a_vector(r["vector_blob"])
            sim = self.embeddings.similitud_coseno(vector_query, vector_frag)
            if sim >= umbral_similitud:
                resultados.append((
                    sim,
                    {
                        "fragmento_id": r["id"],
                        "contenido": r["contenido"],
                        "titulo": r["titulo"],
                        "fuente": r["url_o_fuente"],
                        "similitud": round(sim, 4),
                        "categoria": meta.get("categoria", "GENERAL"),
                        "meta": meta,
                    }
                ))

        resultados.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in resultados[:top_k]]


class SupabaseVectorStore(IVectorStore):
    """Adaptador Cloud para Supabase con extensión `pgvector` y respaldo local automático."""

    def __init__(
        self,
        local_fallback: SQLiteVectorStore,
        supabase_url: Optional[str] = None,
        supabase_key: Optional[str] = None,
        table_name: str = "rag_embeddings",
        timeout_seconds: float = 4.0
    ):
        self.fallback = local_fallback
        self.url = (supabase_url or settings.SUPABASE_URL or "").rstrip("/")
        self.key = supabase_key or settings.SUPABASE_KEY or ""
        self.table_name = table_name
        self.timeout = timeout_seconds

    @property
    def esta_configurado(self) -> bool:
        return bool(self.url and self.key)

    def _headers(self) -> Dict[str, str]:
        return {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        }

    def documento_existe_sin_cambios(self, titulo: str, url_o_fuente: str, contenido_texto: str) -> Tuple[str, bool]:
        # Siempre mantiene sincronizado el espejo local SQLite para resiliencia offline
        return self.fallback.documento_existe_sin_cambios(titulo, url_o_fuente, contenido_texto)

    def guardar_fragmentos_y_vectores(
        self,
        doc_id: str,
        fragmentos: List[Dict[str, Any]],
        vectores: List[Any],
        modelo_nombre: str
    ) -> None:
        # 1. Guardar en almacenamiento local de respaldo
        self.fallback.guardar_fragmentos_y_vectores(doc_id, fragmentos, vectores, modelo_nombre)

        # 2. Si Supabase está configurado, replicar hacia la tabla pgvector
        if not self.esta_configurado:
            return

        try:
            registros = []
            for frag, vec in zip(fragmentos, vectores):
                vec_list = vec.tolist() if hasattr(vec, "tolist") else list(vec)
                registros.append({
                    "id": frag["id"],
                    "documento_id": doc_id,
                    "contenido": frag["contenido"],
                    "meta_json": frag.get("meta", {}),
                    "modelo": modelo_nombre,
                    "embedding": vec_list,
                })
            endpoint = f"{self.url}/rest/v1/{self.table_name}"
            headers = self._headers()
            headers["Prefer"] = "resolution=merge-duplicates"
            requests.post(endpoint, headers=headers, json=registros, timeout=self.timeout)
        except Exception as e:
            logger.warning(f"[SupabaseVectorStore] No se pudo sincronizar con pgvector ({e}). Operando en espejo local.")

    def buscar_similitud(
        self,
        vector_query: Any,
        top_k: int = 4,
        umbral_similitud: float = 0.35,
        categoria: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        if self.esta_configurado:
            try:
                vec_list = vector_query.tolist() if hasattr(vector_query, "tolist") else list(vector_query)
                rpc_url = f"{self.url}/rest/v1/rpc/match_rag_fragments"
                payload = {
                    "query_embedding": vec_list,
                    "match_threshold": umbral_similitud,
                    "match_count": top_k,
                    "filter_category": categoria,
                }
                resp = requests.post(rpc_url, headers=self._headers(), json=payload, timeout=self.timeout)
                if resp.status_code == 200:
                    datos = resp.json()
                    if isinstance(datos, list) and datos:
                        return [
                            {
                                "fragmento_id": d["id"],
                                "contenido": d["contenido"],
                                "titulo": d.get("titulo", "Supabase pgvector"),
                                "fuente": d.get("fuente", "supabase://pgvector"),
                                "similitud": round(float(d.get("similarity", umbral_similitud)), 4),
                                "categoria": d.get("categoria", categoria or "GENERAL"),
                                "meta": d.get("meta_json", {}),
                            }
                            for d in datos
                        ]
            except Exception as e:
                logger.warning(f"[SupabaseVectorStore] Fallo consulta RPC pgvector ({e}). Conmutando a SQLite local.")

        return self.fallback.buscar_similitud(
            vector_query=vector_query,
            top_k=top_k,
            umbral_similitud=umbral_similitud,
            categoria=categoria
        )


# =============================================================================
# 2. INTERFAZ Y ADAPTADORES DE ALMACENAMIENTO DE OBJETOS / DOCUMENTOS (IObjectStore)
# =============================================================================
class IObjectStore(ABC):
    """Contrato abstracto para lectura y escritura de documentos pesados (PDFs, manuales, datasets)."""

    @abstractmethod
    def listar_objetos(self, extension: str = ".pdf") -> List[str]:
        """Lista las rutas o keys de los documentos disponibles con la extensión dada."""

    def listar_documentos(self, extension: str = ".pdf") -> List[str]:
        """Alias compatible que delega en `listar_objetos`."""
        return self.listar_objetos(extension=extension)

    @abstractmethod
    def obtener_bytes(self, key: str) -> bytes:
        """Recupera el contenido binario de un objeto por su identificador o ruta."""

    @abstractmethod
    def guardar_bytes(self, nombre_archivo: str, contenido: bytes) -> str:
        """Almacena un archivo binario y devuelve su ruta o URI identificador."""


class LocalFileSystemStore(IObjectStore):
    """Almacenamiento local de documentos sobre la carpeta dedicada del proyecto (`data/manuales_pdf/`)."""

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = os.path.abspath(base_dir or settings.PDF_MANUALS_DIR)
        os.makedirs(self.base_dir, exist_ok=True)

    def listar_objetos(self, extension: str = ".pdf") -> List[str]:
        if not os.path.exists(self.base_dir):
            return []
        ext = extension.lower()
        archivos = []
        for nombre in sorted(os.listdir(self.base_dir)):
            ruta = os.path.join(self.base_dir, nombre)
            if os.path.isfile(ruta) and nombre.lower().endswith(ext):
                archivos.append(ruta)
        return archivos

    def obtener_bytes(self, key: str) -> bytes:
        ruta = key if os.path.isabs(key) else os.path.join(self.base_dir, key)
        with open(ruta, "rb") as f:
            return f.read()

    def guardar_bytes(self, nombre_archivo: str, contenido: bytes) -> str:
        os.makedirs(self.base_dir, exist_ok=True)
        ruta = os.path.join(self.base_dir, os.path.basename(nombre_archivo))
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta


class MinIOObjectStore(IObjectStore):
    """Adaptador S3 / MinIO para almacenamiento de manuales PDF y datasets con respaldo local."""

    def __init__(
        self,
        local_fallback: LocalFileSystemStore,
        endpoint: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        bucket_name: Optional[str] = None,
        secure: bool = False
    ):
        self.fallback = local_fallback
        self.endpoint = endpoint or settings.MINIO_ENDPOINT
        self.access_key = access_key or settings.MINIO_ACCESS_KEY
        self.secret_key = secret_key or settings.MINIO_SECRET_KEY
        self.bucket = bucket_name or settings.MINIO_BUCKET_NAME
        self.secure = secure
        self._client = None

        if self.endpoint and self.access_key and self.secret_key:
            try:
                from minio import Minio  # type: ignore
                self._client = Minio(
                    self.endpoint,
                    access_key=self.access_key,
                    secret_key=self.secret_key,
                    secure=self.secure
                )
            except Exception as e:
                logger.info(f"[MinIOObjectStore] Cliente MinIO no inicializado ({e}). Usando almacenamiento local.")

    def listar_objetos(self, extension: str = ".pdf") -> List[str]:
        locales = self.fallback.listar_objetos(extension=extension)
        if self._client is None:
            return locales
        try:
            remotos = [
                obj.object_name
                for obj in self._client.list_objects(self.bucket, recursive=True)
                if obj.object_name.lower().endswith(extension.lower())
            ]
            return sorted(list(set(locales + remotos)))
        except Exception as e:
            logger.warning(f"[MinIOObjectStore] Fallo listando bucket '{self.bucket}' ({e}). Usando local.")
            return locales

    def obtener_bytes(self, key: str) -> bytes:
        if os.path.exists(key):
            return self.fallback.obtener_bytes(key)
        if self._client is not None:
            try:
                resp = self._client.get_object(self.bucket, key)
                try:
                    return resp.read()
                finally:
                    resp.close()
                    resp.release_conn()
            except Exception as e:
                logger.warning(f"[MinIOObjectStore] Fallo descargando '{key}' desde MinIO ({e}).")
        return self.fallback.obtener_bytes(key)

    def guardar_bytes(self, nombre_archivo: str, contenido: bytes) -> str:
        ruta_local = self.fallback.guardar_bytes(nombre_archivo, contenido)
        if self._client is not None:
            try:
                import io
                stream = io.BytesIO(contenido)
                self._client.put_object(
                    self.bucket,
                    os.path.basename(nombre_archivo),
                    stream,
                    length=len(contenido)
                )
                return f"minio://{self.bucket}/{os.path.basename(nombre_archivo)}"
            except Exception as e:
                logger.warning(f"[MinIOObjectStore] Fallo subiendo '{nombre_archivo}' a MinIO ({e}).")
        return ruta_local


def crear_adaptadores_almacenamiento(
    repositorio_conocimiento: RepositorioConocimiento,
    embedding_service: EmbeddingService,
    modo: Optional[str] = None,
    pdf_dir: Optional[str] = None
) -> Tuple[IVectorStore, IObjectStore]:
    """Fábrica desacoplada que instancia los adaptadores según `settings.STORAGE_MODE` ('local' o 'cloud')."""
    modo_efectivo = (modo or settings.STORAGE_MODE or "local").lower().strip()
    sqlite_store = SQLiteVectorStore(repositorio_conocimiento, embedding_service)
    local_fs_store = LocalFileSystemStore(base_dir=pdf_dir)

    if modo_efectivo == "cloud":
        return (
            SupabaseVectorStore(local_fallback=sqlite_store),
            MinIOObjectStore(local_fallback=local_fs_store),
        )
    return sqlite_store, local_fs_store
