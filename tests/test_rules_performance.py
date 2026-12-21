"""Tests for performance rules."""

import gzip

import pytest

from helpers import GOOD_HTML, LARGE_HTML, make_ctx
from webgrade.models import Status
from webgrade.rules.performance.cache_headers import CacheHeadersRule
from webgrade.rules.performance.compression import CompressionRule
from webgrade.rules.performance.html_size import HtmlSizeRule
from webgrade.rules.performance.inline_size import InlineSizeRule
from webgrade.rules.performance.lazy_loading import LazyLoadingRule
from webgrade.rules.performance.render_blocking import RenderBlockingRule
from webgrade.rules.performance.response_timing import ResponseTimingRule
from webgrade.rules.performance.subresource_count import SubresourceCountRule


def _page(body: str, head: str = "") -> str:
    return f"<html><head>{head}</head><body>{body}</body></html>"


# --- ResponseTimingRule ---
# Updated thresholds: headers_warn=600, headers_fail=1500, total_warn=2000, total_fail=4000


@pytest.mark.parametrize(
    ("headers_ms", "total_ms", "status"),
    [
        (50, 100, Status.PASS),
        (600, 400, Status.WARN),  # headers at warn threshold
        (700, 400, Status.WARN),  # headers warn
        (50, 2000, Status.WARN),  # total at warn threshold
        (50, 2500, Status.WARN),  # total warn
        (1500, 1000, Status.FAIL),  # headers fail
        (50, 4000, Status.FAIL),  # total fail
        (2000, 5000, Status.FAIL),  # both fail
    ],
)
def test_response_timing(headers_ms: float, total_ms: float, status: Status) -> None:
    ctx = make_ctx(GOOD_HTML, headers_ms=headers_ms, total_ms=total_ms)
    assert ResponseTimingRule().evaluate(ctx).status is status


def test_response_timing_metrics() -> None:
    ctx = make_ctx(GOOD_HTML, headers_ms=123.4, total_ms=567.8)
    finding = ResponseTimingRule().evaluate(ctx)
    names = {m.name: m.value for m in finding.metrics}
    assert names == {"headers_ms": 123.4, "total_ms": 567.8}


# --- HtmlSizeRule ---


def test_html_size_skip_small() -> None:
    ctx = make_ctx(GOOD_HTML)
    assert HtmlSizeRule().evaluate(ctx).status is Status.PASS


def test_html_size_warn() -> None:
    # Create HTML around 75KB
    body = "<p>" + "x" * 75_000 + "</p>"
    ctx = make_ctx(_page(body))
    assert HtmlSizeRule().evaluate(ctx).status is Status.WARN


def test_html_size_fail() -> None:
    # Create HTML around 200KB
    body = "<p>" + "x" * 200_000 + "</p>"
    ctx = make_ctx(_page(body))
    assert HtmlSizeRule().evaluate(ctx).status is Status.FAIL


def test_html_size_metrics() -> None:
    body = "<p>" + "x" * 1000 + "</p>"
    ctx = make_ctx(_page(body))
    finding = HtmlSizeRule().evaluate(ctx)
    assert finding.metrics[0].name == "html_bytes"
    assert finding.metrics[0].value == len(body.encode("utf-8")) + len(
        b"<html><head></head><body></body></html>"
    )


# --- RenderBlockingRule ---


def test_render_blocking_pass_no_head() -> None:
    ctx = make_ctx("<html><body>hi</body></html>")
    assert RenderBlockingRule().evaluate(ctx).status is Status.SKIP


def test_render_blocking_pass_none() -> None:
    ctx = make_ctx(_page("<p>hi</p>", "<title>t</title>"))
    assert RenderBlockingRule().evaluate(ctx).status is Status.PASS


def test_render_blocking_warn_one_script() -> None:
    head = '<script src="a.js"></script>'
    ctx = make_ctx(_page("<p>hi</p>", head))
    assert RenderBlockingRule().evaluate(ctx).status is Status.WARN


