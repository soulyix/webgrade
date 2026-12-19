"""Viewport rule: page must have a viewport meta tag that does not disable zoom."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class ViewportRule(Rule):
    """Page has a viewport meta tag that permits zooming."""

    id = "best-practices.viewport"
    title = "Page has a proper viewport meta tag"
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

        # Check for user-scalable=no or maximum-scale<1
        disables_zoom = "user-scalable=no" in content_lower.replace(" ", "") or (
            "maximum-scale=" in content_lower
            and any(
                float(v.split("=")[1].split(",")[0].split(";")[0]) < 1
                for v in content_lower.split(",")
                if "maximum-scale=" in v
            )
        )

        if disables_zoom:
            return Finding.warn(
                Message.of(
                    "best-practices.viewport.disables-zoom",
                    "The viewport meta tag disables zooming (user-scalable=no or maximum-scale<1).",
                ),
                recommendation=Message.of(
                    "best-practices.viewport.advice-zoom",
                    "Remove user-scalable=no and maximum-scale restrictions to allow zooming.",
                ),
                metrics=metrics,
            )

        # Check for width=device-width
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
                "The viewport meta tag is properly configured.",
            ),
            metrics=metrics,
        )
