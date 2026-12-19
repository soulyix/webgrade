from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class TitleRule(Rule):
    """The page needs a non-empty <title> of reasonable length."""

    id = "seo.title"
    title = "Page has a descriptive <title>"
    category = Category.SEO
    weight = 2.0

    _MIN_LENGTH: ClassVar[int] = 10
    _MAX_LENGTH: ClassVar[int] = 60

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        tag = ctx.soup.select_one("title:not(svg title)")
        text = " ".join(tag.get_text().split()) if tag else ""
        length = len(text)
        metrics = (Metric(name="title_length", value=length, unit="chars"),)
        advice = Message.of(
            "seo.title.advice",
            "Use a unique, descriptive title of {min_length}-{max_length} characters.",
            min_length=self._MIN_LENGTH,
            max_length=self._MAX_LENGTH,
        )
        if not text:
            # Missing title is a failure (critical for SEO)
            return Finding.fail(
                Message.of("seo.title.missing", "The page has no <title> or it is empty."),
                recommendation=advice,
                metrics=metrics,
            )
        if not self._MIN_LENGTH <= length <= self._MAX_LENGTH:
            # Length out of range is a warning (heuristic)
            return Finding.warn(
                Message.of(
                    "seo.title.length-out-of-range",
                    "The title is {length} characters long (recommended: {min}-{max}).",
                    length=length,
                    min=self._MIN_LENGTH,
                    max=self._MAX_LENGTH,
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(text,),
            )
        return Finding.passed(
            Message.of("seo.title.ok", "The title is {length} characters long.", length=length),
            metrics=metrics,
            evidence=(text,),
        )