def test_render_blocking_warn_one_stylesheet() -> None:
    head = '<link rel="stylesheet" href="a.css">'
    ctx = make_ctx(_page("<p>hi</p>", head))
    assert RenderBlockingRule().evaluate(ctx).status is Status.WARN


def test_render_blocking_fail_many() -> None:
    head = (
        '<script src="a.js"></script>'
        '<script src="b.js"></script>'
        '<script src="c.js"></script>'
        '<link rel="stylesheet" href="a.css">'
        '<link rel="stylesheet" href="b.css">'
    )
    ctx = make_ctx(_page("<p>hi</p>", head))
    assert RenderBlockingRule().evaluate(ctx).status is Status.FAIL


def test_render_blocking_ignores_async_defer_module() -> None:
    head = (
        '<script src="a.js" async></script>'
        '<script src="b.js" defer></script>'
        '<script type="module" src="c.js"></script>'
    )
    ctx = make_ctx(_page("<p>hi</p>", head))
    assert RenderBlockingRule().evaluate(ctx).status is Status.PASS


def test_render_blocking_ignores_print_media() -> None:
    head = '<link rel="stylesheet" href="print.css" media="print">'
    ctx = make_ctx(_page("<p>hi</p>", head))
    assert RenderBlockingRule().evaluate(ctx).status is Status.PASS


def test_render_blocking_evidence() -> None:
    head = '<script src="a.js"></script><link rel="stylesheet" href="b.css">'
    ctx = make_ctx(_page("<p>hi</p>", head))
    finding = RenderBlockingRule().evaluate(ctx)
    assert len(finding.evidence) == 2
    assert "a.js" in finding.evidence[0]
    assert "b.css" in finding.evidence[1]


@pytest.mark.parametrize(
    ("head", "code"),
    [
        (
            '<link rel="stylesheet" href="a.css">',
            "performance.render-blocking.advice-styles-only",
        ),
        (
            '<script src="a.js"></script><link rel="stylesheet" href="b.css">',
            "performance.render-blocking.advice-both",
        ),
        (
            '<script src="a.js"></script><script src="b.js"></script>'
            '<script src="c.js"></script><link rel="stylesheet" href="a.css">'
            '<link rel="stylesheet" href="b.css">',
            "performance.render-blocking.advice-both",
        ),
    ],
)
def test_render_blocking_advice_applies_preloaded_styles(head: str, code: str) -> None:
    finding = RenderBlockingRule().evaluate(make_ctx(_page("<p>hi</p>", head)))
    assert finding.recommendation is not None
    assert finding.recommendation.code == code
    assert "rel=stylesheet" in finding.recommendation.text
    assert "onload" in finding.recommendation.text


# --- LazyLoadingRule ---


def test_lazy_loading_skip_few() -> None:
    ctx = make_ctx(_page('<img src="a.png"><img src="b.png">'))
    assert LazyLoadingRule().evaluate(ctx).status is Status.SKIP


def test_lazy_loading_pass_all_lazy() -> None:
    body = "".join([f'<img src="img{i}.png" loading="lazy">' for i in range(5)])
    ctx = make_ctx(_page(body))
    assert LazyLoadingRule().evaluate(ctx).status is Status.PASS


def test_lazy_loading_pass_few_non_lazy() -> None:
    body = (
        '<img src="hero.png">'  # LCP candidate, no lazy
        + "".join([f'<img src="img{i}.png" loading="lazy">' for i in range(4)])
    )
    ctx = make_ctx(_page(body))
    assert LazyLoadingRule().evaluate(ctx).status is Status.PASS


def test_lazy_loading_warn_many_non_lazy() -> None:
    body = "".join([f'<img src="img{i}.png">' for i in range(5)])
    ctx = make_ctx(_page(body))
    assert LazyLoadingRule().evaluate(ctx).status is Status.WARN


