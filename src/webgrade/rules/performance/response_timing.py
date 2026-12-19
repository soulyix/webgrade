"""Performance rule: response timing thresholds from headers_ms / total_ms."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class ResponseTimingRule(Rule):
    """Response timing thresholds: headers_ms (not TTFB) and total_ms.
    Single request measurements are noisy; consider network variability and run multiple samples.
    """

    id = "performance.response-timing"
    title = "Response timing is within thresholds"
    category = Category.PERFORMANCE
    weight = 2.0

    # Relaxed thresholds: network latency significantly affects these measurements
    # A single request does not prove server slowness
    _HEADERS_MS_WARN: ClassVar[float] = 600.0
    _HEADERS_MS_FAIL: ClassVar[float] = 1500.0
    _TOTAL_MS_WARN: ClassVar[float] = 2000.0
    _TOTAL_MS_FAIL: ClassVar[float] = 4000.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        headers_ms = ctx.page.headers_ms
        total_ms = ctx.page.total_ms
        metrics = (
            Metric(name="headers_ms", value=round(headers_ms, 1), unit="ms"),
            Metric(name="total_ms", value=round(total_ms, 1), unit="ms"),
        )

        headers_fail = headers_ms >= self._HEADERS_MS_FAIL
        headers_warn = headers_ms >= self._HEADERS_MS_WARN
        total_fail = total_ms >= self._TOTAL_MS_FAIL
        total_warn = total_ms >= self._TOTAL_MS_WARN

        advice = Message.of(
            "performance.response-timing.advice",
            "Reduce server processing time and transfer size; consider caching and a CDN. "
            "Note: network latency significantly affects these measurements; "
            "run multiple samples for reliable assessment.",
        )

        if headers_fail or total_fail:
            parts = []
            if headers_fail:
                parts.append(f"headers took {headers_ms:.0f} ms")
            if total_fail:
                parts.append(f"total took {total_ms:.0f} ms")
            return Finding.fail(
                Message.of(
                    "performance.response-timing.fail",
                    "Response timing exceeded failure thresholds: {details}.",
                    details="; ".join(parts),
                ),
                recommendation=advice,
                metrics=metrics,
            )

        if headers_warn or total_warn:
            parts = []
            if headers_warn:
                parts.append(f"headers took {headers_ms:.0f} ms")
            if total_warn:
                parts.append(f"total took {total_ms:.0f} ms")
            return Finding.warn(
                Message.of(
                    "performance.response-timing.warn",
                    "Response timing exceeded warning thresholds: {details}.",
                    details="; ".join(parts),
                ),
                recommendation=advice,
                metrics=metrics,
            )

        return Finding.passed(
            Message.of(
                "performance.response-timing.ok",
                "Response timing is within thresholds "
                "(headers {headers_ms:.0f} ms, total {total_ms:.0f} ms).",
                headers_ms=headers_ms,
                total_ms=total_ms,
            ),
            metrics=metrics,
        )
