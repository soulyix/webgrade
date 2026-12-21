"""Tests for SEO rules."""

import asyncio

import pytest

from helpers import GOOD_HTML, FakeFetcher, make_ctx, make_page
from webgrade.config import AnalysisConfig
from webgrade.engine import AnalysisEngine
from webgrade.models import Status
from webgrade.rules.builtin import build_default_registry
from webgrade.rules.seo.canonical import CanonicalRule
from webgrade.rules.seo.meta_description import MetaDescriptionRule
from webgrade.rules.seo.meta_robots import MetaRobotsRule
from webgrade.rules.seo.open_graph import OpenGraphRule
from webgrade.rules.seo.single_h1 import SingleH1Rule
from webgrade.rules.seo.title import TitleRule


def _page(body: str, head: str = "") -> str:
    return f"<html><head>{head}</head><body>{body}</html>"


# --- MetaDescriptionRule tests ---


@pytest.mark.parametrize(
    ("head", "status"),
    [
        (
            '<meta name="description" '
            'content="This is a good meta description of proper length for testing">',
            Status.PASS,
        ),
        ('<meta name="description" content="Short">', Status.WARN),
        ('<meta name="description" content="' + "x" * 200 + '">', Status.WARN),
        ('<meta name="description" content="">', Status.WARN),  # empty content -> WARN
        ("", Status.WARN),  # missing -> WARN (contextual recommendation)
        ("<title>Only title</title>", Status.WARN),
    ],
)
def test_seo_meta_description(head: str, status: Status) -> None:
    assert MetaDescriptionRule().evaluate(make_ctx(_page("", head))).status is status


def test_meta_description_metrics() -> None:
    head = '<meta name="description" content="Good description here">'
    finding = MetaDescriptionRule().evaluate(make_ctx(_page("", head)))
    assert finding.metrics[0].name == "description_length"
    assert finding.metrics[0].value == len("Good description here")


# --- CanonicalRule tests ---


@pytest.mark.parametrize(
    ("head", "url", "status"),
    [
        (
            '<link rel="canonical" href="https://example.com/page">',
            "https://example.com/page",
            Status.PASS,
        ),
        (
            '<link rel="canonical" href="https://example.com/page/">',
            "https://example.com/page",
            Status.PASS,
        ),
        (
            '<link rel="canonical" href="https://example.com/page">',
            "https://example.com/other",
            Status.WARN,  # mismatch -> WARN
        ),
        (
            '<link rel="canonical" href="/relative">',
            "https://example.com/page",
            Status.WARN,  # relative URL -> WARN
        ),
        (
            '<link rel="canonical" href="">',
            "https://example.com/page",
            Status.WARN,  # empty href -> WARN (not FAIL)
        ),
        ("", "https://example.com/page", Status.WARN),  # missing -> WARN (contextual)
    ],
)
def test_seo_canonical(head: str, url: str, status: Status) -> None:
    assert CanonicalRule().evaluate(make_ctx(_page("", head), url=url)).status is status


def test_canonical_metrics_and_evidence() -> None:
    head = '<link rel="canonical" href="https://example.com/page">'
    finding = CanonicalRule().evaluate(make_ctx(_page("", head), url="https://example.com/page"))
    assert finding.metrics[0].name == "canonical_present"
    assert finding.metrics[0].value is True
    assert finding.evidence[0] == "https://example.com/page"


# --- SingleH1Rule tests ---


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("<h1>Main Heading</h1>", Status.PASS),
        ("<h1>  Spaced  Heading  </h1>", Status.PASS),
        ("<h1></h1>", Status.WARN),
        ("<h2>Only h2</h2>", Status.WARN),  # missing H1 -> WARN (contextual)
        ("<h1>First</h1><h1>Second</h1>", Status.WARN),  # multiple -> WARN
        ("", Status.WARN),  # no H1 -> WARN
        ("<h1>One</h1><h2>Two</h2><h3>Three</h3>", Status.PASS),
    ],
)
def test_seo_single_h1(body: str, status: Status) -> None:
    assert SingleH1Rule().evaluate(make_ctx(_page(body))).status is status


