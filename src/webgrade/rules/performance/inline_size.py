"""Performance rule: inline script and style size."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class InlineSizeRule(Rule):
    """Inline scripts and styles should not be excessively large.

    Context matters: critical inline CSS for above-the-fold content is expected;
    large inline scripts are rarely justified.
    """

    id = "performance.inline-size"
    title = "Inline scripts and styles are reasonably sized"
    category = Category.PERFORMANCE
    weight = 1.0

    _WARN_SCRIPT_BYTES: ClassVar[int] = 10_000
    _FAIL_SCRIPT_BYTES: ClassVar[int] = 50_000
    _WARN_STYLE_BYTES: ClassVar[int] = 5_000
    _FAIL_STYLE_BYTES: ClassVar[int] = 20_000

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        inline_script_bytes = 0
        inline_style_bytes = 0
        script_count = 0
        style_count = 0

        for tag in ctx.soup.find_all("script"):
            if not tag.get("src") and tag.string:
                content = tag.string.strip()
                if content:
                    inline_script_bytes += len(content.encode("utf-8"))
                    script_count += 1

        for tag in ctx.soup.find_all("style"):
            if tag.string:
                content = tag.string.strip()
                if content:
                    inline_style_bytes += len(content.encode("utf-8"))
                    style_count += 1

        # Also check for style attributes on elements
        style_attr_bytes = 0
        for tag in ctx.soup.find_all(True):
            style_val = tag.get("style")
            if isinstance(style_val, str):
                style_attr_bytes += len(style_val.encode("utf-8"))

        total_inline = inline_script_bytes + inline_style_bytes + style_attr_bytes

        metrics = (
            Metric(name="inline_script_bytes", value=inline_script_bytes, unit="bytes"),
            Metric(name="inline_style_bytes", value=inline_style_bytes, unit="bytes"),
            Metric(name="style_attribute_bytes", value=style_attr_bytes, unit="bytes"),
            Metric(name="total_inline_bytes", value=total_inline, unit="bytes"),
            Metric(name="inline_script_count", value=script_count, unit="count"),
            Metric(name="inline_style_count", value=style_count, unit="count"),
        )

        evidence = []
        if inline_script_bytes >= self._WARN_SCRIPT_BYTES:
            evidence.append(f"inline scripts: {inline_script_bytes} bytes")
        if inline_style_bytes >= self._WARN_STYLE_BYTES:
            evidence.append(f"inline styles: {inline_style_bytes} bytes")
        if style_attr_bytes >= 5000:
            evidence.append(f"style attributes: {style_attr_bytes} bytes")

        script_fail = inline_script_bytes >= self._FAIL_SCRIPT_BYTES
        script_warn = inline_script_bytes >= self._WARN_SCRIPT_BYTES
        style_fail = inline_style_bytes >= self._FAIL_STYLE_BYTES
        style_warn = inline_style_bytes >= self._WARN_STYLE_BYTES
        attr_warn = style_attr_bytes >= 5000

        if script_fail or style_fail:
            parts = []
            if script_fail:
                parts.append(f"inline scripts {inline_script_bytes} bytes")
            if style_fail:
                parts.append(f"inline styles {inline_style_bytes} bytes")
            return Finding.fail(
                Message.of(
                    "performance.inline-size.fail",
                    "Excessive inline content: {details}.",
                    details="; ".join(parts),
                ),
                recommendation=Message.of(
                    "performance.inline-size.advice",
                    "Move large inline scripts/styles to external files "
                    "with proper caching; keep only critical inline CSS. "
                    "Context: critical CSS for above-the-fold content is expected inline.",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        if script_warn or style_warn or attr_warn:
            parts = []
            if script_warn:
                parts.append(f"inline scripts {inline_script_bytes} bytes")
            if style_warn:
                parts.append(f"inline styles {inline_style_bytes} bytes")
            if attr_warn:
                parts.append(f"style attributes {style_attr_bytes} bytes")
            return Finding.warn(
                Message.of(
                    "performance.inline-size.warn",
                    "Large inline content: {details}.",
                    details="; ".join(parts),
                ),
                recommendation=Message.of(
                    "performance.inline-size.advice",
                    "Move large inline scripts/styles to external files "
                    "with proper caching; keep only critical inline CSS. "
                    "Context: critical CSS for above-the-fold content is expected inline.",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        return Finding.passed(
            Message.of(
                "performance.inline-size.ok",
                "Inline content is reasonable "
                "(scripts: {script_bytes} bytes, styles: {style_bytes} bytes, "
                "style attrs: {attr_bytes} bytes).",
                script_bytes=inline_script_bytes,
                style_bytes=inline_style_bytes,
                attr_bytes=style_attr_bytes,
            ),
            metrics=metrics,
        )
