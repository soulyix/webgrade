"""Check that the page has a valid <html lang> attribute."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class HtmlLangRule(Rule):
    """Page declares a valid language via <html lang="...">."""

    id = "accessibility.html-lang"
    title = "Page declares a language"
    category = Category.ACCESSIBILITY
    weight = 2.0

    _VALID_LANG_PATTERN: ClassVar[str] = r"^[a-z]{2,3}(-[A-Z]{2}|-[a-z]{4}|-[A-Za-z]{4})?$"

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        html_tag = ctx.soup.find("html")
        if not html_tag:
            return Finding.fail(
                Message.of(
                    "accessibility.html-lang.no-html-tag",
                    "No <html> tag found on the page.",
                ),
                recommendation=Message.of(
                    "accessibility.html-lang.advice-no-html",
                    'Add an <html lang="..."> tag with a valid BCP 47 language code.',
                ),
                metrics=(Metric(name="has_html_tag", value=False),),
            )

        lang = html_tag.get("lang")
        metrics = (Metric(name="has_lang_attr", value=bool(lang)),)

        if not lang:
            return Finding.fail(
                Message.of(
                    "accessibility.html-lang.missing",
                    "The <html> tag has no lang attribute.",
                ),
                recommendation=Message.of(
                    "accessibility.html-lang.advice-missing",
                    'Add a lang attribute with a valid BCP 47 language code (e.g., lang="en").',
                ),
                metrics=metrics,
            )

        lang_value = str(lang).strip()
        if not lang_value:
            return Finding.fail(
                Message.of(
                    "accessibility.html-lang.empty",
                    "The lang attribute is empty.",
                ),
                recommendation=Message.of(
                    "accessibility.html-lang.advice-empty",
                    'Set lang to a valid BCP 47 language code (e.g., lang="en").',
                ),
                metrics=metrics,
                evidence=(lang_value,),
            )

        # Basic BCP 47 validation (simplified: 2-3 letter language, optional region/script)
        import re

        if not re.match(self._VALID_LANG_PATTERN, lang_value):
            return Finding.warn(
                Message.of(
                    "accessibility.html-lang.suspicious",
                    'The lang value "{lang}" may not be a valid BCP 47 code.',
                    lang=lang_value,
                ),
                recommendation=Message.of(
                    "accessibility.html-lang.advice-suspicious",
                    'Use a standard language code like "en", "en-US", "zh-Hans".',
                ),
                metrics=metrics,
                evidence=(lang_value,),
            )

        return Finding.passed(
            Message.of(
                "accessibility.html-lang.ok",
                "The page declares language: {lang}.",
                lang=lang_value,
            ),
            metrics=metrics,
        )
