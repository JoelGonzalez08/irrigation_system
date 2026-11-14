# Repositorio de Manuales Científicos PDF (`data/manuales_pdf/`)

Esta carpeta constituye el almacén local por defecto (`LocalFileSystemStore` / `IObjectStore`) para la **Opción A (Ingesta Híbrida)** del motor **RAG Agéntico de Nivel 3**.

## ¿Cómo funciona?
1. **Base Curada Instantánea (`intelligence/knowledge_base/*.md`)**: El sistema ya incluye los resúmenes técnicos certificados de **FAO-56**, **Saxton & Rawls (USDA, 2006) para Suelo Franco-Arenoso**, fisiología de **Pimentón (*Capsicum annuum*) / Albahaca (*Ocimum basilicum*)**, y las **34 ecuaciones del motor determinista (`F01`–`F34`)**.
2. **Ingesta Automática de PDFs**: Cualquier documento `.pdf` que coloques en esta carpeta (por ejemplo, `FAO_56_allen_1998.pdf`, `USDA_Saxton_Rawls_2006.pdf` o guías del INIA/ICA) será detectado automáticamente por `PDFIngestionPipeline` al invocar `RAGEngine.cargar_corpus_predeterminado()`:
   - Extrae texto y convierte tablas a formato Markdown (`| col1 | col2 |`).
   - Fragmenta con `max_chars=1200` y `overlap_chars=150`.
   - Etiqueta metadatos (`documento`, `pagina`, `categoria="ESTATICA_AGRONOMIA"`).
   - Vectoriza en `BGE-M3` (384 dimensiones) de forma idempotente (por hash SHA-256).

## Arquitectura Actual (100% Local) vs. Escalabilidad Futura (`MinIO` + `Supabase pgvector`)
* **Operación Actual (`STORAGE_MODE=local`)**: El sistema funciona al 100% de forma autónoma sobre tu disco local (`data/conocimiento.db` en SQLite y esta carpeta `data/manuales_pdf/`). **No requiere ni utiliza servidores externos de Supabase ni MinIO.**
* **Diseño para Implementación Futura (Fase Cloud)**: Mediante las interfaces `IVectorStore` e `IObjectStore` (`intelligence/storage_adapters.py`), la arquitectura ya deja preparados los adaptadores para que en una fase futura de despliegue en nube se pueda conectar a Supabase (`pgvector`) y MinIO sin modificar el motor del agente.
