"""Behaviour of the demo rules. Each rule is tested in isolation via a hand-built context."""

import gzip

import pytest

from helpers import GOOD_HTML, LARGE_HTML, make_ctx
from webgrade.models import Status
from webgrade.rules.accessibility.img_alt import ImgAltRule
from webgrade.rules.best_practices.charset import CharsetRule
from webgrade.rules.best_practices.deprecated_tags import DeprecatedTagsRule
from webgrade.rules.best_practices.doctype import DoctypeRule
from webgrade.rules.best_practices.favicon import FaviconRule
from webgrade.rules.best_practices.http_status import HttpStatusRule
from webgrade.rules.best_practices.https import HttpsRule
from webgrade.rules.best_practices.noopener import NoopenerRule
from webgrade.rules.best_practices.viewport import ViewportRule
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
        ({"Content-Security-Policy": "default-src *"}, Status.FAIL),  # ineffective policy
        ({"Content-Security-Policy": ""}, Status.FAIL),  # empty header
        ({"Content-Security-Policy": "default-src https:"}, Status.FAIL),  # broad scheme only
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


def test_csp_ineffective_policy_metrics() -> None:
    """Test metrics for ineffective CSP policies."""
    # wildcard-only policy
    finding = CspRule().evaluate(make_ctx(headers={"Content-Security-Policy": "default-src *"}))
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["has_wildcard"] is True
    assert metrics["has_effective_directives"] is False
    assert metrics["is_ineffective"] is True
    assert finding.status is Status.FAIL

    # broad scheme only
    headers = {"Content-Security-Policy": "default-src https:"}
    finding = CspRule().evaluate(make_ctx(headers=headers))
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["has_effective_directives"] is False
    assert metrics["is_ineffective"] is True
    assert finding.status is Status.FAIL

    # empty header
    finding = CspRule().evaluate(make_ctx(headers={"Content-Security-Policy": ""}))
    assert finding.status is Status.FAIL
    assert finding.message.code == "security.csp.empty"

    # malformed/unparseable (no effective directives parsed)
    # "invalid-header-value" parses as a directive but with ineffective value
    headers = {"Content-Security-Policy": "invalid-header-value"}
    finding = CspRule().evaluate(make_ctx(headers=headers))
    assert finding.status is Status.FAIL
    assert finding.message.code == "security.csp.no-effective-directives"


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
        ({}, Status.WARN),  # missing; modern browsers default to strict-origin-when-cross-origin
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


def test_referrer_policy_missing_header_warns_with_default() -> None:
    """Missing Referrer-Policy should WARN with info about browser default."""
    finding = ReferrerPolicyRule().evaluate(make_ctx(headers={}))
    assert finding.status is Status.WARN
    assert finding.message.code == "security.referrer-policy.missing"
    assert "strict-origin-when-cross-origin" in finding.message.text
    assert finding.recommendation is not None
    assert "strict-origin-when-cross-origin" in finding.recommendation.text
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["value"] == "strict-origin-when-cross-origin"


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.WARN),  # missing - not required for static pages
        ({"Permissions-Policy": "camera=(), microphone=(), geolocation=()"}, Status.PASS),
        ({"Permissions-Policy": "camera=*, microphone=*"}, Status.WARN),
        ({"Permissions-Policy": "camera=self"}, Status.PASS),
    ],
)
def test_security_permissions_policy(headers: dict[str, str], status: Status) -> None:
    assert PermissionsPolicyRule().evaluate(make_ctx(headers=headers)).status is status


def test_permissions_policy_missing_header_warns() -> None:
    """Missing Permissions-Policy should WARN (not FAIL) as it's context-dependent."""
    finding = PermissionsPolicyRule().evaluate(make_ctx(headers={}))
    assert finding.status is Status.WARN
    assert finding.message.code == "security.permissions-policy.missing"
    assert "Consider adding it" in finding.message.text
    assert finding.recommendation is not None
    assert "Not required for static pages" in finding.recommendation.text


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
        ({}, "https://example.com/", Status.SKIP),  # no cookies -> SKIP
    ],
)
def test_security_cookie_flags(headers: dict[str, str], url: str, status: Status) -> None:
    assert CookieFlagsRule().evaluate(make_ctx(headers=headers, url=url)).status is status


