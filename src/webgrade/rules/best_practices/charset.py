"""Charset rule: page must declare charset matching the detected encoding."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class CharsetRule(Rule):
    """Page declares a charset matching the detected encoding."""

    id = "best-practices.charset"
    title = "Page declares a matching charset"
    category = Category.BEST_PRACTICES
    weight = 1.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        detected = ctx.page.encoding.lower() if ctx.page.encoding else "utf-8"
        # Normalize common aliases
        detected = {"utf8": "utf-8", "utf16": "utf-16", "utf32": "utf-32"}.get(detected, detected)

        declared = None
        # Check <meta charset>
        meta_charset = ctx.soup.select_one("meta[charset]")
        if meta_charset:
            charset_raw = meta_charset.get("charset")
            if charset_raw:
                charset_str = (
                    " ".join(charset_raw) if isinstance(charset_raw, list) else str(charset_raw)
                )
                declared = charset_str.strip().lower()
        if not declared:
            # Check <meta http-equiv="Content-Type" content="text/html; charset=...">
            meta_content_type = ctx.soup.select_one('meta[http-equiv="Content-Type" i]')
            if meta_content_type:
                content_raw = meta_content_type.get("content", "")
                content = (
                    " ".join(content_raw) if isinstance(content_raw, list) else str(content_raw)
                )
                if "charset=" in content.lower():
                    declared = content.lower().split("charset=")[-1].split(";")[0].strip()

        metrics = (
            Metric(name="detected_encoding", value=detected),
            Metric(name="declared_charset", value=declared or "none"),
        )

        if not declared:
            return Finding.fail(
                Message.of(
                    "best-practices.charset.missing",
                    "The page does not declare a character encoding.",
                ),
                recommendation=Message.of(
                    "best-practices.charset.advice",
                    'Add <meta charset="utf-8"> in the <head> (matching the actual encoding).',
                ),
                metrics=metrics,
            )

        if declared != detected:
            return Finding.warn(
                Message.of(
                    "best-practices.charset.mismatch",
                    "Declared charset ({declared}) differs from detected encoding ({detected}).",
                    declared=declared,
                    detected=detected,
                ),
                recommendation=Message.of(
                    "best-practices.charset.advice-mismatch",
                    "Ensure the declared charset matches the actual document encoding.",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of(
                "best-practices.charset.ok",
                "The declared charset ({declared}) matches the detected encoding.",
                declared=declared,
            ),
            metrics=metrics,
        )