def test_single_h1_evidence() -> None:
    finding = SingleH1Rule().evaluate(make_ctx(_page("<h1>First</h1><h1>Second</h1>")))
    assert finding.metrics[0].name == "h1_count"
    assert finding.metrics[0].value == 2
    assert "First" in finding.evidence
    assert "Second" in finding.evidence


# --- MetaRobotsRule tests ---


@pytest.mark.parametrize(
    ("head", "status"),
    [
        ("", Status.PASS),  # no tag = indexable by default
        ('<meta name="robots" content="index, follow">', Status.PASS),
        ('<meta name="robots" content="noindex">', Status.WARN),  # noindex -> WARN (review)
        ('<meta name="robots" content="noindex, nofollow">', Status.WARN),
        ('<meta name="robots" content="nofollow">', Status.WARN),
        ('<meta name="robots" content="noarchive">', Status.WARN),
        ('<meta name="robots" content="nosnippet">', Status.WARN),
        ('<meta name="robots" content="index, nofollow">', Status.WARN),
    ],
)
def test_seo_meta_robots(head: str, status: Status) -> None:
    assert MetaRobotsRule().evaluate(make_ctx(_page("", head))).status is status


def test_meta_robots_metrics() -> None:
    finding = MetaRobotsRule().evaluate(
        make_ctx(_page("", '<meta name="robots" content="noindex">'))
    )
    assert finding.metrics[0].name == "has_noindex"
    assert finding.metrics[0].value is True


# --- OpenGraphRule tests ---
# og:image is required, og:description is optional


@pytest.mark.parametrize(
    ("head", "status"),
    [
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="website">'
            '<meta property="og:url" content="https://example.com/">'
            '<meta property="og:image" content="https://example.com/img.png">'
            '<meta property="og:description" content="Description">',
            Status.PASS,
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="article">'
            '<meta property="og:url" content="https://example.com/">'
            '<meta property="og:image" content="https://example.com/img.png">'
            '<meta property="og:description" content="Description">',
            Status.PASS,
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="website">'
            '<meta property="og:url" content="https://example.com/">'
            '<meta property="og:description" content="Description">',
            Status.WARN,  # missing og:image (required)
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="website">'
            '<meta property="og:url" content="https://example.com/">',
            Status.WARN,  # missing og:image (required)
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="website">'
            '<meta property="og:url" content="https://example.com/">'
            '<meta property="og:image" content="https://example.com/img.png">',
            Status.PASS,  # og:image present, og:description optional
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="invalid-type">'
            '<meta property="og:url" content="https://example.com/">'
            '<meta property="og:image" content="https://example.com/img.png">'
            '<meta property="og:description" content="Description">',
            Status.WARN,
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="website">'
            '<meta property="og:url" content="https://other.com/">'
            '<meta property="og:image" content="https://example.com/img.png">'
            '<meta property="og:description" content="Description">',
            Status.WARN,
        ),
        (
            '<meta property="og:title" content="Title">'
            '<meta property="og:type" content="website">'
            '<meta property="og:image" content="https://example.com/img.png">',
            Status.WARN,  # missing og:url (required)
        ),
        ("", Status.WARN),  # all required missing
    ],
)
def test_seo_open_graph(head: str, status: Status) -> None:
    assert (
        OpenGraphRule().evaluate(make_ctx(_page("", head), url="https://example.com/")).status
        is status
    )


def test_open_graph_metrics() -> None:
    head = (
        '<meta property="og:title" content="Title">'
        '<meta property="og:type" content="website">'
        '<meta property="og:url" content="https://example.com/">'
        '<meta property="og:image" content="https://example.com/img.png">'
        '<meta property="og:description" content="Description">'
    )
    finding = OpenGraphRule().evaluate(make_ctx(_page("", head)))
    assert finding.metrics[0].name == "og_tags_present"
    assert finding.metrics[0].value == 5
    assert finding.metrics[1].name == "og_tags_missing_required"
    assert finding.metrics[1].value == 0
    assert finding.metrics[2].name == "og_has_image"
    assert finding.metrics[2].value is True
    assert finding.metrics[3].name == "og_has_description"
    assert finding.metrics[3].value is True  # og:description present


