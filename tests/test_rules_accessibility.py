"""Tests for Accessibility rules."""

import pytest

from helpers import make_ctx
from webgrade.models import Status
from webgrade.rules.accessibility.aria_sanity import AriaSanityRule
from webgrade.rules.accessibility.duplicate_ids import DuplicateIdsRule
from webgrade.rules.accessibility.form_labels import FormLabelsRule
from webgrade.rules.accessibility.heading_order import HeadingOrderRule
from webgrade.rules.accessibility.html_lang import HtmlLangRule
from webgrade.rules.accessibility.img_alt import ImgAltRule
from webgrade.rules.accessibility.landmarks import LandmarksRule
from webgrade.rules.accessibility.link_button_names import LinkButtonNamesRule
from webgrade.rules.accessibility.viewport import ViewportRule

# --- HtmlLangRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        ('<html lang="en"><head><title>Test</title></head><body></body></html>', Status.PASS),
        ('<html lang="en-US"><head><title>Test</title></head><body></body></html>', Status.PASS),
        ('<html lang="zh-Hans"><head><title>Test</title></head><body></body></html>', Status.PASS),
        ('<html lang=""><head><title>Test</title></head><body></body></html>', Status.FAIL),
        ("<html><head><title>Test</title></head><body></body></html>", Status.FAIL),
        (
            '<html lang="invalid-code"><head><title>Test</title></head><body></body></html>',
            Status.WARN,
        ),
        ("<head><title>Test</title></head><body></body></html>", Status.FAIL),  # no html tag
    ],
)
def test_html_lang(html: str, status: Status) -> None:
    assert HtmlLangRule().evaluate(make_ctx(html)).status is status


def test_html_lang_metrics() -> None:
    finding = HtmlLangRule().evaluate(
        make_ctx('<html lang="en"><head><title>Test</title></head><body></body></html>')
    )
    assert finding.metrics[0].name == "has_lang_attr"
    assert finding.metrics[0].value is True


# --- FormLabelsRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: properly labeled inputs
        (
            '<form><label for="name">Name</label><input id="name" name="name"></form>',
            Status.PASS,
        ),
        (
            '<form><input aria-label="Email" name="email"></form>',
            Status.PASS,
        ),
        (
            '<form><input aria-labelledby="label1" name="email">'
            '<span id="label1">Email</span></form>',
            Status.PASS,
        ),
        (
            '<form><label>Name<input name="name"></label></form>',
            Status.PASS,
        ),
        # FAIL: missing labels
        (
            '<form><input name="name"></form>',
            Status.FAIL,
        ),
        (
            '<form><input name="name"><input name="email"></form>',
            Status.FAIL,
        ),
        # WARN: title only
        (
            '<form><input title="Name" name="name"></form>',
            Status.WARN,
        ),
        # Excluded types (hidden, submit, reset, button, image don't need labels)
        (
            '<form><input type="hidden" name="csrf"><input type="submit" value="Go"></form>',
            Status.SKIP,  # no controls requiring labels
        ),
        # Checkbox and radio DO need labels
        (
            '<form><input type="checkbox" name="agree"></form>',
            Status.FAIL,  # checkboxes need labels
        ),
        (
            '<form><input type="radio" name="opt"></form>',
            Status.FAIL,  # radios need labels
        ),
        # Disabled/hidden - skipped (no controls to check)
        (
            '<form><input name="name" disabled></form>',
            Status.SKIP,  # disabled - no controls checked
        ),
        (
            '<form><input name="name" aria-hidden="true"></form>',
            Status.SKIP,  # aria-hidden - no controls checked
        ),
        (
            '<form><input name="name" style="display:none"></form>',
            Status.SKIP,  # display:none - no controls checked
        ),
        # Hidden via ancestor aria-hidden, role=presentation, style
        (
            '<div aria-hidden="true"><form><input name="name"></form></div>',
            Status.SKIP,
        ),
        # role=presentation/none does not hide descendants from the accessibility tree
        (
            '<div role="presentation"><form><input name="name"></form></div>',
            Status.FAIL,
        ),
        (
            '<div role="none"><form><input name="name"></form></div>',
            Status.FAIL,
        ),
        (
            '<div style="display:none"><form><input name="name"></form></div>',
            Status.SKIP,
        ),
        (
            '<div style="visibility:hidden"><form><input name="name"></form></div>',
            Status.SKIP,
        ),
        # No controls
        ("<p>No forms here</p>", Status.SKIP),
        ("<form></form>", Status.SKIP),
    ],
)
def test_form_labels(html: str, status: Status) -> None:
    assert FormLabelsRule().evaluate(make_ctx(f"<html><body>{html}</body></html>")).status is status


