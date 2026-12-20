"""Localization catalogs and rendering."""

from __future__ import annotations

from webgrade.locales.catalog import (
    DEFAULT_LOCALE,
    SUPPORTED_LOCALES,
    Catalog,
    load_catalog,
    render_message,
    render_text,
)
from webgrade.locales.extractor import extract_catalog, validate_catalog

__all__ = [
    "DEFAULT_LOCALE",
    "SUPPORTED_LOCALES",
    "Catalog",
    "extract_catalog",
    "load_catalog",
    "render_message",
    "render_text",
    "validate_catalog",
]
