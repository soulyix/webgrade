"""Favicon rule: page should have a favicon declared and accessible."""

from urllib.parse import urljoin

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric, ResourceKind
from webgrade.rules.base import Rule


class FaviconRule(Rule):
    """Page declares a favicon and it is accessible.

    The engine fetches the declared favicon href (or /favicon.ico as fallback)
    and makes it available as a resource. If the declared href was not fetched
    (e.g., network error), we do not claim the icon is unreachable.
    """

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

        # Resolve absolute URL from the page's final URL
        favicon_url = (
            urljoin(ctx.final_url, href) if href else urljoin(ctx.final_url, "/favicon.ico")
        )

        # Check if favicon resource was fetched successfully
        favicon_resource = ctx.resource("favicon")
        favicon_checked = favicon_resource is not None
        favicon_accessible = (
            favicon_checked and 200 <= favicon_resource.status_code < 300  # type: ignore[union-attr]
        )

        metrics = (
            Metric(name="has_favicon_link", value=bool(favicon_link)),
            Metric(name="favicon_href", value=href or "none"),
            Metric(name="favicon_url", value=favicon_url),
            Metric(name="favicon_checked", value=favicon_checked),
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

        if not favicon_checked:
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.unchecked",
                    "The declared favicon could not be checked (network error or budget exceeded).",
                ),
                recommendation=Message.of(
                    "best-practices.favicon.advice-unchecked",
                    "Ensure the favicon URL is correct and accessible.",
                ),
                metrics=metrics,
            )

        if not favicon_accessible:
            # favicon_resource is not None here because favicon_accessible is False
            # but favicon_checked is True (otherwise we would have returned earlier)
            assert favicon_resource is not None
            return Finding.warn(
                Message.of(
                    "best-practices.favicon.unreachable",
                    "The declared favicon could not be fetched (status: {status}).",
                    status=favicon_resource.status_code,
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