def test_security_cookie_flags_no_cookie_values_in_evidence_or_metrics() -> None:
    """Cookie values and Set-Cookie headers must not appear in evidence or metrics."""
    headers = {"Set-Cookie": "session=secret123; Secure; HttpOnly; SameSite=Lax"}
    finding = CookieFlagsRule().evaluate(make_ctx(headers=headers, url="https://example.com/"))
    # Evidence should be empty (no cookie values leaked)
    assert finding.evidence == ()
    # Metrics should only contain counts, not cookie values
    for metric in finding.metrics:
        assert "secret123" not in str(metric.value)
        assert "session=" not in str(metric.value)
    # Message text should not contain cookie value
    assert "secret123" not in finding.message.text
    if finding.recommendation:
        assert "secret123" not in finding.recommendation.text


def test_security_cookie_flags_counts_cookies_with_issues() -> None:
    """cookies_with_issues should count cookies with any issue, not total issues."""
    from webgrade.context import AnalysisContext
    from webgrade.source import FetchResult

    # One cookie with three missing flags (Secure, HttpOnly, SameSite) -> 1 cookie with issues
    page = FetchResult(
        requested_url="https://example.com/",
        final_url="https://example.com/",
        status_code=200,
        headers=(("content-type", "text/html"), ("set-cookie", "session=abc")),
        body=b"<html></html>",
        transfer_bytes=13,
        headers_ms=1.0,
        total_ms=2.0,
    )
    finding = CookieFlagsRule().evaluate(AnalysisContext(page))
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["cookie_count"] == 1
    assert metrics["cookies_with_issues"] == 1  # one cookie, not three issues

    # Two cookies, one good, one bad -> 1 cookie with issues
    page = FetchResult(
        requested_url="https://example.com/",
        final_url="https://example.com/",
        status_code=200,
        headers=(
            ("content-type", "text/html"),
            ("set-cookie", "good=1; Secure; HttpOnly; SameSite=Lax"),
            ("set-cookie", "bad=2"),  # missing all flags
        ),
        body=b"<html></html>",
        transfer_bytes=13,
        headers_ms=1.0,
        total_ms=2.0,
    )
    finding = CookieFlagsRule().evaluate(AnalysisContext(page))
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["cookie_count"] == 2
    assert metrics["cookies_with_issues"] == 1


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, Status.PASS),
        ({"Server": "nginx"}, Status.PASS),  # no version disclosed
        ({"Server": "nginx/1.24.0"}, Status.WARN),  # version disclosed
        ({"X-Powered-By": "Express"}, Status.WARN),  # framework disclosed
        ({"X-Powered-By": "PHP/8.2.0"}, Status.WARN),  # version disclosed
        ({"Server": "nginx", "X-Powered-By": "Express"}, Status.WARN),  # framework disclosed
    ],
)
def test_security_server_disclosure(headers: dict[str, str], status: Status) -> None:
    assert ServerDisclosureRule().evaluate(make_ctx(headers=headers)).status is status


def test_server_disclosure_no_headers_pass() -> None:
    finding = ServerDisclosureRule().evaluate(make_ctx(headers={}))
    assert finding.status is Status.PASS
    assert finding.message.code == "security.server-disclosure.none"


def test_server_disclosure_generic_server_header_passes() -> None:
    """Server header without version should PASS (informational only)."""
    finding = ServerDisclosureRule().evaluate(make_ctx(headers={"Server": "nginx"}))
    assert finding.status is Status.PASS
    assert finding.message.code == "security.server-disclosure.ok"
    assert "without version or framework disclosure" in finding.message.text
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["server"] == "nginx"


