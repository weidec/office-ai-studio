"""DocAtlas — ingest local documents and ask cited questions."""

from .store import Library
from .extract import ExtractionError, extract_document
from .answer import ask_library

__all__ = ["Library", "ExtractionError", "extract_document", "ask_library"]
