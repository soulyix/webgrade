"""Behaviour of the demo rules. Each rule is tested in isolation via a hand-built context."""

import gzip

import pytest

from helpers import GOOD_HTML, LARGE_HTML, make_ctx
from webgrade.models import Status
from webgrade.rules.accessibility.img_alt import ImgAltRule
from webgrade.rules.best_practices.https import HttpsRule
from webgrade.rules.performance.compression import CompressionRule
from webgrade.rules.security.content_type_options import ContentTypeOptionsRule
from webgrade.rules.security.cookie_flags import CookieFlagsRule
from webgrade.rules.security.csp import CspRule
from webgrade.rules.security.frame_options import FrameOptionsRule
from webgrade.rules.security.hsts import HstsRule
from webgrade.rules.security.permissions_policy import PermissionsPolicyRule
from webgrade.rules.security.referrer_policy import ReferrerPolicyRule
from webgrade.rules.security.server_disclosure import ServerDisclosureRule
from webgrade.rules.seo.title import TitleRule


def _page(body: str, head: str = "") -> str:
    return f"<html><head>{head}</head><body>{body}</body></html>"


@pytest.mark.parametrize(
    ("html", "status"),
    [
        (GOOD_HTML, Status.PASS),
        (_page("", "<title>  A title\n  with   spaces  </title>"), Status.PASS),
        (_page("", "<title>Hi</title>"), Status.WARN),
        (_page("", "<title>" + "x" * 80 + "</title>"), Status.WARN),
        (_page("", "<title>   </title>"), Status.FAIL),
        (_page("<p>no title</p>"), Status.FAIL),
        (_page("<svg><title>Icon label here</title></svg>"), Status.FAIL),
    ],
)
def test_seo_title(html: str, status: Status) -> None:
    assert TitleRule().evaluate(make_ctx(html)).status is status


def test_seo_title_reports_length_metric() -> None:
    finding = TitleRule().evaluate(make_ctx(_page("", "<title>Exactly sixteen!</title>")))
    assert finding.metrics[0].name == "title_length"
    assert finding.metrics[0].value == 16


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("", Status.SKIP),
        ('<img src="a.png" alt="x">', Status.PASS),
        ('<img src="a.png" alt="">', Status.PASS),  # decorative
        ('<img src="a.png" role="presentation">', Status.SKIP),
        ('<img src="a.png" aria-hidden="true">', Status.SKIP),
        ('<img src="a.png" alt="x">' * 9 + '<img src="b.png">', Status.WARN),  # 10% missing
        ('<img src="a.png">', Status.FAIL),
        ('<img src="a.png" alt="x"><img src="b.png">', Status.FAIL),  # 50% missing
    ],
)
def test_accessibility_img_alt(body: str, status: Status) -> None:
    assert ImgAltRule().evaluate(make_ctx(_page(body))).status is status


def test_img_alt_evidence_lists_offenders() -> None:
    finding = ImgAltRule().evaluate(make_ctx(_page('<img src="bad.png"><img>')))
    assert finding.evidence == ("bad.png", "<img without src>")


def test_compression_skips_small_pages() -> None:
    assert CompressionRule().evaluate(make_ctx(GOOD_HTML)).status is Status.SKIP


def test_compression_pass_when_encoded() -> None:
    ctx = make_ctx(
        LARGE_HTML,
        headers={"Content-Encoding": "gzip"},
        transfer_bytes=len(gzip.compress(LARGE_HTML.encode())),
    )
    finding = CompressionRule().evaluate(ctx)
    assert finding.status is Status.PASS
    ratio = next(m for m in finding.metrics if m.name == "transfer_ratio")
    assert isinstance(ratio.value, float)
    assert ratio.value < 0.1


def test_compression_missing_is_warn_or_fail_by_size() -> None:
    medium = _page("<p>" + "x" * 5000 + "</p>")
    assert CompressionRule().evaluate(make_ctx(medium)).status is Status.WARN
    assert CompressionRule().evaluate(make_ctx(LARGE_HTML)).status is Status.FAIL


def test_compression_ignores_identity_encoding() -> None:
    ctx = make_ctx(LARGE_HTML, headers={"Content-Encoding": "identity"})
    assert CompressionRule().evaluate(ctx).status is Status.FAIL


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.FAIL),
        ({"Strict-Transport-Security": "includeSubDomains"}, Status.FAIL),
        ({"Strict-Transport-Security": "max-age=0"}, Status.FAIL),
        ({"Strict-Transport-Security": "max-age=3600"}, Status.WARN),
        (
            {"Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload"},
            Status.PASS,
        ),
        ({"Strict-Transport-Security": 'MAX-AGE="15552000"'}, Status.PASS),
    ],
)
def test_security_hsts(headers: dict[str, str], status: Status) -> None:
    assert HstsRule().evaluate(make_ctx(headers=headers)).status is status