def test_server_disclosure_x_powered_by_framework_warns() -> None:
    """X-Powered-By revealing framework (no version) should WARN."""
    finding = ServerDisclosureRule().evaluate(make_ctx(headers={"X-Powered-By": "Express"}))
    assert finding.status is Status.WARN
    assert finding.message.code == "security.server-disclosure.framework-leak"
    assert "framework" in finding.message.text


# --- Best-practices rules ---


def test_best_practices_doctype() -> None:
    rule = DoctypeRule()
    assert rule.evaluate(make_ctx(GOOD_HTML)).status is Status.PASS
    no_doctype = "<html><head><title>T</title></head><body></body></html>"
    assert rule.evaluate(make_ctx(no_doctype)).status is Status.FAIL
    upper_doctype = "<!DOCTYPE HTML><html><head><title>T</title></head><body></body></html>"
    assert rule.evaluate(make_ctx(upper_doctype)).status is Status.PASS
    lower_doctype = "<!doctype html><html><head><title>T</title></head><body></body></html>"
    assert rule.evaluate(make_ctx(lower_doctype)).status is Status.PASS


def test_best_practices_charset() -> None:
    rule = CharsetRule()
    html_with_charset = (
        '<!doctype html><html><head><meta charset="utf-8"><title>T</title></head>'
        "<body></body></html>"
    )
    assert rule.evaluate(make_ctx(html_with_charset)).status is Status.PASS

    html_wrong_charset = (
        '<!doctype html><html><head><meta charset="iso-8859-1"><title>T</title></head>'
        "<body></body></html>"
    )
    finding = rule.evaluate(make_ctx(html_wrong_charset))
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.charset.mismatch"

    html_no_charset = "<!doctype html><html><head><title>T</title></head><body></body></html>"
    assert rule.evaluate(make_ctx(html_no_charset)).status is Status.FAIL

    # http-equiv content-type
    html_http_equiv = (
        '<!doctype html><html><head><meta http-equiv="Content-Type" '
        'content="text/html; charset=utf-8"><title>T</title></head><body></body></html>'
    )
    assert rule.evaluate(make_ctx(html_http_equiv)).status is Status.PASS


def test_best_practices_viewport() -> None:
    rule = ViewportRule()
    html_viewport = (
        '<!doctype html><html><head><meta name="viewport" '
        'content="width=device-width, initial-scale=1"><title>T</title></head>'
        "<body></body></html>"
    )
    assert rule.evaluate(make_ctx(html_viewport)).status is Status.PASS

    html_no_viewport = "<!doctype html><html><head><title>T</title></head><body></body></html>"
    assert rule.evaluate(make_ctx(html_no_viewport)).status is Status.FAIL

    html_no_device_width = (
        '<!doctype html><html><head><meta name="viewport" '
        'content="initial-scale=1"><title>T</title></head><body></body></html>'
    )
    finding = rule.evaluate(make_ctx(html_no_device_width))
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.viewport.no-device-width"

    # Scaling issues are now tested in accessibility tests
    html_user_scalable_no = (
        '<!doctype html><html><head><meta name="viewport" '
        'content="width=device-width, user-scalable=no"><title>T</title></head>'
        "<body></body></html>"
    )
    # best-practices viewport only checks width=device-width, scaling is in accessibility
    assert rule.evaluate(make_ctx(html_user_scalable_no)).status is Status.PASS

    html_max_scale = (
        '<!doctype html><html><head><meta name="viewport" '
        'content="width=device-width, maximum-scale=0.5"><title>T</title></head>'
        "<body></body></html>"
    )
    assert rule.evaluate(make_ctx(html_max_scale)).status is Status.PASS


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (200, Status.PASS),
        (201, Status.PASS),
        (299, Status.PASS),
        (301, Status.WARN),
        (302, Status.WARN),
        (307, Status.WARN),
        (400, Status.FAIL),
        (404, Status.FAIL),
        (500, Status.FAIL),
        (503, Status.FAIL),
    ],
)
def test_best_practices_http_status(status: int, expected: Status) -> None:
    rule = HttpStatusRule()
    assert rule.evaluate(make_ctx(status=status)).status is expected


