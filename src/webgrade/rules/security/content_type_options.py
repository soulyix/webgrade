"""X-Content-Type-Options header rule."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class ContentTypeOptionsRule(Rule):
    """Pages should send X-Content-Type-Options: nosniff to prevent MIME sniffing."""

    id = "security.content-type-options"
    title = "X-Content-Type-Options header is set to nosniff"
    category = Category.SECURITY
    weight = 1.5

    _RECOMMENDED_VALUE: ClassVar[str] = "nosniff"

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        values = ctx.header_values("x-content-type-options")
        advice = Message.of(
            "security.content-type-options.advice",
            "Send 'X-Content-Type-Options: nosniff' to prevent browsers "
            "from MIME-sniffing responses.",
        )

        if not values:
            return Finding.fail(
                Message.of(
                    "security.content-type-options.missing",
                    "The X-Content-Type-Options header is missing.",
                ),
                recommendation=advice,
            )

        value = values[0].lower()
        metrics = (Metric(name="value", value=value),)

        if value != self._RECOMMENDED_VALUE:
            return Finding.warn(
                Message.of(
                    "security.content-type-options.invalid",
                    "X-Content-Type-Options has value '{value}', expected 'nosniff'.",
                    value=values[0],
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(values[0],),
            )

        return Finding.passed(
            Message.of(
                "security.content-type-options.ok", "X-Content-Type-Options is set to nosniff."
            ),
            metrics=metrics,
        )
