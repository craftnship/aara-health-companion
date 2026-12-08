"""Local document text extraction for prescription documents.

Provider-independent interface (``DocumentExtractor``) with one local implementation for text-based PDFs (pypdf).
Nothing here talks to a network service: documents are never sent to Gemini or any other external AI.

Images (JPG/PNG) have no local OCR in this build: they are kept as documents and the patient transcribes the
lines by hand. Handwritten or scanned prescriptions are NOT recognised.

Resource limits: page count, extracted characters and wall-clock time are bounded. pypdf runs in a worker thread
with a timeout; a document that exceeds the limits is reported as failed rather than partially trusted.

Concurrency (Sprint 3): at most MAX_CONCURRENT parses run at once. A timed-out parse is abandoned, not killed, so it
keeps its slot until the thread actually finishes; further requests are refused (DocumentBusy) instead of piling up
threads. LIMITATION: a hard per-document worker-PROCESS timeout is still required before any real-patient document
processing is enabled; the thread-based timeout here is acceptable only for the synthetic demonstration.
"""
from __future__ import annotations

import io
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger("uvicorn.error")

MAX_PAGES = 10
MAX_CHARS = 40_000
MAX_CONCURRENT = 2
_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT)


class DocumentBusy(Exception):
    """Too many documents are being read right now; the caller should ask the user to retry shortly."""
# Extraction statuses (stored on the prescription).
UPLOADED, PROCESSING, EXTRACTED, NEEDS_MANUAL, FAILED, CONFIRMED = (
    "uploaded", "processing", "extracted", "requires_manual_review", "extraction_failed", "confirmed")
STATUSES = (UPLOADED, PROCESSING, EXTRACTED, NEEDS_MANUAL, FAILED, CONFIRMED)


def timeout_seconds() -> float:
    try:
        return min(max(float(os.getenv("AARA_EXTRACTION_TIMEOUT_SECONDS", "8")), 1.0), 30.0)
    except ValueError:
        return 8.0


@dataclass
class ExtractionResult:
    status: str                                   # EXTRACTED | NEEDS_MANUAL | FAILED
    pages: list[str] = field(default_factory=list)  # text per page (1-based page = index + 1)
    page_count: int = 0
    method: str = "none"                          # "pdf-text" | "none"
    reason: Optional[str] = None                  # machine-readable reason when not EXTRACTED
    message: Optional[str] = None                 # patient-safe explanation

    @property
    def text(self) -> str:
        return "\n".join(self.pages)


class DocumentExtractor:
    """Interface: turn document bytes into text. Implementations must be local and side-effect free."""
    name = "base"

    def supports(self, content_type: str) -> bool:
        raise NotImplementedError

    def extract(self, data: bytes, content_type: str) -> ExtractionResult:
        raise NotImplementedError


class MalformedDocument(Exception):
    """The file has a valid signature but cannot be parsed."""


class PdfTextExtractor(DocumentExtractor):
    name = "pdf-text"

    def supports(self, content_type: str) -> bool:
        return content_type == "application/pdf"

    def extract(self, data: bytes, content_type: str) -> ExtractionResult:
        from pypdf import PdfReader          # local library, imported lazily
        from pypdf.errors import PdfReadError

        def work() -> ExtractionResult:
            try:
                reader = PdfReader(io.BytesIO(data), strict=False)
                if reader.is_encrypted:
                    return ExtractionResult(FAILED, reason="encrypted", message="This PDF is password-protected, so Aara cannot read it.")
                count = len(reader.pages)
            except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
                raise MalformedDocument(str(exc)[:200]) from exc
            if count == 0:
                raise MalformedDocument("no pages")
            if count > MAX_PAGES:
                return ExtractionResult(FAILED, page_count=count, reason="too_many_pages",
                                        message=f"This PDF has {count} pages; Aara reads prescriptions of up to {MAX_PAGES} pages.")
            pages, total = [], 0
            for page in reader.pages:
                try:
                    text = page.extract_text() or ""
                except Exception as exc:  # noqa: BLE001 - a broken page content stream must not crash the request
                    raise MalformedDocument(str(exc)[:200]) from exc
                total += len(text)
                if total > MAX_CHARS:
                    return ExtractionResult(FAILED, page_count=count, reason="too_much_text",
                                            message="This document contains too much text to be a prescription.")
                pages.append(text)
            if not any(p.strip() for p in pages):
                return ExtractionResult(NEEDS_MANUAL, pages=pages, page_count=count, method=self.name, reason="no_text_layer",
                                        message="This PDF has no readable text (it may be a scan). Please type the lines in yourself.")
            return ExtractionResult(EXTRACTED, pages=pages, page_count=count, method=self.name)

        if not _SLOTS.acquire(blocking=False):
            raise DocumentBusy()

        def guarded() -> ExtractionResult:
            try:
                return work()
            finally:
                _SLOTS.release()       # released when the parse really ends, even if the request already timed out

        pool = ThreadPoolExecutor(max_workers=1)
        try:
            return pool.submit(guarded).result(timeout=timeout_seconds())
        except FutureTimeout:
            logger.warning("PDF extraction timed out")
            return ExtractionResult(FAILED, reason="timeout", message="Reading this PDF took too long. Please type the lines in yourself.")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)


class NoOcrImageExtractor(DocumentExtractor):
    """Images are accepted as documents, but this build has no OCR: the patient transcribes them by hand."""
    name = "none"

    def supports(self, content_type: str) -> bool:
        return content_type in ("image/png", "image/jpeg")

    def extract(self, data: bytes, content_type: str) -> ExtractionResult:
        return ExtractionResult(NEEDS_MANUAL, reason="ocr_unavailable",
                                message="Aara cannot read text from images in this version. Look at the image and type each line in yourself.")


EXTRACTORS: tuple[DocumentExtractor, ...] = (PdfTextExtractor(), NoOcrImageExtractor())


def extract(data: bytes, content_type: str) -> ExtractionResult:
    """Raises MalformedDocument for a corrupt file (the caller rejects the upload)."""
    for extractor in EXTRACTORS:
        if extractor.supports(content_type):
            return extractor.extract(data, content_type)
    return ExtractionResult(NEEDS_MANUAL, reason="unsupported", message="Aara cannot read this type of document.")