def test_best_practices_deprecated_tags() -> None:
    rule = DeprecatedTagsRule()
    html_ok = "<!doctype html><html><head><title>T</title></head><body><p>OK</p></body></html>"
    assert rule.evaluate(make_ctx(html_ok)).status is Status.PASS

    html_center = (
        "<!doctype html><html><head><title>T</title></head><body><center>old</center></body></html>"
    )
    finding = rule.evaluate(make_ctx(html_center))
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.deprecated-tags.found"
    assert len(finding.evidence) == 1

    html_multiple = (
        "<!doctype html><html><head><title>T</title></head>"
        "<body><font>a</font><center>b</center><strike>c</strike></body></html>"
    )
    finding = rule.evaluate(make_ctx(html_multiple))
    assert finding.status is Status.WARN
    assert finding.metrics[0].value == 3


def test_best_practices_noopener() -> None:
    rule = NoopenerRule()
    html_ok = (
        "<!doctype html><html><head><title>T</title></head>"
        '<body><a href="https://example.com" target="_blank" rel="noopener">link</a>'
        "</body></html>"
    )
    assert rule.evaluate(make_ctx(html_ok)).status is Status.PASS

    html_missing = (
        "<!doctype html><html><head><title>T</title></head>"
        '<body><a href="https://example.com" target="_blank">link</a></body></html>'
    )
    finding = rule.evaluate(make_ctx(html_missing))
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.noopener.missing"

    html_noreferrer = (
        "<!doctype html><html><head><title>T</title></head>"
        '<body><a href="https://example.com" target="_blank" rel="noreferrer">link</a>'
        "</body></html>"
    )
    # noreferrer implies noopener in modern browsers
    assert rule.evaluate(make_ctx(html_noreferrer)).status is Status.PASS

    html_both = (
        "<!doctype html><html><head><title>T</title></head>"
        '<body><a href="https://example.com" target="_blank" rel="noopener noreferrer">link</a>'
        "</body></html>"
    )
    assert rule.evaluate(make_ctx(html_both)).status is Status.PASS

    # No target=_blank should not trigger
    html_normal = (
        "<!doctype html><html><head><title>T</title></head>"
        '<body><a href="https://example.com">link</a></body></html>'
    )
    assert rule.evaluate(make_ctx(html_normal)).status is Status.PASS


