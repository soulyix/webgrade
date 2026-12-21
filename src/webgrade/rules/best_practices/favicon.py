"""Favicon rule: page should have a favicon declared and accessible."""

import re
from urllib.parse import urljoin

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric, ResourceKind
from webgrade.rules.base import Rule

_MIME_RE = re.compile(r"image/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*", re.IGNORECASE)
_PARAM_RE = re.compile(r"[A-Za-z0-9!#$&^_.+-]+(?:=[A-Za-z0-9!#$&^_.+*'~-]*)?", re.IGNORECASE)
_BASE64_RE = re.compile(r"[A-Za-z0-9+/]+={0,2}")
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _is_valid_data_url(url: str) -> bool:
    """Basic structural check for an embedded image data URL; does not decode content."""
    rest = url[5:]
    comma = rest.find(",")
    if comma < 0:
        return False
    meta, payload = rest[:comma], rest[comma + 1 :]
    if not payload.strip():
        return False

    parts = meta.split(";")
    if not _MIME_RE.fullmatch(parts[0]):
        return False
    is_base64 = False
    for index, param in enumerate(parts[1:], start=1):
        if param.lower() == "base64":
            if index != len(parts) - 1:
                return False
            is_base64 = True
        elif not _PARAM_RE.fullmatch(param):
            return False

    if is_base64:
        return _BASE64_RE.fullmatch(payload) is not None and len(payload) % 4 == 0

    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in payload):
        return False
    index = 0
    while index < len(payload):
        if payload[index] == "%":
            if index + 2 >= len(payload) or not set(payload[index + 1 : index + 3]) <= _HEX_DIGITS:
                return False
            index += 3
        else:
            index += 1
    return True


class FaviconRule(Rule):
    """Page declares a favicon and it is accessible.

    The engine fetches the declared favicon href (or /favicon.ico as fallback)
    and makes it available as a resource. If the declared href was not fetched
    (e.g., network error), we do not claim the icon is unreachable.
    """

    id = "best-practices.favicon"
    title = "Favicon"
    category = Category.BEST_PRACTICES
    weight = 1.0
    required_resources = frozenset({ResourceKind.FAVICON})

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        # Check for favicon link in HTML
        favicon_link = ctx.soup.select_one('link[rel~="icon" i]')
        href_raw = favicon_link.get("href", "") if favicon_link else ""
        href = " ".join(href_raw) if isinstance(href_raw, list) else str(href_raw)
        href = href.strip()

        # Resolve absolute URL from the page's final URL
        try:
            favicon_url = (
                urljoin(ctx.final_url, href) if href else urljoin(ctx.final_url, "/favicon.ico")
            )
        except ValueError:
            favicon_url = href

        embedded = href.lower().startswith("data:")
        valid_embedded = embedded and _is_valid_data_url(href)

        # Check if favicon resource was fetched successfully
        favicon_resource = ctx.resource("favicon")
        favicon_checked = valid_embedded or favicon_resource is not None
        favicon_accessible = valid_embedded or (
            favicon_resource is not None and 200 <= favicon_resource.status_code < 300
        )

        metrics = (
            Metric(name="has_favicon_link", value=bool(favicon_link)),
            Metric(name="favicon_href", value=href or "none"),
            Metric(name="favicon_url", value=favicon_url),
            Metric(name="favicon_checked", value=favicon_checked),
            Metric(name="favicon_accessible", value=favicon_accessible),
        )

        if not favicon_link:
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.missing-link",
                    "The page does not declare a favicon link.",
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-link",
                    'Add <link rel="icon" href="/favicon.ico"> (or .png/.svg) in the <head>.',
                ),
                metrics=metrics,
            )

        if embedded and not valid_embedded:
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.invalid-data",
                    "The embedded favicon data URL is invalid or is not an image.",
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-invalid-data",
                    "Use a valid data:image/... URL with non-empty content, "
                    "or link to an icon file.",
                ),
                metrics=metrics,
            )

        if not favicon_checked:
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.unchecked",
                    "The declared favicon could not be checked (network error or budget exceeded).",
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-unchecked",
                    "Ensure the favicon URL is correct and accessible.",
                ),
                metrics=metrics,
            )

        if not favicon_accessible:
            # favicon_resource is not None here because favicon_accessible is False
            # but favicon_checked is True (otherwise we would have returned earlier)
            assert favicon_resource is not None
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.unreachable",
                    "The declared favicon could not be fetched (status: {status}).",
                    status=favicon_resource.status_code,
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-unreachable",
                    "Ensure the favicon URL is correct and returns 2xx.",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of("best-practices.favicon.ok", "The page has a valid, accessible favicon."),
            metrics=metrics,
        )
