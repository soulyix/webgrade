"""Viewport rule: page must have a viewport meta tag with responsive settings."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class ViewportRule(Rule):
    """Page has a viewport meta tag with responsive settings (width=device-width)."""

    id = "best-practices.viewport"
    title = "Page has a responsive viewport meta tag"
    category = Category.BEST_PRACTICES
    weight = 1.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        viewport_tag = ctx.soup.select_one('meta[name="viewport" i]')
        content_raw = viewport_tag.get("content", "") if viewport_tag else ""
        content = " ".join(content_raw) if isinstance(content_raw, list) else str(content_raw)
        content_lower = content.lower()

        metrics = (
            Metric(name="has_viewport", value=bool(viewport_tag)),
            Metric(name="viewport_content", value=content or "none"),
        )

        if not viewport_tag:
            return Finding.fail(
                Message.of(
                    "best-practices.viewport.missing",
                    "The page is missing a viewport meta tag.",
                ),
                recommendation=Message.of(
                    "best-practices.viewport.advice",
                    'Add <meta name="viewport" content="width=device-width, initial-scale=1">.',
                ),
                metrics=metrics,
            )

        # Check for width=device-width (responsive setting)
        has_width_device = "width=device-width" in content_lower.replace(" ", "")

        if not has_width_device:
            return Finding.warn(
                Message.of(
                    "best-practices.viewport.no-device-width",
                    "The viewport meta tag does not set width=device-width.",
                ),
                recommendation=Message.of(
                    "best-practices.viewport.advice-device-width",
                    'Use content="width=device-width, initial-scale=1" for responsive design.',
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of(
                "best-practices.viewport.ok",
                "The viewport meta tag sets width=device-width for responsive design.",
            ),
            metrics=metrics,
        )
