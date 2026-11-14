"""Pipeline de Ingesta de PDFs Científicos y Tablas Agronómicas (FAO-56, USDA Saxton & Rawls).

Soporta extracción híbrida:
1. `pdfplumber` o `pypdf` / `pymupdf` si están instalados en el entorno.
2. Extractor nativo de flujos de texto PDF (pure-Python fallback) para operar sin dependencias externas obligatorias.
3. Conversión estructurada de tablas a formato Markdown (`| col1 | col2 |`) para preservar la semántica tabular en los embeddings BGE-M3.
"""
import logging
import os
import re
import zlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from intelligence.chunking import fragmentar_texto
from intelligence.storage_adapters import IObjectStore, LocalFileSystemStore

logger = logging.getLogger("PDFIngestion")


@dataclass
class PaginaExtraida:
    """Representa el contenido extraído de una página individual de un PDF."""
    numero_pagina: int
    texto: str
    tablas_markdown: List[str] = field(default_factory=list)


@dataclass
class DocumentoExtraidoPDF:
    """Resultado estructurado de la extracción de un documento PDF."""
    nombre_archivo: str
    titulo: str
    uri_origen: str
    paginas: List[PaginaExtraida]
    categoria: str = "ESTATICA_AGRONOMIA"

    @property
    def texto_completo_integrado(self) -> str:
        """Une el texto y las tablas Markdown de todas las páginas con marcadores de página."""
        bloques: List[str] = []
        for p in self.paginas:
            encabezado = f"\n--- [Fuente: {self.nombre_archivo} | Página {p.numero_pagina}] ---\n"
            cuerpo = p.texto.strip()
            tablas = "\n\n".join(p.tablas_markdown) if p.tablas_markdown else ""
            if cuerpo or tablas:
                bloque = encabezado + cuerpo
                if tablas:
                    bloque += "\n\n" + tablas
                bloques.append(bloque)
        return "\n".join(bloques).strip()


