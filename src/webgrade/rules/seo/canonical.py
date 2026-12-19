from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class CanonicalRule(Rule):
    """Page has a valid canonical link."""

    id = "seo.canonical"
    title = "Page has a canonical URL"
    category = Category.SEO
    weight = 1.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        tag = ctx.soup.select_one('link[rel="canonical" i]')
        href_raw = tag.get("href", "") if tag else ""
        href = str(href_raw).strip()
        metrics = (Metric(name="canonical_present", value=bool(href), unit="bool"),)

        if not href:
            # Missing canonical is a recommendation, not a hard failure
            return Finding.warn(
                Message.of("seo.canonical.missing", "The page has no canonical link."),
                recommendation=Message.of(
                    "seo.canonical.advice-missing",
                    'Add a <link rel="canonical" href="..."> pointing to the preferred URL.',
                ),
                metrics=metrics,
            )

        # Basic validation: should be an absolute URL
        if not (href.startswith("http://") or href.startswith("https://")):
            return Finding.warn(
                Message.of(
                    "seo.canonical.not-absolute",
                    "The canonical URL is not absolute: {href}",
                    href=href,
                ),
                recommendation=Message.of(
                    "seo.canonical.advice-not-absolute",
                    "Use an absolute URL in the canonical link.",
                ),
                metrics=metrics,
                evidence=(href,),
            )

        # Check if canonical matches the final URL (normalized)
        # A differing canonical is not necessarily wrong (e.g., parameterized URLs,
        # AMP pages, paginated series). Treat as a warning to review.
        from urllib.parse import urlparse

        try:
            canonical_parsed = urlparse(href)
            final_parsed = urlparse(ctx.final_url)

            # Compare scheme, netloc, and path (ignore query/fragment for canonical comparison)
            canonical_normalized = (
                canonical_parsed.scheme,
                canonical_parsed.netloc.lower(),
                canonical_parsed.path.rstrip("/"),
            )
            final_normalized = (
                final_parsed.scheme,
                final_parsed.netloc.lower(),
                final_parsed.path.rstrip("/"),
            )

            if canonical_normalized != final_normalized:
                return Finding.warn(
                    Message.of(
                        "seo.canonical.mismatch",
                        "The canonical URL ({href}) differs from the page URL.",
                        href=href,
                    ),
                    recommendation=Message.of(
                        "seo.canonical.advice-mismatch",
                        "Review whether the canonical URL intentionally differs (e.g., for "
                        "AMP, pagination, or parameter consolidation). If unintentional, "
                        "align it with the page's actual URL.",
                    ),
                    metrics=metrics,
                    evidence=(href, ctx.final_url),
                )
        except Exception:
            # If parsing fails, just warn
            return Finding.warn(
                Message.of(
                    "seo.canonical.unparsable",
                    "The canonical URL could not be parsed: {href}",
                    href=href,
                ),
                recommendation=Message.of(
                    "seo.canonical.advice-unparsable",
                    "Use a valid absolute URL in the canonical link.",
                ),
                metrics=metrics,
                evidence=(href,),
            )

        return Finding.passed(
            Message.of("seo.canonical.ok", "The canonical URL is present and matches the page."),
            metrics=metrics,
            evidence=(href,),
        )
