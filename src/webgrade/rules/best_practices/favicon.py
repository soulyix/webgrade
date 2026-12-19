"""Favicon rule: page should have a favicon declared and accessible."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric, ResourceKind
from webgrade.rules.base import Rule


class FaviconRule(Rule):
    """Page declares a favicon and it is accessible."""

    id = "best-practices.favicon"
    title = "Page has a valid favicon"
    category = Category.BEST_PRACTICES
    weight = 1.0
    required_resources = frozenset({ResourceKind.FAVICON})

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        # Check for favicon link in HTML
        favicon_link = ctx.soup.select_one('link[rel~="icon" i]')
        href_raw = favicon_link.get("href", "") if favicon_link else ""
        href = " ".join(href_raw) if isinstance(href_raw, list) else str(href_raw)
        href = href.strip()

        # Check if favicon resource was fetched successfully
        favicon_resource = ctx.resource(ResourceKind.FAVICON)
        favicon_accessible = (
            favicon_resource is not None and 200 <= favicon_resource.status_code < 300
        )

        metrics = (
            Metric(name="has_favicon_link", value=bool(favicon_link)),
            Metric(name="favicon_href", value=href or "none"),
            Metric(name="favicon_accessible", value=favicon_accessible),
        )

        if not favicon_link:
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.missing-link",
                    "The page does not declare a favicon link.",
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-link",
                    'Add <link rel="icon" href="/favicon.ico"> (or .png/.svg) in the <head>.',
                ),
                metrics=metrics,
            )

        if not favicon_accessible:
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.unreachable",
                    "The declared favicon could not be fetched (status: {status}).",
                    status=favicon_resource.status_code if favicon_resource else "unknown",
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-unreachable",
                    "Ensure the favicon URL is correct and returns 2xx.",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of("best-practices.favicon.ok", "The page has a valid, accessible favicon."),
            metrics=metrics,
        )