def test_best_practices_favicon() -> None:
    from helpers import make_page
    from webgrade.context import AnalysisContext
    from webgrade.source import FetchResult

    rule = FaviconRule()

    # No favicon link in HTML
    html_no_favicon = "<!doctype html><html><head><title>T</title></head><body></body></html>"
    ctx = AnalysisContext(make_page(html_no_favicon))
    finding = rule.evaluate(ctx)
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.favicon.missing-link"

    # Favicon link declared but not checked (resource not prefetched in unit test)
    html_with_favicon = (
        '<!doctype html><html><head><link rel="icon" href="/favicon.ico">'
        "<title>T</title></head><body></body></html>"
    )
    ctx = AnalysisContext(make_page(html_with_favicon))
    finding = rule.evaluate(ctx)
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.favicon.unchecked"

    # Favicon link declared and accessible (mock resource with string key "favicon")
    favicon_resource = FetchResult(
        requested_url="https://example.com/favicon.ico",
        final_url="https://example.com/favicon.ico",
        status_code=200,
        headers=(("content-type", "image/x-icon"),),
        body=b"fake",
        transfer_bytes=4,
        headers_ms=1.0,
        total_ms=2.0,
    )
    ctx = AnalysisContext(make_page(html_with_favicon), {"favicon": favicon_resource})
    finding = rule.evaluate(ctx)
    assert finding.status is Status.PASS
    assert finding.message.code == "best-practices.favicon.ok"

    # Favicon link declared but unreachable (non-2xx status)
    favicon_resource_404 = FetchResult(
        requested_url="https://example.com/favicon.ico",
        final_url="https://example.com/favicon.ico",
        status_code=404,
        headers=(("content-type", "text/html"),),
        body=b"not found",
        transfer_bytes=9,
        headers_ms=1.0,
        total_ms=2.0,
    )
    ctx = AnalysisContext(make_page(html_with_favicon), {"favicon": favicon_resource_404})
    finding = rule.evaluate(ctx)
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.favicon.unreachable"

    # Custom favicon href
    html_custom_favicon = (
        '<!doctype html><html><head><link rel="icon" href="/custom-icon.png">'
        "<title>T</title></head><body></body></html>"
    )
    custom_favicon_resource = FetchResult(
        requested_url="https://example.com/custom-icon.png",
        final_url="https://example.com/custom-icon.png",
        status_code=200,
        headers=(("content-type", "image/png"),),
        body=b"fake",
        transfer_bytes=4,
        headers_ms=1.0,
        total_ms=2.0,
    )
    ctx = AnalysisContext(make_page(html_custom_favicon), {"favicon": custom_favicon_resource})
    finding = rule.evaluate(ctx)
    assert finding.status is Status.PASS
    # Check that favicon_url metric reflects the custom href
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["favicon_url"] == "https://example.com/custom-icon.png"

    # Embedded data: favicon is valid without a network resource
    html_data_favicon = (
        '<!doctype html><html><head><link rel="icon" '
        'href="data:image/png;base64,AAAA"><title>T</title></head><body></body></html>'
    )
    ctx = AnalysisContext(make_page(html_data_favicon))
    finding = rule.evaluate(ctx)
    assert finding.status is Status.PASS
    assert finding.message.code == "best-practices.favicon.ok"

    # Malformed href does not crash the rule
    html_malformed_favicon = (
        '<!doctype html><html><head><link rel="icon" href="http://[">'
        "<title>T</title></head><body></body></html>"
    )
    ctx = AnalysisContext(make_page(html_malformed_favicon))
    finding = rule.evaluate(ctx)
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.favicon.unchecked"


@pytest.mark.parametrize(
    "href",
    [
        "data:image/png;base64,AAAA",
        "data:image/svg+xml,%3Csvg%3E%3C/svg%3E",
        "data:image/svg+xml;charset=utf-8,<svg></svg>",
        "data:IMAGE/GIF;base64,AAAA",
    ],
)
def test_favicon_valid_data_url_passes_without_resource(href: str) -> None:
    html = (
        '<!doctype html><html><head><link rel="icon" '
        f'href="{href}"><title>T</title></head><body></body></html>'
    )
    finding = FaviconRule().evaluate(make_ctx(html))
    assert finding.status is Status.PASS
    assert finding.message.code == "best-practices.favicon.ok"


@pytest.mark.parametrize(
    "href",
    [
        "data:",
        "data:image/png",
        "data:image/png,",
        "data:image/png;base64,",
        "data:text/plain,hello",
        "data:;base64,AAAA",
        "data:image/,AAAA",
        "data:image/png;base64,!!!",
        "data:image/png;base64,AAA",
        "data:image/png,%ZZ",
        "data:image/png,%",
        "data:image/png;base64,AAAA;foo",
    ],
)
def test_favicon_invalid_data_url_warns_without_resource(href: str) -> None:
    html = (
        '<!doctype html><html><head><link rel="icon" '
        f'href="{href}"><title>T</title></head><body></body></html>'
    )
    finding = FaviconRule().evaluate(make_ctx(html))
    assert finding.status is Status.WARN
    assert finding.message.code == "best-practices.favicon.invalid-data"