def test_form_labels_metrics() -> None:
    finding = FormLabelsRule().evaluate(
        make_ctx('<html><body><form><input name="a"></form></body></html>')
    )
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["controls_checked"] == 1
    assert metrics["controls_missing_labels"] == 1


# --- LinkButtonNamesRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: named links/buttons
        ('<a href="/">Home</a>', Status.PASS),
        ('<a href="/" aria-label="Home">🏠</a>', Status.PASS),
        ("<button>Submit</button>", Status.PASS),
        ('<button aria-label="Close">x</button>', Status.PASS),
        ('<input type="submit" value="Search">', Status.PASS),
        ('<input type="button" value="Click">', Status.PASS),
        ('<input type="image" alt="Search" src="search.png">', Status.PASS),
        # PASS: aria-labelledby
        (
            '<span id="lbl">Label</span><a href="/" aria-labelledby="lbl"></a>',
            Status.PASS,
        ),
        # FAIL: missing names
        ('<a href="/"></a>', Status.FAIL),
        ("<button></button>", Status.FAIL),
        ('<input type="submit">', Status.FAIL),
        # WARN: generic link text
        ('<a href="/">Click here</a>', Status.WARN),
        ('<a href="/">Read more</a>', Status.WARN),
        ('<a href="/">Learn more</a>', Status.WARN),
        # Skip: anchors without href
        ('<a name="anchor">Anchor</a>', Status.SKIP),
        # Disabled/hidden - skipped (including ancestor aria-hidden)
        ('<a href="/" disabled>Link</a>', Status.SKIP),
        ('<button aria-hidden="true">Hidden</button>', Status.SKIP),
        ('<div aria-hidden="true"><a href="/">Link</a></div>', Status.SKIP),
        # role=presentation/none does not hide descendants from the accessibility tree
        ('<div role="presentation"><a href="/">Home</a></div>', Status.PASS),
        ('<div role="none"><a href="/">Home</a></div>', Status.PASS),
        ('<div role="presentation"><a href="/"></a></div>', Status.FAIL),
        ('<div role="none"><button></button></div>', Status.FAIL),
        (
            '<div role="presentation"><a href="/" style="display:none">Link</a></div>',
            Status.SKIP,
        ),
        (
            '<div role="none"><button aria-hidden="true">Hidden</button></div>',
            Status.SKIP,
        ),
        ('<div style="display:none"><a href="/">Link</a></div>', Status.SKIP),
        ('<div style="visibility:hidden"><a href="/">Link</a></div>', Status.SKIP),
        # No elements
        ("<p>No links</p>", Status.SKIP),
    ],
)
def test_link_button_names(html: str, status: Status) -> None:
    ctx = make_ctx(f"<html><body>{html}</body></html>")
    assert LinkButtonNamesRule().evaluate(ctx).status is status


def test_link_button_names_skip_link() -> None:
    # Skip links should not trigger warnings - they have accessible name
    finding = LinkButtonNamesRule().evaluate(
        make_ctx('<html><body><a href="#main">Skip to main content</a></body></html>')
    )
    assert finding.status is Status.PASS


# --- HeadingOrderRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: proper hierarchy
        ("<h1>Main</h1><h2>Sub</h2><h3>Sub-sub</h3>", Status.PASS),
        ("<h1>Main</h1><h2>Sub1</h2><h2>Sub2</h2>", Status.PASS),
        ("<h1>Main</h1>", Status.PASS),
        # WARN: first heading not h1
        ("<h2>First</h2><h3>Second</h3>", Status.WARN),
        ("<h3>First</h3>", Status.WARN),
        # WARN: skipped levels
        ("<h1>Main</h1><h3>Skipped h2</h3>", Status.WARN),
        ("<h1>Main</h1><h4>Skipped h2,h3</h4>", Status.WARN),
        ("<h2>First</h2><h4>Skipped h3</h4>", Status.WARN),  # also first not h1
        # Multiple skips
        ("<h1>Main</h1><h3>Skip</h3><h5>Skip</h5>", Status.WARN),
        # SKIP: no headings
        ("<p>No headings</p>", Status.SKIP),
    ],
)
def test_heading_order(html: str, status: Status) -> None:
    ctx = make_ctx(f"<html><body>{html}</body></html>")
    assert HeadingOrderRule().evaluate(ctx).status is status


