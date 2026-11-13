"""Subpaquete de ingesta multimodal de documentos (PDFs científicos y manuales agronómicos)."""
from .pdf_loader import PDFIngestionPipeline, DocumentoExtraidoPDF

__all__ = ["PDFIngestionPipeline", "DocumentoExtraidoPDF"]