def test_lazy_loading_warn_mentions_static_analysis_once() -> None:
    body = "".join([f'<img src="img{i}.png">' for i in range(5)])
    ctx = make_ctx(_page(body))
    finding = LazyLoadingRule().evaluate(ctx)
    assert finding.recommendation is not None
    combined = f"{finding.message.text} {finding.recommendation.text}"
    assert combined.count("Static analysis cannot determine") == 1
    assert "Static analysis cannot determine" in finding.message.text
    assert "Static analysis cannot determine" not in finding.recommendation.text


def test_lazy_loading_metrics() -> None:
    body = '<img src="a.png" loading="lazy"><img src="b.png"><img src="c.png">'
    ctx = make_ctx(_page(body))
    finding = LazyLoadingRule().evaluate(ctx)
    names = {m.name: m.value for m in finding.metrics}
    assert names["total_images"] == 3
    assert names["lazy_images"] == 1
    assert names["non_lazy_images"] == 2


# --- CacheHeadersRule ---


def test_cache_headers_html_ok_with_max_age() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        headers={"Cache-Control": "max-age=3600, must-revalidate"},
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.PASS


def test_cache_headers_html_ok_with_etag() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        headers={"ETag": '"abc123"'},
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.PASS


def test_cache_headers_html_warn_weak() -> None:
    ctx = make_ctx(GOOD_HTML, headers={})
    assert CacheHeadersRule().evaluate(ctx).status is Status.WARN


def test_cache_headers_html_warn_no_store() -> None:
    ctx = make_ctx(GOOD_HTML, headers={"Cache-Control": "no-store"})
    assert CacheHeadersRule().evaluate(ctx).status is Status.WARN


def test_cache_headers_static_fail_no_headers() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.FAIL


def test_cache_headers_static_fail_no_cache() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={"Cache-Control": "no-cache"},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.FAIL


def test_cache_headers_static_fail_no_store() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={"Cache-Control": "no-store"},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.FAIL


def test_cache_headers_static_pass_long_max_age() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={"Cache-Control": "max-age=31536000, immutable"},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.PASS


def test_cache_headers_static_pass_immutable() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={"Cache-Control": "immutable"},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.PASS


def test_cache_headers_static_warn_short_max_age() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={"Cache-Control": "max-age=60"},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.WARN


def test_cache_headers_static_warn_validators_only() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/app.js",
        headers={"ETag": '"abc"'},
        content_type="application/javascript",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.WARN


def test_cache_headers_non_static_skipped() -> None:
    ctx = make_ctx(
        GOOD_HTML,
        url="https://example.com/api/data",
        headers={},
        content_type="application/json",
    )
    assert CacheHeadersRule().evaluate(ctx).status is Status.SKIP


# --- SubresourceCountRule ---


def test_subresource_count_pass() -> None:
    body = '<script src="a.js"></script><link rel="stylesheet" href="a.css"><img src="a.png">'
    ctx = make_ctx(_page(body))
    assert SubresourceCountRule().evaluate(ctx).status is Status.PASS


def test_subresource_count_warn() -> None:
    body = "".join([f'<script src="s{i}.js"></script>' for i in range(30)])
    body += "".join([f'<link rel="stylesheet" href="c{i}.css">' for i in range(15)])
    body += "".join([f'<img src="i{i}.png">' for i in range(10)])
    ctx = make_ctx(_page(body))
    assert SubresourceCountRule().evaluate(ctx).status is Status.WARN


def test_subresource_count_fail() -> None:
    body = "".join([f'<script src="s{i}.js"></script>' for i in range(60)])
    body += "".join([f'<link rel="stylesheet" href="c{i}.css">' for i in range(30)])
    body += "".join([f'<img src="i{i}.png">' for i in range(20)])
    ctx = make_ctx(_page(body))
    assert SubresourceCountRule().evaluate(ctx).status is Status.FAIL


