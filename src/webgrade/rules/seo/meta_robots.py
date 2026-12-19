from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class MetaRobotsRule(Rule):
    """Page does not have a noindex meta robots directive (unless intentionally hidden)."""

    id = "seo.meta-robots"
    title = "Page is indexable (no noindex)"
    category = Category.SEO
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        tag = ctx.soup.select_one('meta[name="robots" i]')
        content = str(tag.get("content", "")).lower().replace(" ", "") if tag else ""
        metrics = (Metric(name="has_noindex", value="noindex" in content, unit="bool"),)

        if "noindex" in content:
            # Check if it's the only directive or combined
            directives = [d for d in content.split(",") if d]
            return Finding.fail(
                Message.of(
                    "seo.meta-robots.noindex",
                    "The page has a meta robots noindex directive ({directives}).",
                    directives=", ".join(directives) if directives else "noindex",
                ),
                recommendation=Message.of(
                    "seo.meta-robots.advice-noindex",
                    "Remove the noindex directive unless the page should be "
                    "excluded from search results.",
                ),
                metrics=metrics,
                evidence=(content,) if content else (),
            )

        # Check for other potentially problematic directives
        problematic = []
        if "nofollow" in content:
            problematic.append("nofollow")
        if "noarchive" in content:
            problematic.append("noarchive")
        if "nosnippet" in content:
            problematic.append("nosnippet")

        if problematic:
            return Finding.warn(
                Message.of(
                    "seo.meta-robots.restrictive",
                    "The page has restrictive meta robots directives: {directives}",
                    directives=", ".join(problematic),
                ),
                recommendation=Message.of(
                    "seo.meta-robots.advice-restrictive",
                    "Review whether these directives are intentional.",
                ),
                metrics=metrics,
                evidence=(content,),
            )

        if content:
            return Finding.passed(
                Message.of(
                    "seo.meta-robots.ok",
                    "The meta robots tag allows indexing: {content}",
                    content=content,
                ),
                metrics=metrics,
                evidence=(content,),
            )

        # No meta robots tag at all - this is fine (defaults to index, follow)
        return Finding.passed(
            Message.of(
                "seo.meta-robots.no-tag",
                "No meta robots tag; page is indexable by default.",
            ),
            metrics=metrics,
        )
