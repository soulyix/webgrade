"""Translation catalogs and message rendering."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

from webgrade.models import Message

DEFAULT_LOCALE: Final = "en"
SUPPORTED_LOCALES: Final = frozenset({"en", "ru"})


class Catalog:
    """Translation catalog mapping message codes to templates."""

    def __init__(self, locale: str, data: dict[str, str]) -> None:
        self.locale = locale
        self._data = data

    def get_template(self, code: str) -> str | None:
        """Get the template for a message code."""
        return self._data.get(code)

    def has_code(self, code: str) -> bool:
        """Check if catalog has a translation for the code."""
        return code in self._data


def load_catalog(locale: str) -> Catalog:
    """Load a translation catalog from the package data."""
    if locale not in SUPPORTED_LOCALES:
        raise ValueError(f"Unsupported locale: {locale}. Supported: {SUPPORTED_LOCALES}")

    # Try to load from package data
    package_dir = Path(__file__).parent
    catalog_path = package_dir / f"{locale}.json"

    if catalog_path.exists():
        with catalog_path.open(encoding="utf-8") as f:
            data = json.load(f)
        return Catalog(locale, data)

    # Fallback: empty catalog
    return Catalog(locale, {})


def render_message(
    message: Message, locale: str | None = None, catalog: Catalog | None = None
) -> str:
    """Render a Message in the given locale.

    Falls back to the message's default English text if no translation is found.
    """
    if locale is None:
        locale = DEFAULT_LOCALE

    if catalog is None:
        catalog = load_catalog(locale)

    template = catalog.get_template(message.code)
    if template is None:
        # Fallback to default English text
        return message.text

    try:
        return template.format(**message.params)
    except Exception:
        # If formatting fails, fall back to default text
        return message.text


def render_text(
    message_code: str,
    default: str,
    *,
    locale: str | None = None,
    catalog: Catalog | None = None,
    **params: object,
) -> str:
    """Render a catalog string (label, title, CLI text) with a default fallback.

    The fallback ``default`` is formatted with ``params`` when the code is missing or
    formatting fails, so output remains usable without a translation.
    """
    if locale is None:
        locale = DEFAULT_LOCALE

    if catalog is None:
        catalog = load_catalog(locale)

    template = catalog.get_template(message_code)
    if template is None:
        template = default

    try:
        return template.format(**params)
    except Exception:
        try:
            return default.format(**params)
        except Exception:
            return default
