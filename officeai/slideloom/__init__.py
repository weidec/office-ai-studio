"""SlideLoom — from notes to a designed, editable presentation."""

from .generate import DeckError, build_deck, outline_deck, normalize_deck
from .themes import THEMES, get_theme

__all__ = ["DeckError", "build_deck", "outline_deck", "normalize_deck", "THEMES", "get_theme"]