def test_open_graph_missing_image_is_required() -> None:
    head = (
        '<meta property="og:title" content="Title">'
        '<meta property="og:type" content="website">'
        '<meta property="og:url" content="https://example.com/">'
        '<meta property="og:description" content="Description">'
    )
    finding = OpenGraphRule().evaluate(make_ctx(_page("", head), url="https://example.com/"))
    assert finding.status is Status.WARN
    assert finding.message.code == "seo.open-graph.missing-required"
    assert "og:image" in str(finding.message.params["missing"])
    assert finding.recommendation is not None
    assert "og:image" in finding.recommendation.text
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["og_tags_missing_required"] == 1


# --- RobotsTxtRule tests ---


def test_robots_txt_missing_404() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    # robots.txt returns 404
    robots_page = make_page(
        "Not Found",
        url="https://example.com/robots.txt",
        status=404,
        content_type="text/plain",
    )
    fetcher = FakeFetcher(
        {"https://example.com/": page, "https://example.com/robots.txt": robots_page}
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.robots-txt")
        assert result.status is Status.WARN  # missing -> WARN (contextual)
        assert result.message.code == "seo.robots-txt.missing"
        metrics = {m.name: m.value for m in result.metrics}
        assert metrics["robots_txt_size"] == 0

    asyncio.run(run())


def test_robots_txt_present() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    robots_page = make_page(
        "User-agent: *\nDisallow:",
        url="https://example.com/robots.txt",
        content_type="text/plain",
    )
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/robots.txt": robots_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.robots-txt")
        assert result.status is Status.PASS
        assert result.message.code == "seo.robots-txt.ok"

    asyncio.run(run())


def test_robots_txt_empty() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    robots_page = make_page("", url="https://example.com/robots.txt", content_type="text/plain")
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/robots.txt": robots_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.robots-txt")
        assert result.status is Status.WARN
        assert result.message.code == "seo.robots-txt.empty"

    asyncio.run(run())


# --- SitemapXmlRule tests ---


def test_sitemap_xml_missing_404() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    sitemap_page = make_page(
        "Not Found",
        url="https://example.com/sitemap.xml",
        status=404,
        content_type="application/xml",
    )
    fetcher = FakeFetcher(
        {"https://example.com/": page, "https://example.com/sitemap.xml": sitemap_page}
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.sitemap-xml")
        assert result.status is Status.WARN  # missing -> WARN (contextual)
        assert result.message.code == "seo.sitemap-xml.missing"
        metrics = {m.name: m.value for m in result.metrics}
        assert metrics["sitemap_xml_size"] == 0

    asyncio.run(run())


def test_sitemap_xml_valid() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    sitemap_content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://example.com/</loc></url>"
        "<url><loc>https://example.com/about</loc></url>"
        "</urlset>"
    )
    sitemap_page = make_page(
        sitemap_content,
        url="https://example.com/sitemap.xml",
        content_type="application/xml",
    )
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/sitemap.xml": sitemap_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.sitemap-xml")
        assert result.status is Status.PASS
        assert result.message.code == "seo.sitemap-xml.ok"
        # Check metrics include entry count
        metrics = {m.name: m.value for m in result.metrics}
        assert metrics["sitemap_entries"] == 2

    asyncio.run(run())


def test_sitemap_xml_empty() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    sitemap_page = make_page(
        "", url="https://example.com/sitemap.xml", content_type="application/xml"
    )
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/sitemap.xml": sitemap_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.sitemap-xml")
        assert result.status is Status.WARN
        assert result.message.code == "seo.sitemap-xml.empty"

    asyncio.run(run())


def test_sitemap_xml_invalid() -> None:
    page = make_page(GOOD_HTML, url="https://example.com/")
    sitemap_page = make_page(
        "<html>not a sitemap</html>",
        url="https://example.com/sitemap.xml",
        content_type="application/xml",
    )
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/sitemap.xml": sitemap_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.sitemap-xml")
        assert result.status is Status.WARN
        assert result.message.code == "seo.sitemap-xml.invalid-root"

    asyncio.run(run())


def test_sitemap_xml_valid_with_namespace() -> None:
    """Test sitemap with namespace is parsed correctly."""
    page = make_page(GOOD_HTML, url="https://example.com/")
    sitemap_content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://example.com/</loc></url>"
        "</urlset>"
    )
    sitemap_page = make_page(
        sitemap_content,
        url="https://example.com/sitemap.xml",
        content_type="application/xml",
    )
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/sitemap.xml": sitemap_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.sitemap-xml")
        assert result.status is Status.PASS
        metrics = {m.name: m.value for m in result.metrics}
        assert metrics["sitemap_entries"] == 1

    asyncio.run(run())