def test_subresource_count_metrics() -> None:
    body = (
        '<script src="a.js"></script><script src="b.js"></script>'
        '<link rel="stylesheet" href="c.css"><img src="i.png">'
    )
    ctx = make_ctx(_page(body))
    finding = SubresourceCountRule().evaluate(ctx)
    names = {m.name: m.value for m in finding.metrics}
    assert names == {
        "total_subresources": 4,
        "scripts": 2,
        "stylesheets": 1,
        "images": 1,
        "fonts": 0,
    }


# --- InlineSizeRule ---


def test_inline_size_pass() -> None:
    ctx = make_ctx(_page("<p>hi</p>", '<script>console.log("hi")</script><style>body{}</style>'))
    assert InlineSizeRule().evaluate(ctx).status is Status.PASS


def test_inline_size_warn_script() -> None:
    script = "x" * 15_000
    ctx = make_ctx(_page("<p>hi</p>", f"<script>{script}</script>"))
    assert InlineSizeRule().evaluate(ctx).status is Status.WARN


def test_inline_size_fail_script() -> None:
    script = "x" * 60_000
    ctx = make_ctx(_page("<p>hi</p>", f"<script>{script}</script>"))
    assert InlineSizeRule().evaluate(ctx).status is Status.FAIL


def test_inline_size_warn_style() -> None:
    style = "x" * 10_000
    ctx = make_ctx(_page("<p>hi</p>", f"<style>{style}</style>"))
    assert InlineSizeRule().evaluate(ctx).status is Status.WARN


def test_inline_size_fail_style() -> None:
    style = "x" * 25_000
    ctx = make_ctx(_page("<p>hi</p>", f"<style>{style}</style>"))
    assert InlineSizeRule().evaluate(ctx).status is Status.FAIL


def test_inline_size_warn_style_attributes() -> None:
    body = "".join([f'<div style="{"x" * 1000}"></div>' for _ in range(10)])
    ctx = make_ctx(_page(body))
    assert InlineSizeRule().evaluate(ctx).status is Status.WARN


def test_inline_size_metrics() -> None:
    script = "x" * 100
    style = "y" * 200
    body = '<div style="z"></div>' * 5
    ctx = make_ctx(_page(body, f"<script>{script}</script><style>{style}</style>"))
    finding = InlineSizeRule().evaluate(ctx)
    names = {m.name: m.value for m in finding.metrics}
    assert names["inline_script_bytes"] == 100
    assert names["inline_style_bytes"] == 200
    assert names["style_attribute_bytes"] == 5  # "z" * 5
    assert names["inline_script_count"] == 1
    assert names["inline_style_count"] == 1


# --- CompressionRule (existing, verify still works) ---


def test_compression_skip_small() -> None:
    assert CompressionRule().evaluate(make_ctx(GOOD_HTML)).status is Status.SKIP


def test_compression_pass_when_encoded() -> None:
    ctx = make_ctx(
        LARGE_HTML,
        headers={"Content-Encoding": "gzip"},
        transfer_bytes=len(gzip.compress(LARGE_HTML.encode())),
    )
    assert CompressionRule().evaluate(ctx).status is Status.PASS


def test_compression_missing_warn_or_fail() -> None:
    medium = _page("<p>" + "x" * 5000 + "</p>")
    assert CompressionRule().evaluate(make_ctx(medium)).status is Status.WARN
    assert CompressionRule().evaluate(make_ctx(LARGE_HTML)).status is Status.FAIL


# --- Message code stability ---


