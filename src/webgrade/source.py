"""What the analysis core consumes: a fetched page and the ``Fetcher`` contract.

A browser-based engine would implement ``Fetcher`` and return the rendered DOM as ``body``;
the engine, context and rules stay unchanged.
"""

import codecs
import re
from dataclasses import dataclass
from typing import Final, Protocol

_BOMS: Final = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
_META_PRESCAN_BYTES: Final = 4096
_META_CHARSET: Final = re.compile(
    rb"<meta\s[^>]*?charset\s*=\s*[\"']?\s*([A-Za-z0-9_.:-]+)", re.IGNORECASE
)
# WHATWG treats these labels as windows-1252; Python's iso-8859-1 differs in 0x80-0x9F.
_ALIASES: Final = {
    "iso-8859-1": "cp1252",
    "iso8859-1": "cp1252",
    "iso_8859-1": "cp1252",
    "latin1": "cp1252",
    "latin-1": "cp1252",
    "l1": "cp1252",
    "us-ascii": "cp1252",
    "ascii": "cp1252",
}
_DEFAULT_ENCODING: Final = "utf-8"


def _known_text_encoding(label: str) -> str | None:
    name = _ALIASES.get(label.strip().lower(), label.strip().lower())
    try:
        codecs.lookup(name)
        b"a".decode(name)  # LookupError for non-text codecs (rot13, base64, ...)
    except LookupError:
        return None
    except UnicodeError:
        pass  # e.g. truncated UTF-16 input: still a valid text encoding
    return name


def detect_encoding(body: bytes, http_charset: str | None = None) -> str:
    """Pick a Python codec name for an HTML body.

    Priority (as in the HTML standard): byte-order mark, HTTP ``Content-Type`` charset,
    ``<meta charset>`` / ``<meta http-equiv>`` within the first 4 KiB, then UTF-8. Unknown
    labels are skipped. A ``<meta>`` declaring UTF-16 is treated as UTF-8 (the document is
    evidently ASCII-compatible if the declaration was readable).
    """
    for bom, encoding in _BOMS:
        if body.startswith(bom):
            return encoding
    if http_charset:
        known = _known_text_encoding(http_charset)
        if known:
            return known
    match = _META_CHARSET.search(body[:_META_PRESCAN_BYTES])
    if match:
        known = _known_text_encoding(match.group(1).decode("ascii"))
        if known and known.startswith(("utf-16", "utf-32")):
            return "utf-8"
        if known:
            return known
    return _DEFAULT_ENCODING


@dataclass(frozen=True, slots=True)
class FetchResult:
    """A completed HTTP exchange (any status code). Internal type, never serialized."""

    requested_url: str
    final_url: str
    status_code: int
    headers: tuple[tuple[str, str], ...]  # lowercased names, repeated headers kept as-is
    body: bytes  # decoded (content-encoding removed)
    transfer_bytes: int
    # Client-side timings of the final request (rate-limit waiting excluded, DNS/connect/TLS
    # included). ``headers_ms``: until response headers arrived (approximates, but is NOT, an
    # exact TTFB). ``total_ms``: until the body was completely read; always >= headers_ms.
    headers_ms: float
    total_ms: float
    redirect_chain: tuple[str, ...] = ()

    def header_values(self, name: str) -> tuple[str, ...]:
        wanted = name.lower()
        return tuple(value for key, value in self.headers if key == wanted)

    def header(self, name: str) -> str | None:
        values = self.header_values(name)
        return ", ".join(values) if values else None

    @property
    def media_type(self) -> str | None:
        value = self.header("content-type")
        if not value:
            return None
        return value.split(";", 1)[0].strip().lower() or None

    @property
    def charset(self) -> str | None:
        """Charset parameter of the HTTP ``Content-Type`` header (not validated)."""
        for param in (self.header("content-type") or "").split(";")[1:]:
            key, _, value = param.partition("=")
            if key.strip().lower() == "charset":
                return value.strip().strip("\"'").lower() or None
        return None

    @property
    def encoding(self) -> str:
        """Codec used by ``text`` (see ``detect_encoding``)."""
        return detect_encoding(self.body, self.charset)

    @property
    def text(self) -> str:
        return self.body.decode(self.encoding, errors="replace")

    @property
    def is_html(self) -> bool:
        return self.media_type in (None, "text/html", "application/xhtml+xml")


class Fetcher(Protocol):
    """Loads one URL. Must return a result for any HTTP status; raise ``FetchError`` otherwise."""

    async def fetch(self, url: str) -> FetchResult: ...
