from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric, ResourceKind
from webgrade.rules.base import Rule


class SitemapXmlRule(Rule):
    """Site has a sitemap.xml file."""

    id = "seo.sitemap-xml"
    title = "Site has a sitemap.xml file"
    category = Category.SEO
    weight = 1.0
    required_resources = frozenset({ResourceKind.SITEMAP_XML})

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        sitemap = ctx.resource(ResourceKind.SITEMAP_XML)
        metrics = (
            Metric(
                name="sitemap_xml_status",
                value=sitemap.status_code if sitemap else 0,
                unit="status",
            ),
            Metric(
                name="sitemap_xml_size",
                value=len(sitemap.body) if sitemap else 0,
                unit="bytes",
            ),
        )

        if sitemap is None:
            return Finding.fail(
                Message.of(
                    "seo.sitemap-xml.unavailable",
                    "Could not fetch sitemap.xml (network error).",
                ),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-unavailable",
                    "Ensure sitemap.xml is accessible at the site root.",
                ),
                metrics=metrics,
            )

        if sitemap.status_code == 404:
            return Finding.fail(
                Message.of(
                    "seo.sitemap-xml.missing",
                    "The site has no sitemap.xml (404).",
                ),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-missing",
                    "Publish a sitemap.xml file at the site root to help crawlers discover pages.",
                ),
                metrics=metrics,
            )

        if sitemap.status_code >= 400:
            return Finding.warn(
                Message.of(
                    "seo.sitemap-xml.error",
                    "sitemap.xml returned HTTP {status_code}.",
                    status_code=sitemap.status_code,
                ),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-error",
                    "Ensure sitemap.xml returns a 2xx status.",
                ),
                metrics=metrics,
            )

        # Check if it's valid XML with urlset or sitemapindex
        content = sitemap.text.strip()
        if not content:
            return Finding.warn(
                Message.of("seo.sitemap-xml.empty", "sitemap.xml exists but is empty."),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-empty",
                    "Add valid sitemap content with <urlset> or <sitemapindex>.",
                ),
                metrics=metrics,
            )

        # Quick check for valid sitemap structure
        content_lower = content.lower()
        has_urlset = "<urlset" in content_lower
        has_sitemapindex = "<sitemapindex" in content_lower

        if not (has_urlset or has_sitemapindex):
            return Finding.warn(
                Message.of(
                    "seo.sitemap-xml.invalid",
                    "sitemap.xml does not appear to be a valid sitemap "
                    "(missing urlset/sitemapindex).",
                ),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-invalid",
                    "Ensure sitemap.xml has a valid <urlset> or <sitemapindex> root element.",
                ),
                metrics=metrics,
                evidence=(content[:500],),
            )

        # Count URLs in sitemap (rough estimate)
        url_count = content_lower.count("<url>")
        sitemap_count = content_lower.count("<sitemap>")
        total_entries = url_count + sitemap_count

        metrics_with_entries = (
            *metrics,
            Metric(name="sitemap_entries", value=total_entries, unit="count"),
        )

        if total_entries == 0:
            return Finding.warn(
                Message.of("seo.sitemap-xml.no-entries", "sitemap.xml has no URL entries."),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-no-entries",
                    "Add <url> entries to the sitemap.",
                ),
                metrics=metrics_with_entries,
                evidence=(content[:500],),
            )

        return Finding.passed(
            Message.of(
                "seo.sitemap-xml.ok",
                "sitemap.xml is present with {count} entries.",
                count=total_entries,
            ),
            metrics=metrics_with_entries,
            evidence=(content[:500],),
        )