def test_heading_order_metrics() -> None:
    finding = HeadingOrderRule().evaluate(
        make_ctx("<html><body><h1>Main</h1><h3>Skip</h3></body></html>")
    )
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["headings_found"] == 2
    assert metrics["level_skips"] == 1


# --- LandmarksRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: proper landmarks with main
        (
            "<main>Main</main><nav>Nav</nav><aside>Aside</aside>",
            Status.PASS,
        ),
        (
            '<div role="main">Main</div><div role="navigation">Nav</div>',
            Status.PASS,
        ),
        (
            "<header>Header</header><main>Main</main><footer>Footer</footer>",
            Status.PASS,
        ),
        # WARN: landmarks present but missing main
        (
            '<form aria-label="Search"><input></form>',
            Status.WARN,
        ),
        (
            '<section aria-label="News"><h2>News</h2></section>',
            Status.WARN,
        ),
        # WARN: missing main
        ("<nav>Nav</nav><aside>Aside</aside>", Status.WARN),
        ("<header>Header</header><footer>Footer</footer>", Status.WARN),
        # FAIL: section/form without accessible name are NOT landmarks
        ("<section>No name</section>", Status.FAIL),
        ("<form><input></form>", Status.FAIL),
        # FAIL: no landmarks
        ("<div>Just a div</div>", Status.FAIL),
        ("<p>Content</p>", Status.FAIL),
    ],
)
def test_landmarks(html: str, status: Status) -> None:
    ctx = make_ctx(f"<html><body>{html}</body></html>")
    assert LandmarksRule().evaluate(ctx).status is status


# --- ViewportRule tests ---
# Note: width=device-width is now checked in best-practices.viewport
# This rule only checks scaling/zoom accessibility issues
# maximum-scale < 2.0 now fails (WCAG 1.4.4: 200% zoom)


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: no zoom blocking
        (
            '<head><meta name="viewport" content="width=device-width, initial-scale=1"></head>',
            Status.PASS,
        ),
        (
            '<head><meta name="viewport" content="width=device-width, '
            'initial-scale=1, user-scalable=yes"></head>',
            Status.PASS,
        ),
        (
            '<head><meta name="viewport" content="initial-scale=1"></head>',
            Status.PASS,  # no zoom blocking (width check is in best-practices)
        ),
        (
            '<head><meta name="viewport" content="width=1024"></head>',
            Status.PASS,  # no zoom blocking
        ),
        # PASS: maximum-scale >= 2.0
        (
            '<head><meta name="viewport" content="width=device-width, maximum-scale=2.0"></head>',
            Status.PASS,
        ),
        (
            '<head><meta name="viewport" content="width=device-width, maximum-scale=5.0"></head>',
            Status.PASS,
        ),
        # FAIL: user-scalable=no
        (
            '<head><meta name="viewport" content="width=device-width, user-scalable=no"></head>',
            Status.FAIL,
        ),
        # FAIL: maximum-scale < 2.0 (blocks 200% zoom)
        (
            '<head><meta name="viewport" content="width=device-width, maximum-scale=0.5"></head>',
            Status.FAIL,
        ),
        (
            '<head><meta name="viewport" content="width=device-width, maximum-scale=1.5"></head>',
            Status.FAIL,
        ),
        # WARN: missing viewport
        ("<head><title>Test</title></head>", Status.WARN),
        # WARN: minimum-scale > 1 (prevents zoom out)
        (
            '<head><meta name="viewport" content="width=device-width, minimum-scale=2.0"></head>',
            Status.WARN,
        ),
        # Malformed maximum-scale - ignored
        (
            '<head><meta name="viewport" '
            'content="width=device-width, maximum-scale=invalid"></head>',
            Status.PASS,
        ),
    ],
)
def test_viewport(html: str, status: Status) -> None:
    assert ViewportRule().evaluate(make_ctx(f"<html>{html}<body></body></html>")).status is status