def test_sitemap_xml_sitemapindex() -> None:
    """Test sitemapindex is parsed correctly."""
    page = make_page(GOOD_HTML, url="https://example.com/")
    sitemap_content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<sitemap><loc>https://example.com/sitemap1.xml</loc></sitemap>"
        "<sitemap><loc>https://example.com/sitemap2.xml</loc></sitemap>"
        "</sitemapindex>"
    )
    sitemap_page = make_page(
        sitemap_content,
        url="https://example.com/sitemap.xml",
        content_type="application/xml",
    )
    fetcher = FakeFetcher(
        {
            "https://example.com/": page,
            "https://example.com/sitemap.xml": sitemap_page,
        }
    )

    async def run() -> None:
        engine = AnalysisEngine(build_default_registry(), fetcher, AnalysisConfig())
        report = await engine.analyze("https://example.com/")
        result = next(r for r in report.results if r.rule_id == "seo.sitemap-xml")
        assert result.status is Status.PASS
        metrics = {m.name: m.value for m in result.metrics}
        assert metrics["sitemap_entries"] == 2

    asyncio.run(run())


# --- Message code namespace validation ---


def test_all_seo_rules_have_namespaced_codes() -> None:
    rules_and_ctxs = [
        (TitleRule(), make_ctx(_page("", "<title>Hi</title>"))),
        (TitleRule(), make_ctx(_page(""))),
        (TitleRule(), make_ctx(GOOD_HTML)),
        (MetaDescriptionRule(), make_ctx(_page("", '<meta name="description" content="x">'))),
        (MetaDescriptionRule(), make_ctx(_page(""))),
        (
            MetaDescriptionRule(),
            make_ctx(_page("", '<meta name="description" content="Good description here">')),
        ),
        (
            CanonicalRule(),
            make_ctx(
                _page("", '<link rel="canonical" href="/relative">'), url="https://example.com/"
            ),
        ),
        (CanonicalRule(), make_ctx(_page(""), url="https://example.com/")),
        (
            CanonicalRule(),
            make_ctx(
                _page("", '<link rel="canonical" href="https://example.com/">'),
                url="https://example.com/",
            ),
        ),
        (SingleH1Rule(), make_ctx(_page("<h1>One</h1><h1>Two</h1>"))),
        (SingleH1Rule(), make_ctx(_page(""))),
        (SingleH1Rule(), make_ctx(_page("<h1>Single</h1>"))),
        (MetaRobotsRule(), make_ctx(_page("", '<meta name="robots" content="noindex">'))),
        (MetaRobotsRule(), make_ctx(_page("", '<meta name="robots" content="nofollow">'))),
        (MetaRobotsRule(), make_ctx(_page(""))),
        (OpenGraphRule(), make_ctx(_page(""), url="https://example.com/")),
        (
            OpenGraphRule(),
            make_ctx(
                _page(
                    '<meta property="og:title" content="T">'
                    '<meta property="og:type" content="website">'
                    '<meta property="og:url" content="https://example.com/">'
                    '<meta property="og:description" content="D">'
                ),
                url="https://example.com/",
            ),
        ),
    ]

    for rule, ctx in rules_and_ctxs:
        finding = rule.evaluate(ctx)
        assert finding.message.code.startswith(rule.id + ".")
        if finding.recommendation is not None:
            assert finding.recommendation.code.startswith(rule.id + ".")


# --- Existing title rule still works ---


@pytest.mark.parametrize(
    ("head", "status"),
    [
        ("<title>Good title length</title>", Status.PASS),
        ("<title>Hi</title>", Status.WARN),
        ("<title>" + "x" * 80 + "</title>", Status.WARN),
        ("<title>   </title>", Status.FAIL),
        ("", Status.FAIL),
        ("<svg><title>Icon</title></svg>", Status.FAIL),
    ],
)
def test_seo_title_existing(head: str, status: Status) -> None:
    assert TitleRule().evaluate(make_ctx(_page("", head))).status is status