def test_hsts_metrics_and_http_skip() -> None:
    value = "max-age=31536000; includeSubDomains; preload"
    metrics = {
        m.name: m.value
        for m in HstsRule().evaluate(make_ctx(headers={"strict-transport-security": value})).metrics
    }
    assert metrics == {"max_age": 31536000, "include_subdomains": True, "preload": True}
    assert HstsRule().evaluate(make_ctx(url="http://example.com/")).status is Status.SKIP


def test_best_practices_https() -> None:
    rule = HttpsRule()
    assert rule.evaluate(make_ctx(GOOD_HTML)).status is Status.PASS
    assert rule.evaluate(make_ctx(GOOD_HTML, url="http://example.com/")).status is Status.FAIL

    mixed = _page(
        '<script src="http://cdn.example.org/a.js"></script>'
        '<img src="http://cdn.example.org/a.png">'
        '<link rel="stylesheet" href="http://cdn.example.org/a.css">'
        '<link rel="canonical" href="http://example.com/">'  # navigation, not a subresource
        '<a href="http://example.com/other">link</a>'
    )
    finding = rule.evaluate(make_ctx(mixed))
    assert finding.status is Status.WARN
    assert len(finding.evidence) == 3


def test_every_finding_carries_stable_namespaced_codes() -> None:
    from helpers import LARGE_HTML

    cases = [
        (TitleRule(), make_ctx(_page("", "<title>x</title>")), "seo.title.length-out-of-range"),
        (TitleRule(), make_ctx(_page("")), "seo.title.missing"),
        (TitleRule(), make_ctx(GOOD_HTML), "seo.title.ok"),
        (ImgAltRule(), make_ctx(_page("")), "accessibility.img-alt.no-images"),
        (ImgAltRule(), make_ctx(_page('<img src="a">')), "accessibility.img-alt.many-missing"),
        (CompressionRule(), make_ctx(LARGE_HTML), "performance.compression.missing-large"),
        (HstsRule(), make_ctx(), "security.hsts.missing"),
        (HstsRule(), make_ctx(url="http://example.com/"), "security.hsts.not-https"),
        (HttpsRule(), make_ctx(url="http://example.com/"), "best-practices.https.plain-http"),
        (HttpsRule(), make_ctx(), "best-practices.https.ok"),
    ]
    for rule, ctx, code in cases:
        finding = rule.evaluate(ctx)
        assert finding.message.code == code
        assert finding.message.code.startswith(rule.id + ".")
        if finding.recommendation is not None:
            assert finding.recommendation.code.startswith(rule.id + ".")


def test_message_params_carry_the_values_used_in_text() -> None:
    finding = TitleRule().evaluate(make_ctx(_page("", "<title>Hi</title>")))
    assert finding.message.params["length"] == 2
    assert "2" in finding.message.text
    assert finding.recommendation is not None
    assert dict(finding.recommendation.params) == {"min_length": 10, "max_length": 60}

    hsts = HstsRule().evaluate(make_ctx(headers={"Strict-Transport-Security": "max-age=60"}))
    assert hsts.message.code == "security.hsts.short"
    assert dict(hsts.message.params) == {"max_age": 60, "recommended_days": 180}


# --- Security header rules ---


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.FAIL),
        ({"Content-Security-Policy": "default-src 'self'"}, Status.PASS),
        (
            {"Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'"},
            Status.WARN,
        ),
        ({"Content-Security-Policy": "default-src *"}, Status.WARN),
        (
            {"Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'"},
            Status.PASS,
        ),
    ],
)
def test_security_csp(headers: dict[str, str], status: Status) -> None:
    assert CspRule().evaluate(make_ctx(headers=headers)).status is status