# --- DuplicateIdsRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: unique IDs
        ('<div id="a"></div><div id="b"></div>', Status.PASS),
        ('<div id="header"></div><span id="footer"></span>', Status.PASS),
        # FAIL: duplicate IDs
        ('<div id="foo"></div><div id="foo"></div>', Status.FAIL),
        ('<div id="x"></div><span id="x"></span><p id="x"></p>', Status.FAIL),
        # No IDs
        ("<div></div><span></span>", Status.PASS),
    ],
)
def test_duplicate_ids(html: str, status: Status) -> None:
    ctx = make_ctx(f"<html><body>{html}</body></html>")
    assert DuplicateIdsRule().evaluate(ctx).status is status


def test_duplicate_ids_metrics() -> None:
    finding = DuplicateIdsRule().evaluate(
        make_ctx('<html><body><div id="a"></div><div id="a"></div><div id="b"></div></body></html>')
    )
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["total_ids"] == 2
    assert metrics["duplicate_id_count"] == 1
    assert metrics["total_duplicate_occurrences"] == 2


# --- AriaSanityRule tests ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        # PASS: valid ARIA
        ('<button aria-pressed="false">Toggle</button>', Status.PASS),
        ('<div role="button" tabindex="0" aria-label="Click">Click</div>', Status.PASS),
        ('<div role="main"></div>', Status.PASS),
        ('<input aria-required="true">', Status.PASS),
        ('<div aria-hidden="true">Hidden</div>', Status.PASS),
        # FAIL: invalid boolean values
        ('<div aria-hidden="yes"></div>', Status.FAIL),
        ('<button aria-pressed="maybe"></button>', Status.FAIL),
        # FAIL: missing required attributes
        ('<div role="slider"></div>', Status.FAIL),
        # needs aria-valuemin, aria-valuemax, aria-valuenow
        ('<div role="checkbox"></div>', Status.FAIL),  # needs aria-checked
        # FAIL: broken IDREF
        ('<div aria-labelledby="nonexistent">Label</div>', Status.FAIL),
        ('<div aria-describedby="missing"></div>', Status.FAIL),
        # WARN: unknown role
        ('<div role="invalid-role"></div>', Status.WARN),  # unknown role -> warning
        # FAIL: aria-level invalid
        ('<h2 aria-level="0">Heading</h2>', Status.FAIL),
        ('<h2 aria-level="not-a-number">Heading</h2>', Status.FAIL),
        # FAIL: posinset > setsize
        ('<div role="option" aria-posinset="5" aria-setsize="3"></div>', Status.FAIL),
        # WARN: unknown role
        ('<div role="custom-widget"></div>', Status.WARN),
        # WARN: aria-hidden on focusable
        ('<a href="#" aria-hidden="true">Link</a>', Status.WARN),
        ('<button aria-hidden="true">Button</button>', Status.WARN),
        ('<input aria-hidden="true">', Status.WARN),
        ('<div tabindex="0" aria-hidden="true">Focusable</div>', Status.WARN),
        # Empty aria-labelledby
        ('<div aria-labelledby=""></div>', Status.FAIL),
        # Valid IDREF
        (
            '<span id="label">Label</span><div aria-labelledby="label">Content</div>',
            Status.PASS,
        ),
        (
            '<span id="desc">Desc</span><div aria-describedby="desc">Content</div>',
            Status.PASS,
        ),
        # No ARIA
        ("<div>No ARIA here</div>", Status.PASS),
    ],
)
def test_aria_sanity(html: str, status: Status) -> None:
    assert AriaSanityRule().evaluate(make_ctx(f"<html><body>{html}</body></html>")).status is status


def test_aria_sanity_metrics() -> None:
    finding = AriaSanityRule().evaluate(
        make_ctx('<html><body><div aria-hidden="yes"></div></body></html>')
    )
    metrics = {m.name: m.value for m in finding.metrics}
    assert metrics["elements_with_aria"] == 1
    assert metrics["aria_errors"] == 1
    assert metrics["aria_warnings"] == 0


# --- ImgAltRule tests (existing) ---


@pytest.mark.parametrize(
    ("html", "status"),
    [
        ('<img src="a.png" alt="Description">', Status.PASS),
        ('<img src="a.png" alt="">', Status.PASS),
        ('<img src="a.png" role="presentation">', Status.SKIP),  # decorative, no informative images
        ('<img src="a.png" aria-hidden="true">', Status.SKIP),  # hidden, no informative images
        ('<img src="a.png">', Status.FAIL),
        ("<p>No images</p>", Status.SKIP),
    ],
)
def test_img_alt(html: str, status: Status) -> None:
    assert ImgAltRule().evaluate(make_ctx(f"<html><body>{html}</body></html>")).status is status