def test_performance_message_codes_are_stable() -> None:
    cases = [
        (
            ResponseTimingRule(),
            make_ctx(GOOD_HTML, headers_ms=50, total_ms=100),
            "performance.response-timing.ok",
        ),
        (
            ResponseTimingRule(),
            make_ctx(GOOD_HTML, headers_ms=700, total_ms=400),
            "performance.response-timing.warn",
        ),
        (
            ResponseTimingRule(),
            make_ctx(GOOD_HTML, headers_ms=2000, total_ms=1000),
            "performance.response-timing.fail",
        ),
        (HtmlSizeRule(), make_ctx(_page("<p>x</p>")), "performance.html-size.ok"),
        (
            HtmlSizeRule(),
            make_ctx(_page("<p>" + "x" * 75_000 + "</p>")),
            "performance.html-size.warn",
        ),
        (
            HtmlSizeRule(),
            make_ctx(_page("<p>" + "x" * 200_000 + "</p>")),
            "performance.html-size.fail",
        ),
        (RenderBlockingRule(), make_ctx(_page("<p>hi</p>")), "performance.render-blocking.ok"),
        (
            RenderBlockingRule(),
            make_ctx(_page("<p>hi</p>", '<script src="a.js"></script>')),
            "performance.render-blocking.warn",
        ),
        (
            RenderBlockingRule(),
            make_ctx(
                _page(
                    "<p>hi</p>",
                    '<script src="a.js"></script><script src="b.js"></script>'
                    '<script src="c.js"></script><link rel="stylesheet" href="a.css">'
                    '<link rel="stylesheet" href="b.css">',
                )
            ),
            "performance.render-blocking.fail",
        ),
        (
            LazyLoadingRule(),
            make_ctx(
                _page(
                    '<img src="a.png" loading="lazy">'
                    '<img src="b.png" loading="lazy">'
                    '<img src="c.png" loading="lazy">'
                )
            ),
            "performance.lazy-loading.all-lazy",
        ),
        (
            LazyLoadingRule(),
            make_ctx(
                _page(
                    '<img src="a.png"><img src="b.png"><img src="c.png">'
                    '<img src="d.png"><img src="e.png">'
                )
            ),
            "performance.lazy-loading.warn",
        ),
        (
            CacheHeadersRule(),
            make_ctx(GOOD_HTML, headers={"Cache-Control": "max-age=3600"}),
            "performance.cache-headers.html-ok",
        ),
        (
            CacheHeadersRule(),
            make_ctx(GOOD_HTML, headers={}),
            "performance.cache-headers.html-weak",
        ),
        (
            CacheHeadersRule(),
            make_ctx(
                GOOD_HTML,
                url="https://example.com/app.js",
                headers={},
                content_type="application/javascript",
            ),
            "performance.cache-headers.static-none",
        ),
        (
            CacheHeadersRule(),
            make_ctx(
                GOOD_HTML,
                url="https://example.com/app.js",
                headers={"Cache-Control": "no-store"},
                content_type="application/javascript",
            ),
            "performance.cache-headers.static-no-cache",
        ),
        (
            CacheHeadersRule(),
            make_ctx(
                GOOD_HTML,
                url="https://example.com/app.js",
                headers={"Cache-Control": "max-age=31536000, immutable"},
                content_type="application/javascript",
            ),
            "performance.cache-headers.static-immutable",
        ),
        (
            CacheHeadersRule(),
            make_ctx(
                GOOD_HTML,
                url="https://example.com/app.js",
                headers={"Cache-Control": "max-age=60"},
                content_type="application/javascript",
            ),
            "performance.cache-headers.static-short",
        ),
        (
            CacheHeadersRule(),
            make_ctx(
                GOOD_HTML,
                url="https://example.com/api/data",
                headers={},
                content_type="application/json",
            ),
            "performance.cache-headers.non-static-skipped",
        ),
        (SubresourceCountRule(), make_ctx(_page("<p>hi</p>")), "performance.subresource-count.ok"),
        (
            SubresourceCountRule(),
            make_ctx(_page("".join([f'<script src="s{i}.js"></script>' for i in range(120)]))),
            "performance.subresource-count.fail",
        ),
        (InlineSizeRule(), make_ctx(_page("<p>hi</p>")), "performance.inline-size.ok"),
        (
            InlineSizeRule(),
            make_ctx(_page("<p>hi</p>", "<script>" + "x" * 15_000 + "</script>")),
            "performance.inline-size.warn",
        ),
        (
            InlineSizeRule(),
            make_ctx(_page("<p>hi</p>", "<script>" + "x" * 60_000 + "</script>")),
            "performance.inline-size.fail",
        ),
    ]
    for rule, ctx, code in cases:
        finding = rule.evaluate(ctx)
        assert finding.message.code == code
        assert finding.message.code.startswith(rule.id + ".")
        if finding.recommendation is not None:
            assert finding.recommendation.code.startswith(rule.id + ".")


