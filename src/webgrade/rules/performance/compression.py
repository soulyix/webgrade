from typing import ClassVar, Final

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

_COMPRESSION_TOKENS: Final = frozenset({"gzip", "br", "deflate", "zstd", "compress"})


class CompressionRule(Rule):
    """HTML larger than ~1.4 KB should be served with transfer compression."""

    id = "performance.compression"
    title = "HTML response is compressed"
    category = Category.PERFORMANCE
    weight = 2.0

    _MIN_SIZE: ClassVar[int] = 1400
    _FAIL_SIZE: ClassVar[int] = 50_000

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        size = len(ctx.page.body)
        metrics = [Metric(name="html_bytes", value=size, unit="bytes")]
        if size < self._MIN_SIZE:
            return Finding.skip(
                Message.of(
                    "performance.compression.too-small",
                    "The HTML is only {size} bytes; compression is not meaningful.",
                    size=size,
                )
            )

        encodings = {t.strip().lower() for t in (ctx.header("content-encoding") or "").split(",")}
        used = sorted(encodings & _COMPRESSION_TOKENS)
        metrics.append(Metric(name="transfer_bytes", value=ctx.page.transfer_bytes, unit="bytes"))
        if used:
            metrics.append(
                Metric(name="transfer_ratio", value=round(ctx.page.transfer_bytes / size, 2))
            )
            return Finding.passed(
                Message.of(
                    "performance.compression.ok",
                    "The HTML is served with {encodings} compression.",
                    encodings=", ".join(used),
                ),
                metrics=metrics,
            )
        advice = Message.of(
            "performance.compression.advice",
            "Enable gzip or Brotli compression for text responses on the server or CDN.",
        )
        if size > self._FAIL_SIZE:
            return Finding.fail(
                Message.of(
                    "performance.compression.missing-large",
                    "The {size}-byte HTML is served without compression.",
                    size=size,
                ),
                recommendation=advice,
                metrics=metrics,
            )
        return Finding.warn(
            Message.of(
                "performance.compression.missing",
                "The {size}-byte HTML is served without compression.",
                size=size,
            ),
            recommendation=advice,
            metrics=metrics,
        )