# --- Message code namespace validation ---


def test_all_accessibility_rules_have_namespaced_codes() -> None:
    rules_and_ctxs = [
        (
            HtmlLangRule(),
            make_ctx('<html lang="en"><head><title>Test</title></head><body></body></html>'),
        ),
        (
            HtmlLangRule(),
            make_ctx("<html><head><title>Test</title></head><body></body></html>"),
        ),
        (
            HtmlLangRule(),
            make_ctx('<html lang="invalid"><head><title>Test</title></head><body></body></html>'),
        ),
        (
            FormLabelsRule(),
            make_ctx('<html><body><form><input name="x"></form></body></html>'),
        ),
        (
            FormLabelsRule(),
            make_ctx(
                '<html><body><form><label for="x">X</label><input id="x" '
                'name="x"></form></body></html>'
            ),
        ),
        (
            FormLabelsRule(),
            make_ctx('<html><body><form><input title="x" name="x"></form></body></html>'),
        ),
        (LinkButtonNamesRule(), make_ctx('<html><body><a href="/"></a></body></html>')),
        (LinkButtonNamesRule(), make_ctx('<html><body><a href="/">Home</a></body></html>')),
        (
            LinkButtonNamesRule(),
            make_ctx('<html><body><a href="/">Click here</a></body></html>'),
        ),
        (HeadingOrderRule(), make_ctx("<html><body><h2>First</h2></body></html>")),
        (
            HeadingOrderRule(),
            make_ctx("<html><body><h1>Main</h1><h3>Skip</h3></body></html>"),
        ),
        (HeadingOrderRule(), make_ctx("<html><body><p>No headings</p></body></html>")),
        (LandmarksRule(), make_ctx("<html><body><div>No landmarks</div></body></html>")),
        (LandmarksRule(), make_ctx("<html><body><main>Main</main></body></html>")),
        (
            LandmarksRule(),
            make_ctx("<html><body><section>Unnamed</section></body></html>"),
        ),
        (
            ViewportRule(),
            make_ctx(
                '<html><head><meta name="viewport" content="user-scalable=no">'
                "</head><body></body></html>"
            ),
        ),
        (
            ViewportRule(),
            make_ctx(
                '<html><head><meta name="viewport" content="width=device-width">'
                "</head><body></body></html>"
            ),
        ),
        (
            ViewportRule(),
            make_ctx("<html><head><title>Test</title></head><body></body></html>"),
        ),
        (
            DuplicateIdsRule(),
            make_ctx('<html><body><div id="x"></div><div id="x"></div></body></html>'),
        ),
        (
            DuplicateIdsRule(),
            make_ctx('<html><body><div id="a"></div><div id="b"></div></body></html>'),
        ),
        (
            AriaSanityRule(),
            make_ctx('<html><body><div aria-hidden="yes"></div></body></html>'),
        ),
        (
            AriaSanityRule(),
            make_ctx('<html><body><div role="slider"></div></body></html>'),
        ),
        (
            AriaSanityRule(),
            make_ctx('<html><body><div aria-labelledby="missing"></div></body></html>'),
        ),
        (
            AriaSanityRule(),
            make_ctx('<html><body><div role="unknown-role"></div></body></html>'),
        ),
        (
            AriaSanityRule(),
            make_ctx('<html><body><a href="#" aria-hidden="true">Link</a></body></html>'),
        ),
        (
            ImgAltRule(),
            make_ctx('<html><body><img src="x.png"></body></html>'),
        ),
        (
            ImgAltRule(),
            make_ctx('<html><body><img src="x.png" alt="Desc"></body></html>'),
        ),
        (
            ImgAltRule(),
            make_ctx("<html><body><p>No images</p></body></html>"),
        ),
    ]

    for rule, ctx in rules_and_ctxs:
        finding = rule.evaluate(ctx)
        assert finding.message.code.startswith(rule.id + "."), f"{rule.id}: {finding.message.code}"
        if finding.recommendation is not None:
            assert finding.recommendation.code.startswith(rule.id + "."), (
                f"{rule.id}: {finding.recommendation.code}"
            )