# --- Param verification ---


def test_performance_message_params_match_text() -> None:
    # ResponseTimingRule - PASS case has headers_ms and total_ms params
    finding = ResponseTimingRule().evaluate(make_ctx(GOOD_HTML, headers_ms=123.4, total_ms=567.8))
    assert finding.message.params["headers_ms"] == 123.4
    assert finding.message.params["total_ms"] == 567.8
    assert "123" in finding.message.text
    assert "568" in finding.message.text

    # ResponseTimingRule at warn threshold - numeric params, no preformatted English text
    finding = ResponseTimingRule().evaluate(make_ctx(GOOD_HTML, headers_ms=700, total_ms=400))
    assert finding.message.params["headers_ms"] == 700
    assert finding.message.params["total_ms"] == 400
    assert "took" not in finding.message.text
    assert "headers 700 ms" in finding.message.text

    # HtmlSizeRule
    body = "<p>" + "x" * 1000 + "</p>"
    finding = HtmlSizeRule().evaluate(make_ctx(_page(body)))
    size_val = finding.message.params["size"]
    assert isinstance(size_val, (int, float))
    assert size_val > 0
    assert str(size_val) in finding.message.text

    # RenderBlockingRule
    finding = RenderBlockingRule().evaluate(
        make_ctx(_page("<p>hi</p>", '<script src="a.js"></script>'))
    )
    assert finding.message.params["scripts"] == 1
    assert finding.message.params["stylesheets"] == 0

    # LazyLoadingRule
    finding = LazyLoadingRule().evaluate(
        make_ctx(
            _page(
                '<img src="a.png"><img src="b.png"><img src="c.png">'
                '<img src="d.png"><img src="e.png">'
            )
        )
    )
    assert finding.message.params["non_lazy"] == 5
    assert finding.message.params["count"] == 5

    # CacheHeadersRule
    finding = CacheHeadersRule().evaluate(
        make_ctx(GOOD_HTML, headers={"Cache-Control": "max-age=3600"})
    )
    assert finding.message.params["max_age"] == 3600
    assert "3600" in finding.message.text

    # SubresourceCountRule
    finding = SubresourceCountRule().evaluate(
        make_ctx(_page('<script src="a.js"></script><img src="b.png">'))
    )
    assert finding.message.params["scripts"] == 1
    assert finding.message.params["images"] == 1

    # InlineSizeRule
    finding = InlineSizeRule().evaluate(
        make_ctx(_page("<p>hi</p>", "<script>" + "x" * 100 + "</script>"))
    )
    assert finding.message.params["script_bytes"] == 100
    assert "100" in finding.message.text


# --- CompressionRule codes ---


def test_compression_message_codes() -> None:
    ctx = make_ctx(GOOD_HTML)
    assert CompressionRule().evaluate(ctx).message.code == "performance.compression.too-small"

    ctx = make_ctx(LARGE_HTML, headers={"Content-Encoding": "gzip"}, transfer_bytes=100)
    assert CompressionRule().evaluate(ctx).message.code == "performance.compression.ok"

    medium = _page("<p>" + "x" * 5000 + "</p>")
    assert (
        CompressionRule().evaluate(make_ctx(medium)).message.code
        == "performance.compression.missing"
    )

    assert (
        CompressionRule().evaluate(make_ctx(LARGE_HTML)).message.code
        == "performance.compression.missing-large"
    )
