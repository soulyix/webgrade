"""Viewport rule: page must have a viewport meta tag that does not disable zoom."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

_MAX_SCALE_PATTERN: re.Pattern[str] = re.compile(r"maximum-scale\s*=\s*([\d.]+)", re.IGNORECASE)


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

        # Check for user-scalable=no
        if "user-scalable=no" in content_lower.replace(" ", ""):
            return Finding.warn(
                Message.of(
                    "best-practices.viewport.disables-zoom",
                    "The viewport meta tag disables zooming (user-scalable=no).",
                ),
                recommendation=Message.of(
                    "best-practices.viewport.advice-user-scalable",
                    "Remove user-scalable=no or set user-scalable=yes to allow zoom.",
                ),
                metrics=metrics,
            )

        # Check maximum-scale (ignore malformed values)
        max_scale_match = _MAX_SCALE_PATTERN.search(content_lower)
        if max_scale_match:
            try:
                max_scale = float(max_scale_match.group(1))
                if max_scale < 1.0:
                    return Finding.warn(
                        Message.of(
                            "best-practices.viewport.max-scale-low",
                            "Viewport maximum-scale is {scale}, blocking zoom.",
                            scale=max_scale,
                        ),
                        recommendation=Message.of(
                            "best-practices.viewport.advice-max-scale",
                            "Set maximum-scale to at least 1.0 or remove it.",
                        ),
                        metrics=metrics,
                    )
            except ValueError:
                pass  # Ignore malformed maximum-scale values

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