def test_csp_metrics() -> None:
    finding = CspRule().evaluate(
        make_ctx(
            headers={"Content-Security-Policy": "default-src 'self'; script-src 'unsafe-eval'"}
        )
    )
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["directive_count"] == 2
    assert metrics["has_unsafe_inline"] is False
    assert metrics["has_unsafe_eval"] is True
    assert metrics["has_wildcard"] is False


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.FAIL),
        ({"X-Content-Type-Options": "nosniff"}, Status.PASS),
        ({"X-Content-Type-Options": "NOSNIFF"}, Status.PASS),
        ({"X-Content-Type-Options": "something-else"}, Status.WARN),
    ],
)
def test_security_content_type_options(headers: dict[str, str], status: Status) -> None:
    assert ContentTypeOptionsRule().evaluate(make_ctx(headers=headers)).status is status


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.FAIL),
        ({"X-Frame-Options": "DENY"}, Status.PASS),
        ({"X-Frame-Options": "SAMEORIGIN"}, Status.PASS),
        ({"X-Frame-Options": "ALLOWALL"}, Status.WARN),
        ({"Content-Security-Policy": "frame-ancestors 'none'"}, Status.PASS),
        ({"Content-Security-Policy": "frame-ancestors 'self'"}, Status.PASS),
        ({"Content-Security-Policy": "frame-ancestors *"}, Status.WARN),
        (
            {"X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'"},
            Status.PASS,
        ),
    ],
)
def test_security_frame_options(headers: dict[str, str], status: Status) -> None:
    assert FrameOptionsRule().evaluate(make_ctx(headers=headers)).status is status


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.FAIL),
        ({"Referrer-Policy": "strict-origin-when-cross-origin"}, Status.PASS),
        ({"Referrer-Policy": "no-referrer"}, Status.PASS),
        ({"Referrer-Policy": "same-origin"}, Status.PASS),
        ({"Referrer-Policy": "origin"}, Status.PASS),
        ({"Referrer-Policy": "unsafe-url"}, Status.WARN),
        ({"Referrer-Policy": "unknown-policy"}, Status.WARN),
    ],
)
def test_security_referrer_policy(headers: dict[str, str], status: Status) -> None:
    assert ReferrerPolicyRule().evaluate(make_ctx(headers=headers)).status is status


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.FAIL),
        ({"Permissions-Policy": "camera=(), microphone=(), geolocation=()"}, Status.PASS),
        ({"Permissions-Policy": "camera=*, microphone=*"}, Status.WARN),
        ({"Permissions-Policy": "camera=self"}, Status.PASS),
    ],
)
def test_security_permissions_policy(headers: dict[str, str], status: Status) -> None:
    assert PermissionsPolicyRule().evaluate(make_ctx(headers=headers)).status is status


@pytest.mark.parametrize(
    ("headers", "url", "status"),
    [
        (
            {"Set-Cookie": "session=abc; Secure; HttpOnly; SameSite=Lax"},
            "https://example.com/",
            Status.PASS,
        ),
        (
            {"Set-Cookie": "session=abc; Secure; HttpOnly; SameSite=Strict"},
            "https://example.com/",
            Status.PASS,
        ),
        (
            {"Set-Cookie": "session=abc; Secure; HttpOnly; SameSite=None"},
            "https://example.com/",
            Status.PASS,
        ),
        ({"Set-Cookie": "session=abc"}, "https://example.com/", Status.WARN),  # missing flags
        (
            {"Set-Cookie": "session=abc; Secure"},
            "https://example.com/",
            Status.WARN,
        ),  # missing HttpOnly, SameSite
        (
            {"Set-Cookie": "session=abc; HttpOnly"},
            "https://example.com/",
            Status.WARN,
        ),  # missing Secure
        (
            {"Set-Cookie": "session=abc; SameSite=Lax"},
            "https://example.com/",
            Status.WARN,
        ),  # missing Secure
        (
            {"Set-Cookie": "session=abc; Secure; HttpOnly; SameSite=None"},
            "http://example.com/",
            Status.SKIP,
        ),
    ],
)
def test_security_cookie_flags(headers: dict[str, str], url: str, status: Status) -> None:
    assert CookieFlagsRule().evaluate(make_ctx(headers=headers, url=url)).status is status


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.PASS),
        ({"Server": "nginx"}, Status.WARN),
        ({"Server": "nginx/1.24.0"}, Status.WARN),
        ({"X-Powered-By": "Express"}, Status.WARN),
        ({"X-Powered-By": "PHP/8.2.0"}, Status.WARN),
        ({"Server": "nginx", "X-Powered-By": "Express"}, Status.WARN),
    ],
)
def test_security_server_disclosure(headers: dict[str, str], status: Status) -> None:
    assert ServerDisclosureRule().evaluate(make_ctx(headers=headers)).status is status


def test_server_disclosure_no_headers_pass() -> None:
    finding = ServerDisclosureRule().evaluate(make_ctx(headers={}))
    assert finding.status is Status.PASS
    assert finding.message.code == "security.server-disclosure.ok"
