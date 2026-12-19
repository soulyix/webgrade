"""Performance rule: number of subresources."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class SubresourceCountRule(Rule):
    """Total number of subresources should be reasonable."""

    id = "performance.subresource-count"
    title = "Reasonable number of subresources"
    category = Category.PERFORMANCE
    weight = 1.0

    _WARN_COUNT: ClassVar[int] = 50
    _FAIL_COUNT: ClassVar[int] = 100

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        counts = {"script": 0, "stylesheet": 0, "image": 0, "font": 0, "other": 0}

        # Scripts
        for tag in ctx.soup.find_all("script"):
            if tag.get("src"):
                counts["script"] += 1

        # Stylesheets
        for tag in ctx.soup.find_all("link", rel=lambda x: x and "stylesheet" in x):
            if tag.get("href"):
                counts["stylesheet"] += 1

        # Images
        for tag in ctx.soup.find_all("img"):
            if tag.get("src"):
                counts["image"] += 1

        # Fonts (preload/prefetch with as=font)
        for tag in ctx.soup.find_all("link", rel=lambda x: x and "preload" in x):
            if tag.get("as") == "font":
                counts["font"] += 1
        for tag in ctx.soup.find_all("link", rel=lambda x: x and "prefetch" in x):
            if tag.get("as") == "font":
                counts["font"] += 1
        # @font-face in inline styles not counted here (static analysis limitation)

        total = sum(counts.values())

        metrics = (
            Metric(name="total_subresources", value=total, unit="count"),
            Metric(name="scripts", value=counts["script"], unit="count"),
            Metric(name="stylesheets", value=counts["stylesheet"], unit="count"),
            Metric(name="images", value=counts["image"], unit="count"),
            Metric(name="fonts", value=counts["font"], unit="count"),
        )

        evidence = [f"{k}: {v}" for k, v in counts.items() if v > 0]

        if total >= self._FAIL_COUNT:
            return Finding.fail(
                Message.of(
                    "performance.subresource-count.fail",
                    "Page loads {total} subresources "
                    "(scripts: {scripts}, stylesheets: {stylesheets}, "
                    "images: {images}, fonts: {fonts}).",
                    total=total,
                    scripts=counts["script"],
                    stylesheets=counts["stylesheet"],
                    images=counts["image"],
                    fonts=counts["font"],
                ),
                recommendation=Message.of(
                    "performance.subresource-count.advice",
                    "Reduce requests: bundle scripts/stylesheets, "
                    "use sprites/icon fonts, enable HTTP/2 prioritization.",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        if total >= self._WARN_COUNT:
            return Finding.warn(
                Message.of(
                    "performance.subresource-count.warn",
                    "Page loads {total} subresources "
                    "(scripts: {scripts}, stylesheets: {stylesheets}, "
                    "images: {images}, fonts: {fonts}).",
                    total=total,
                    scripts=counts["script"],
                    stylesheets=counts["stylesheet"],
                    images=counts["image"],
                    fonts=counts["font"],
                ),
                recommendation=Message.of(
                    "performance.subresource-count.advice",
                    "Reduce requests: bundle scripts/stylesheets, "
                    "use sprites/icon fonts, enable HTTP/2 prioritization.",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        return Finding.passed(
            Message.of(
                "performance.subresource-count.ok",
                "Page loads {total} subresources "
                "(scripts: {scripts}, stylesheets: {stylesheets}, "
                "images: {images}, fonts: {fonts}).",
                total=total,
                scripts=counts["script"],
                stylesheets=counts["stylesheet"],
                images=counts["image"],
                fonts=counts["font"],
            ),
            metrics=metrics,
        )
