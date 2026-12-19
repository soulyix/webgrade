"""Check that viewport meta tag doesn't block zoom."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class ViewportRule(Rule):
    """Viewport meta tag allows user scaling (zoom)."""

    id = "accessibility.viewport"
    title = "Viewport allows zoom"
    category = Category.ACCESSIBILITY
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        viewport_meta = ctx.soup.find("meta", attrs={"name": "viewport"})
        if not viewport_meta:
            return Finding.warn(
                Message.of(
                    "accessibility.viewport.missing",
                    "No viewport meta tag found.",
                ),
                recommendation=Message.of(
                    "accessibility.viewport.advice-missing",
                    'Add <meta name="viewport" content="width=device-width, initial-scale=1">.',
                ),
                metrics=(Metric(name="has_viewport", value=False),),
            )

        content = str(viewport_meta.get("content", "")).lower()
        metrics = (Metric(name="has_viewport", value=True),)

        # Check for user-scalable=no or maximum-scale < 1
        if "user-scalable=no" in content.replace(" ", ""):
            return Finding.fail(
                Message.of(
                    "accessibility.viewport.user-scalable-no",
                    "Viewport disables user scaling (user-scalable=no).",
                ),
                recommendation=Message.of(
                    "accessibility.viewport.advice-user-scalable",
                    "Remove user-scalable=no or set user-scalable=yes to allow zoom.",
                ),
                metrics=metrics,
                evidence=(content,),
            )

        # Check maximum-scale
        import re

        max_scale_match = re.search(r"maximum-scale\s*=\s*([\d.]+)", content)
        if max_scale_match:
            try:
                max_scale = float(max_scale_match.group(1))
                if max_scale < 1.0:
                    return Finding.fail(
                        Message.of(
                            "accessibility.viewport.max-scale-low",
                            "Viewport maximum-scale is {scale}, blocking zoom.",
                            scale=max_scale,
                        ),
                        recommendation=Message.of(
                            "accessibility.viewport.advice-max-scale",
                            "Set maximum-scale to at least 1.0 or remove it.",
                        ),
                        metrics=metrics,
                        evidence=(content,),
                    )
            except ValueError:
                pass

        # Check for width=device-width (best practice)
        if "width=device-width" not in content.replace(" ", ""):
            return Finding.warn(
                Message.of(
                    "accessibility.viewport.no-device-width",
                    "Viewport does not set width=device-width.",
                ),
                recommendation=Message.of(
                    "accessibility.viewport.advice-device-width",
                    'Use content="width=device-width, initial-scale=1".',
                ),
                metrics=metrics,
                evidence=(content,),
            )

        return Finding.passed(
            Message.of(
                "accessibility.viewport.ok",
                "Viewport allows user zoom.",
            ),
            metrics=metrics,
        )
