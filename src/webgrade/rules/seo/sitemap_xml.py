import xml.etree.ElementTree as ET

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
            return Finding.warn(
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
            # Missing sitemap.xml is a recommendation, not a hard failure
            return Finding.warn(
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

        # Parse XML safely using ElementTree (defusedxml not needed for trusted same-origin)
        try:
            root = ET.fromstring(content)
        except ET.ParseError as e:
            return Finding.warn(
                Message.of(
                    "seo.sitemap-xml.parse-error",
                    "sitemap.xml is not valid XML: {error}",
                    error=str(e),
                ),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-parse-error",
                    "Fix the XML syntax error in sitemap.xml.",
                ),
                metrics=metrics,
                evidence=(content[:500],),
            )

        # Check root element
        tag = root.tag
        # Handle namespaces: {namespace}localname
        if "}" in tag:
            tag = tag.split("}", 1)[1]

        if tag not in ("urlset", "sitemapindex"):
            return Finding.warn(
                Message.of(
                    "seo.sitemap-xml.invalid-root",
                    "sitemap.xml root element is '{tag}', expected 'urlset' or 'sitemapindex'.",
                    tag=tag,
                ),
                recommendation=Message.of(
                    "seo.sitemap-xml.advice-invalid-root",
                    "Ensure sitemap.xml has a valid <urlset> or <sitemapindex> root element.",
                ),
                metrics=metrics,
                evidence=(content[:500],),
            )

        # Count URLs in sitemap
        url_count = 0
        sitemap_count = 0
        if tag == "urlset":
            for child in root:
                child_tag = child.tag
                if "}" in child_tag:
                    child_tag = child_tag.split("}", 1)[1]
                if child_tag == "url":
                    url_count += 1
        elif tag == "sitemapindex":
            for child in root:
                child_tag = child.tag
                if "}" in child_tag:
                    child_tag = child_tag.split("}", 1)[1]
                if child_tag == "sitemap":
                    sitemap_count += 1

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
