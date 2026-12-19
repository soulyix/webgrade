"""Deprecated tags rule: page should not use deprecated/obsolete HTML tags."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample

# HTML5 obsolete/deprecated tags (per HTML Living Standard)
_DEPRECATED_TAGS: frozenset[str] = frozenset(
    {
        "acronym",
        "applet",
        "basefont",
        "bgsound",
        "big",
        "blink",
        "center",
        "dir",
        "font",
        "frame",
        "frameset",
        "isindex",
        "marquee",
        "nobr",
        "noframes",
        "plaintext",
        "rb",
        "rtc",
        "strike",
        "tt",
        "xmp",
        # Also include commonly used but obsolete
        "listing",
        "multicol",
        "nextid",
        "spacer",
    }
)


class DeprecatedTagsRule(Rule):
    """Page does not use deprecated/obsolete HTML tags."""

    id = "best-practices.deprecated-tags"
    title = "Page avoids deprecated HTML tags"
    category = Category.BEST_PRACTICES
    weight = 1.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        found: list[str] = []
        for tag_name in _DEPRECATED_TAGS:
            elements = ctx.soup.find_all(tag_name)
            if elements:
                for _el in elements:
                    found.append(f"<{tag_name}>")

        metrics = (Metric(name="deprecated_tag_count", value=len(found)),)

        if found:
            return Finding.warn(
                Message.of(
                    "best-practices.deprecated-tags.found",
                    "The page uses {count} deprecated/obsolete HTML tag(s).",
                    count=len(found),
                ),
                recommendation=Message.of(
                    "best-practices.deprecated-tags.advice",
                    "Replace deprecated tags with modern CSS and semantic HTML equivalents.",
                ),
                metrics=metrics,
                evidence=evidence_sample(found),
            )

        return Finding.passed(
            Message.of("best-practices.deprecated-tags.ok", "No deprecated HTML tags were found."),
            metrics=metrics,
        )
