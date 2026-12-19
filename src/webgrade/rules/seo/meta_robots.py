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
        # Check HTML meta robots tag
        tag = ctx.soup.select_one('meta[name="robots" i]')
        html_content = str(tag.get("content", "")).lower().replace(" ", "") if tag else ""

        # Check X-Robots-Tag HTTP header
        x_robots_tags = ctx.header_values("x-robots-tag")
        header_content = ",".join(v.lower().replace(" ", "") for v in x_robots_tags)

        # Combine both sources
        all_directives = []
        if html_content:
            all_directives.extend([d for d in html_content.split(",") if d])
        if header_content:
            all_directives.extend([d for d in header_content.split(",") if d])

        has_noindex = "noindex" in all_directives
        metrics = (Metric(name="has_noindex", value=has_noindex, unit="bool"),)

        if has_noindex:
            # noindex present - could be intentional (e.g., admin pages, staging)
            # Report as warning to review, not automatic failure
            return Finding.warn(
                Message.of(
                    "seo.meta-robots.noindex",
                    "The page has a noindex directive (meta robots or X-Robots-Tag): {directives}.",
                    directives=", ".join(all_directives) if all_directives else "noindex",
                ),
                recommendation=Message.of(
                    "seo.meta-robots.advice-noindex",
                    "Confirm this page should be excluded from search results. "
                    "If it should be indexed, remove the noindex directive.",
                ),
                metrics=metrics,
                evidence=tuple(all_directives),
            )

        # Check for other potentially problematic directives
        problematic = []
        for d in all_directives:
            if d in ("nofollow", "noarchive", "nosnippet", "noimageindex", "notranslate"):
                problematic.append(d)

        if problematic:
            return Finding.warn(
                Message.of(
                    "seo.meta-robots.restrictive",
                    "The page has restrictive robots directives: {directives}",
                    directives=", ".join(problematic),
                ),
                recommendation=Message.of(
                    "seo.meta-robots.advice-restrictive",
                    "Review whether these directives are intentional.",
                ),
                metrics=metrics,
                evidence=tuple(all_directives),
            )

        if all_directives:
            return Finding.passed(
                Message.of(
                    "seo.meta-robots.ok",
                    "The robots directives allow indexing: {content}",
                    content=", ".join(all_directives),
                ),
                metrics=metrics,
                evidence=tuple(all_directives),
            )

        # No robots directives at all - this is fine (defaults to index, follow)
        # But we don't guarantee indexing - that depends on many factors
        return Finding.passed(
            Message.of(
                "seo.meta-robots.no-tag",
                "No robots directives found; page indexable by default "
                "(but indexing is not guaranteed).",
            ),
            metrics=metrics,
        )