class PDFIngestionPipeline:
    """Pipeline desacoplado para descubrir, leer, parsear y fragmentar manuales PDF."""

    def __init__(self, object_store: Optional[IObjectStore] = None):
        self.object_store = object_store or LocalFileSystemStore()

    @staticmethod
    def _tabla_a_markdown(filas: List[List[Any]]) -> str:
        """Convierte una matriz de celdas extraída de un PDF en una tabla Markdown limpia."""
        filas_limpias = []
        for fila in filas:
            if not fila:
                continue
            celdas = [str(c or "").replace("\n", " ").strip() for c in fila]
            if any(celdas):
                filas_limpias.append(celdas)

        if not filas_limpias:
            return ""

        num_cols = max(len(f) for f in filas_limpias)
        normalizadas = [f + [""] * (num_cols - len(f)) for f in filas_limpias]

        header = "| " + " | ".join(normalizadas[0]) + " |"
        separador = "| " + " | ".join(["---"] * num_cols) + " |"
        cuerpo = ["| " + " | ".join(f) + " |" for f in normalizadas[1:]]
        return "\n".join([header, separador] + cuerpo)

    def extraer_desde_bytes(
        self,
        raw_bytes: bytes,
        nombre_archivo: str,
        uri_origen: str = "",
        categoria: str = "ESTATICA_AGRONOMIA",
    ) -> DocumentoExtraidoPDF:
        """Extrae texto y tablas desde bytes de un PDF usando el mejor motor disponible."""
        titulo = os.path.splitext(os.path.basename(nombre_archivo))[0].replace("_", " ").title()
        uri = uri_origen or f"pdf://manuales_pdf/{os.path.basename(nombre_archivo)}"

        # 1. Intentar pdfplumber (óptimo para tablas del USDA / FAO-56)
        try:
            import io
            import pdfplumber  # type: ignore

            paginas: List[PaginaExtraida] = []
            with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
                for idx, page in enumerate(pdf.pages, start=1):
                    txt = page.extract_text() or ""
                    tablas_md = []
                    for tbl in (page.extract_tables() or []):
                        md = self._tabla_a_markdown(tbl)
                        if md:
                            tablas_md.append(md)
                    paginas.append(PaginaExtraida(numero_pagina=idx, texto=txt, tablas_markdown=tablas_md))
            return DocumentoExtraidoPDF(
                nombre_archivo=nombre_archivo,
                titulo=f"PDF: {titulo}",
                uri_origen=uri,
                paginas=paginas,
                categoria=categoria,
            )
        except ImportError:
            pass
        except Exception as e:
            logger.debug(f"[PDFIngestion] pdfplumber falló en {nombre_archivo}: {e}")

        # 2. Intentar pypdf
        try:
            import io
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(io.BytesIO(raw_bytes))
            paginas = []
            for idx, page in enumerate(reader.pages, start=1):
                txt = page.extract_text() or ""
                paginas.append(PaginaExtraida(numero_pagina=idx, texto=txt))
            return DocumentoExtraidoPDF(
                nombre_archivo=nombre_archivo,
                titulo=f"PDF: {titulo}",
                uri_origen=uri,
                paginas=paginas,
                categoria=categoria,
            )
        except ImportError:
            pass
        except Exception as e:
            logger.debug(f"[PDFIngestion] pypdf falló en {nombre_archivo}: {e}")

        # 3. Fallback nativo Pure-Python (decodifica streams PDF sin librerías externas)
        texto_fallback = self._extraer_texto_pdf_nativo(raw_bytes)
        paginas_fallback = [PaginaExtraida(numero_pagina=1, texto=texto_fallback)] if texto_fallback else []
        return DocumentoExtraidoPDF(
            nombre_archivo=nombre_archivo,
            titulo=f"PDF: {titulo}",
            uri_origen=uri,
            paginas=paginas_fallback,
            categoria=categoria,
        )

    @staticmethod
    def _extraer_texto_pdf_nativo(raw_bytes: bytes) -> str:
        """Extractor ligero pure-Python para flujos de texto PDF (operadores Tj/TJ y FlateDecode)."""
        textos_hallados: List[str] = []

        # Buscar bloques stream ... endstream y descomprimir si es posible
        patron_stream = re.compile(rb"stream[\r\n]+(.*?)[\r\n]+endstream", re.DOTALL)
        bloques: List[bytes] = [raw_bytes]
        for match in patron_stream.finditer(raw_bytes):
            chunk = match.group(1)
            try:
                descomprimido = zlib.decompress(chunk)
                bloques.append(descomprimido)
            except Exception:
                bloques.append(chunk)

        # Extraer literales entre paréntesis asociados a operadores de texto PDF
        patron_literal = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|'|\"|TJ)?")
        for bloque in bloques:
            for m in patron_literal.finditer(bloque):
                raw_txt = m.group(1)
                try:
                    limpio = (
                        raw_txt.replace(b"\\(", b"(")
                        .replace(b"\\)", b")")
                        .replace(b"\\n", b"\n")
                        .replace(b"\\r", b" ")
                        .decode("latin-1", errors="ignore")
                    )
                    # Filtrar cadenas legibles
                    if len(limpio.strip()) >= 2 and any(c.isalpha() for c in limpio):
                        textos_hallados.append(limpio.strip())
                except Exception:
                    continue

        resultado = " ".join(textos_hallados)
        return re.sub(r"\s+", " ", resultado).strip()

    def fragmentar_documento_pdf(
        self,
        doc: DocumentoExtraidoPDF,
        max_chars: int = 1200,
        overlap_chars: int = 150,
    ) -> List[Dict[str, Any]]:
        """Genera fragmentos listos para vectorizar con metadatos enriquecidos por página y categoría."""
        fragmentos_totales: List[Dict[str, Any]] = []
        orden_global = 0

        for pagina in doc.paginas:
            contenido_pag = pagina.texto.strip()
            if pagina.tablas_markdown:
                contenido_pag = (contenido_pag + "\n\n" + "\n\n".join(pagina.tablas_markdown)).strip()
            if not contenido_pag:
                continue

            sub_frags = fragmentar_texto(
                texto=contenido_pag,
                max_chars=max_chars,
                overlap_chars=overlap_chars,
                meta_base={
                    "titulo": doc.titulo,
                    "fuente": doc.uri_origen,
                    "documento": doc.nombre_archivo,
                    "pagina": pagina.numero_pagina,
                    "categoria": doc.categoria,
                },
            )
            for sf in sub_frags:
                sf["orden"] = orden_global
                orden_global += 1
                fragmentos_totales.append(sf)

        return fragmentos_totales

    def descubrir_y_extraer_todos(self) -> List[DocumentoExtraidoPDF]:
        """Descubre todos los archivos .pdf en el Object Store configurado y los extrae."""
        documentos: List[DocumentoExtraidoPDF] = []
        for ruta_pdf in self.object_store.listar_documentos(extension=".pdf"):
            raw = self.object_store.obtener_bytes(ruta_pdf)
            if not raw:
                continue
            nombre = os.path.basename(ruta_pdf)
            doc = self.extraer_desde_bytes(
                raw_bytes=raw,
                nombre_archivo=nombre,
                uri_origen=f"pdf://manuales_pdf/{nombre}",
                categoria="ESTATICA_AGRONOMIA",
            )
            if doc.texto_completo_integrado:
                documentos.append(doc)
        return documentos
