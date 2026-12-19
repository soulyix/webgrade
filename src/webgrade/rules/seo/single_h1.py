from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class SingleH1Rule(Rule):
    """Page has exactly one <h1> element."""

    id = "seo.single-h1"
    title = "Page has exactly one <h1>"
    category = Category.SEO
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        h1_tags = ctx.soup.find_all("h1")
        count = len(h1_tags)
        metrics = (Metric(name="h1_count", value=count, unit="count"),)

        if count == 0:
            return Finding.fail(
                Message.of("seo.single-h1.missing", "The page has no <h1> element."),
                recommendation=Message.of(
                    "seo.single-h1.advice-missing",
                    "Add exactly one <h1> element describing the page's main topic.",
                ),
                metrics=metrics,
            )

        if count > 1:
            # Collect the text of each h1 for evidence
            h1_texts = [" ".join(h.get_text().split()) for h in h1_tags]
            return Finding.warn(
                Message.of(
                    "seo.single-h1.multiple",
                    "The page has {count} <h1> elements; expected exactly one.",
                    count=count,
                ),
                recommendation=Message.of(
                    "seo.single-h1.advice-multiple",
                    "Use exactly one <h1> for the main heading; use <h2>-<h6> for subheadings.",
                ),
                metrics=metrics,
                evidence=tuple(h1_texts),
            )

        # Exactly one h1 - check it's not empty
        h1_text = " ".join(h1_tags[0].get_text().split())
        if not h1_text:
            return Finding.warn(
                Message.of("seo.single-h1.empty", "The <h1> element is empty."),
                recommendation=Message.of(
                    "seo.single-h1.advice-empty",
                    "Provide descriptive text in the <h1> element.",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of("seo.single-h1.ok", "The page has exactly one <h1> element."),
            metrics=metrics,
            evidence=(h1_text,),
        )
