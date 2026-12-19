"""Check that viewport meta tag doesn't block zoom."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class ViewportRule(Rule):
    """Viewport meta tag allows user scaling (zoom) up to 200% per WCAG 1.4.4."""

    id = "accessibility.viewport"
    title = "Viewport allows zoom"
    category = Category.ACCESSIBILITY
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        viewport_meta = ctx.soup.find("meta", attrs={"name": "viewport"})
        if not viewport_meta:
            # Missing viewport is also checked in best-practices.viewport
            # Here we just note it for accessibility context
            return Finding.warn(
                Message.of(
                    "accessibility.viewport.missing",
                    "No viewport meta tag found (page may not scale properly on mobile).",
                ),
                recommendation=Message.of(
                    "accessibility.viewport.advice-missing",
                    'Add <meta name="viewport" content="width=device-width, initial-scale=1">.',
                ),
                metrics=(Metric(name="has_viewport", value=False),),
            )

        content = str(viewport_meta.get("content", "")).lower()
        content_compact = content.replace(" ", "")
        metrics = (Metric(name="has_viewport", value=True),)

        # Check for user-scalable=no
        if "user-scalable=no" in content_compact:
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

        # Check maximum-scale (WCAG 1.4.4: text resizable up to 200% without
        # loss of content/function). maximum-scale < 2.0 blocks 200% zoom.
        max_scale_match = re.search(r"maximum-scale\s*=\s*([\d.]+)", content)
        if max_scale_match:
            try:
                max_scale = float(max_scale_match.group(1))
                if max_scale < 2.0:
                    return Finding.fail(
                        Message.of(
                            "accessibility.viewport.max-scale-low",
                            "Viewport maximum-scale is {scale}, blocking zoom beyond {pct}%.",
                            scale=max_scale,
                            pct=int(max_scale * 100),
                        ),
                        recommendation=Message.of(
                            "accessibility.viewport.advice-max-scale",
                            "Set maximum-scale to at least 2.0 or remove it to allow 200% zoom.",
                        ),
                        metrics=metrics,
                        evidence=(content,),
                    )
            except ValueError:
                pass  # Ignore malformed maximum-scale values

        # Check minimum-scale (can also block zoom if > 1)
        min_scale_match = re.search(r"minimum-scale\s*=\s*([\d.]+)", content)
        if min_scale_match:
            try:
                min_scale = float(min_scale_match.group(1))
                if min_scale > 1.0:
                    return Finding.warn(
                        Message.of(
                            "accessibility.viewport.min-scale-high",
                            "Viewport minimum-scale is {scale}, preventing zoom out.",
                            scale=min_scale,
                        ),
                        recommendation=Message.of(
                            "accessibility.viewport.advice-min-scale",
                            "Set minimum-scale to 1.0 or remove it.",
                        ),
                        metrics=metrics,
                        evidence=(content,),
                    )
            except ValueError:
                pass

        return Finding.passed(
            Message.of(
                "accessibility.viewport.ok",
                "Viewport allows user zoom (static analysis cannot guarantee 200% zoom works).",
            ),
            metrics=metrics,
        )
