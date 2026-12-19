"""Performance rule: HTML document size threshold."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class HtmlSizeRule(Rule):
    """HTML document size should be reasonable."""

    id = "performance.html-size"
    title = "HTML document size is reasonable"
    category = Category.PERFORMANCE
    weight = 1.5

    _WARN_BYTES: ClassVar[int] = 50_000
    _FAIL_BYTES: ClassVar[int] = 150_000

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        size = len(ctx.page.body)
        metrics = (Metric(name="html_bytes", value=size, unit="bytes"),)

        if size >= self._FAIL_BYTES:
            return Finding.fail(
                Message.of(
                    "performance.html-size.fail",
                    "The HTML document is {size} bytes ({kb:.1f} KB), exceeding {fail_kb:.0f} KB.",
                    size=size,
                    kb=size / 1024,
                    fail_kb=self._FAIL_BYTES / 1024,
                ),
                recommendation=Message.of(
                    "performance.html-size.advice",
                    "Reduce HTML payload: remove unnecessary whitespace, comments, "
                    "and inline scripts/styles; defer non-critical content.",
                ),
                metrics=metrics,
            )

        if size >= self._WARN_BYTES:
            return Finding.warn(
                Message.of(
                    "performance.html-size.warn",
                    "The HTML document is {size} bytes ({kb:.1f} KB), exceeding {warn_kb:.0f} KB.",
                    size=size,
                    kb=size / 1024,
                    warn_kb=self._WARN_BYTES / 1024,
                ),
                recommendation=Message.of(
                    "performance.html-size.advice",
                    "Reduce HTML payload: remove unnecessary whitespace, comments, "
                    "and inline scripts/styles; defer non-critical content.",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of(
                "performance.html-size.ok",
                "The HTML document is {size} bytes ({kb:.1f} KB).",
                size=size,
                kb=size / 1024,
            ),
            metrics=metrics,
        )
