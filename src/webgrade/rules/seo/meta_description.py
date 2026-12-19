from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class MetaDescriptionRule(Rule):
    """Page has a meta description of reasonable length."""

    id = "seo.meta-description"
    title = "Page has a meta description"
    category = Category.SEO
    weight = 1.5

    _MIN: ClassVar[int] = 50
    _MAX: ClassVar[int] = 160

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        tag = ctx.soup.select_one('meta[name="description" i]')
        content = " ".join(str(tag.get("content", "")).split()) if tag else ""
        metrics = (Metric(name="description_length", value=len(content), unit="chars"),)
        advice = Message.of(
            "seo.meta-description.advice",
            "Add a unique description of {min_length}-{max_length} characters.",
            min_length=self._MIN,
            max_length=self._MAX,
        )
        if not content:
            # Missing meta description is a recommendation, not a hard failure
            return Finding.warn(
                Message.of("seo.meta-description.missing", "The page has no meta description."),
                recommendation=advice,
                metrics=metrics,
            )
        if not self._MIN <= len(content) <= self._MAX:
            return Finding.warn(
                Message.of(
                    "seo.meta-description.length-out-of-range",
                    "The description is {length} characters long (recommended: {min}-{max}).",
                    length=len(content),
                    min=self._MIN,
                    max=self._MAX,
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(content,),
            )
        return Finding.passed(
            Message.of("seo.meta-description.ok", "The meta description is present."),
            metrics=metrics,
        )
