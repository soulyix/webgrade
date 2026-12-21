"""Tests for the standalone HTML5 report generator: structure, localization, XSS."""

import re

import pytest
from bs4 import BeautifulSoup, Tag

from helpers import FakeFetcher, make_page
from webgrade.engine import AnalysisEngine
from webgrade.models import (
    Category,
    CategoryScore,
    Message,
    Metric,
    Report,
    RuleResult,
    ScoreCard,
    Status,
)
from webgrade.reporting import get_generator
from webgrade.reporting.html_report import _SCRIPT
from webgrade.rules.builtin import build_default_registry

URL = "http://example.com/"


def _text(node: Tag | None) -> str:
    assert node is not None
    return node.get_text()


def _tag(node: Tag | None) -> Tag:
    assert node is not None
    return node


async def _report() -> Report:
    page = make_page(
        url=URL, html="<html><head><title>x</title></head><body><img src='é.png'></body></html>"
    )
    return await AnalysisEngine(build_default_registry(), FakeFetcher({URL: page})).analyze(URL)


def _synthetic_report(report: Report) -> Report:
    def make(
        rule_id: str,
        status: Status,
        message: str,
        *,
        recommendation: str | None = None,
        metrics: tuple[Metric, ...] = (),
        evidence: tuple[str, ...] = (),
    ) -> RuleResult:
        return RuleResult(
            rule_id=rule_id,
            title="T",
            category=Category.SEO,
            weight=1.0,
            status=status,
            message=Message.of(f"{rule_id}.test", message),
            recommendation=(
                Message.of(f"{rule_id}.advice", recommendation)
                if recommendation is not None
                else None
            ),
            metrics=metrics,
            evidence=evidence,
            duration_ms=0.1,
        )

    results = (
        make("seo.z", Status.PASS, "ok"),
        make(
            "seo.b",
            Status.FAIL,
            "bad b",
            recommendation="fix b",
            metrics=(Metric(name="length", value=1, unit="chars"),),
            evidence=("é.png",),
        ),
        make("seo.a", Status.FAIL, "bad a", recommendation="fix a"),
        make("seo.c", Status.WARN, "warn c"),
        make("seo.d", Status.SKIP, "skip d"),
        make("seo.e", Status.ERROR, "error e"),
    )
    return report.model_copy(update={"results": results})


@pytest.mark.asyncio
async def test_html_report_is_valid_html5_structure() -> None:
    report = await _report()
    html = get_generator("html").render(report)
    assert html.startswith("<!DOCTYPE html>")
    assert html.endswith("</html>")
    for token in (
        '<html lang="en">',
        '<meta charset="utf-8">',
        "<title>",
        "</title>",
        "<body>",
        "</body>",
    ):
        assert token in html, token
    # Meta viewport for proper scaling.
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    # Section headings.
    assert "<h2>Page information</h2>" in html
    assert "<h2>Overall score</h2>" in html
    assert "<h2>Category scores</h2>" in html
    assert "<h2>Rule results</h2>" in html
    # Page info values.
    assert URL in html
    assert f"HTTP status</td><td>{report.page.status_code}</td>" in html
    assert f"{report.page.size_bytes} bytes" in html
    assert f"{report.page.total_ms:.1f} ms" in html
    # Overall score.
    assert f"Overall: {report.score.overall:.1f} ({report.score.grade})" in html
    # All results are always shown, including PASS and SKIP.
    for result in report.results:
        assert f'<span class="rule-id">{result.rule_id}</span>' in html
        assert result.status.value in html
    # The Checks counter reflects the total number of checks.
    assert f"Checks: {len(report.results)}" in html


@pytest.mark.asyncio
async def test_html_report_shows_all_results_always() -> None:
    report = _synthetic_report(await _report())
    brief = get_generator("html").render(report)
    full = get_generator("html").render(report, verbose=True)
    # All results (incl. PASS/SKIP) are shown regardless of verbose.
    for result in report.results:
        assert f'<span class="rule-id">{result.rule_id}</span>' in brief
        assert f'<span class="rule-id">{result.rule_id}</span>' in full
        assert result.status.value in brief
    # The Checks counter reflects the total number of checks, in both locales.
    assert f"Checks: {len(report.results)}" in brief
    assert f"Проверок: {len(report.results)}" in get_generator("html").render(report, locale="ru")
    # Metrics and evidence depend on verbose only.
    assert "length = 1 chars" not in brief
    assert "é.png" not in brief
    assert "length = 1 chars" in full
    assert "é.png" in full


def _localized_title(report: Report, rule_id: str, locale: str) -> str:
    html = get_generator("html").render(report, locale=locale)
    match = re.search(
        rf'<span class="rule-id">{re.escape(rule_id)}</span>.*?'
        r'<h3 class="rule-title">(.*?)</h3>',
        html,
    )
    assert match is not None, f"{rule_id} not found in {locale} HTML"
    return match.group(1)


@pytest.mark.asyncio
async def test_html_report_localizes_titles_and_categories() -> None:
    report = await _report()
    en_title = _localized_title(report, "seo.title", "en")
    ru_title = _localized_title(report, "seo.title", "ru")
    # Titles are HTML-escaped (they may contain markup from page data).
    assert en_title == "Document &lt;title&gt;"
    assert ru_title == "Заголовок &lt;title&gt;"
    # Category names come from the shared catalogs.
    assert "<td>SEO</td>" in get_generator("html").render(report, locale="en")
    assert "<td>SEO</td>" in get_generator("html").render(report, locale="ru")


@pytest.mark.asyncio
async def test_html_report_translates_categories_and_captions() -> None:
    report = await _report()
    en_html = get_generator("html").render(report)
    ru_html = get_generator("html").render(report, locale="ru")

    # Translated category names come from the shared catalogs.
    assert "<td>SEO</td>" in en_html
    assert "<td>SEO</td>" in ru_html  # "category.seo" is "SEO" in both locales
    assert "<td>Performance</td>" in en_html
    assert "<td>Производительность</td>" in ru_html
    assert "<td>Доступность</td>" in ru_html
    assert "<td>Best Practices</td>" in en_html

    # HTML caption labels are localized.
    assert "<h2>Page information</h2>" in en_html
    assert "<h2>Информация о странице</h2>" in ru_html  # noqa: RUF001
    assert "<h2>Overall score</h2>" in en_html
    assert "<h2>Общая оценка</h2>" in ru_html
    assert "<h2>Category scores</h2>" in en_html
    assert "<h2>Оценки по категориям</h2>" in ru_html
    assert "<h2>Rule results</h2>" in en_html
    assert "<h2>Результаты проверок</h2>" in ru_html
    assert f"Checks: {len(report.results)}" in en_html
    assert f"Проверок: {len(report.results)}" in ru_html
    assert "<strong>Message:</strong>" in en_html
    assert "<strong>Сообщение:</strong>" in ru_html
    assert "<td>Performance</td>" in en_html
    assert "<td>Производительность</td>" in ru_html
    assert "<td>Доступность</td>" in ru_html


@pytest.mark.asyncio
async def test_html_report_machine_fields_identical_between_locales() -> None:
    report = await _report()
    generator = get_generator("html")
    en = generator.render(report, verbose=True, locale="en")
    ru = generator.render(report, verbose=True, locale="ru")

    # Rule ids, statuses, scores, grades and counts stay language-neutral;
    # only prose (labels, titles, the "Overall:" line) is translated.
    for result in report.results:
        assert result.rule_id in en
        assert result.rule_id in ru
        assert result.status.value in en
        assert result.status.value in ru
    for category_score in report.score.categories:
        if category_score.score is not None:
            score_text = f"{category_score.score:.1f} ({category_score.grade})"
            assert score_text in en
            assert score_text in ru
        for status in Status:
            assert str(category_score.counts.get(status, 0)) in en
            assert str(category_score.counts.get(status, 0)) in ru


@pytest.mark.asyncio
async def test_html_report_escapes_xss_in_page_data() -> None:
    report = await _report()
    malicious_url = 'http://example.com/<script>alert("x")</script>'
    page = report.page.model_copy(
        update={
            "requested_url": malicious_url,
            "final_url": malicious_url,
        }
    )
    report = report.model_copy(update={"page": page})
    html = get_generator("html").render(report)
    # Escaped in text nodes and attribute values alike.
    assert "&lt;script&gt;" in html
    assert "&quot;x&quot;" in html
    # Raw dangerous markup must never leak through.
    assert '<script>alert("x")</script>' not in html
    assert "onerror=" not in html


@pytest.mark.asyncio
async def test_html_report_escapes_xss_in_results() -> None:
    report = _synthetic_report(await _report())
    malicious = '<img src="x" onerror="alert(1)">'
    report = report.model_copy(
        update={
            "results": tuple(
                r.model_copy(
                    update={
                        "message": Message.of(
                            f"{r.rule_id}.m", f'evidence: {malicious} & "quotes"'
                        ),
                        "evidence": (malicious,),
                    }
                )
                for r in report.results
            )
        }
    )
    html = get_generator("html").render(report, verbose=True)
    assert "&lt;img src=&quot;x&quot; onerror=&quot;alert(1)&quot;&gt;" in html
    assert malicious not in html
    assert "<img" not in html
    # The attribute name may appear, but never with a raw quote that could close it.
    assert 'onerror="' not in html
    assert "onerror='" not in html
    assert "&amp;" in html
    assert "&quot;" in html
    # HTML-specific labels fall back to English defaults in both locales.
    assert "Evidence" in html
    html_ru = get_generator("html").render(report, verbose=True, locale="ru")
    assert "&lt;img" in html_ru


_EXECUTABLE_ELEMENTS: frozenset[str] = frozenset({"script", "iframe", "object", "embed", "applet"})
_URL_ATTRIBUTES: tuple[str, ...] = ("href", "src", "action", "formaction")


def _assert_no_executable_markup(soup: BeautifulSoup) -> None:
    # Exactly one trusted, static, inline script implements progressive enhancement.
    scripts = soup.find_all("script")
    assert len(scripts) == 1
    script = scripts[0]
    assert script.get("src") is None
    assert script.get("type") in (None, "text/javascript")
    assert script.string == _SCRIPT
    for element in soup.find_all():
        if element.name == "script":
            continue
        assert element.name not in _EXECUTABLE_ELEMENTS
        for attribute in element.attrs:
            assert not attribute.lower().startswith("on")
    for attribute in _URL_ATTRIBUTES:
        for element in soup.find_all():
            if attribute not in element.attrs:
                continue
            value = element[attribute]
            if isinstance(value, list):
                value = " ".join(value)
            assert not str(value).strip().lower().startswith("javascript:")


@pytest.mark.asyncio
async def test_html_report_has_no_executable_markup_from_untrusted_data() -> None:
    report = await _report()
    malicious_url = 'http://example.com/<script>alert("x")</script>'
    page = report.page.model_copy(
        update={"requested_url": malicious_url, "final_url": malicious_url}
    )
    malicious = '<img src="x" onerror="alert(1)">'
    report = report.model_copy(
        update={
            "page": page,
            "results": tuple(
                r.model_copy(
                    update={
                        "message": Message.of(
                            f"{r.rule_id}.m", f'evidence: {malicious} & "quotes"'
                        ),
                        "recommendation": Message.of(f"{r.rule_id}.fix", f"fix: {malicious}"),
                        "evidence": (malicious,),
                        "metrics": (Metric(name=malicious, value=1),),
                    }
                )
                for r in report.results
            ),
        }
    )
    html = get_generator("html").render(report, verbose=True, locale="ru")
    soup = BeautifulSoup(html, "html.parser")

    _assert_no_executable_markup(soup)

    # Untrusted strings enter the DOM only as escaped text, never as markup.
    assert "&lt;script&gt;" in html
    assert malicious not in html
    assert "<img" not in html
    assert 'onerror="' not in html
    assert "onerror='" not in html
    assert "&amp;" in html
    assert "&quot;" in html


@pytest.mark.asyncio
async def test_html_report_filter_controls_are_localized_and_keyboard_accessible() -> None:
    report = await _report()
    generator = get_generator("html")
    total = len(report.results)
    expected = {
        "en": {
            "filters": "Filters",
            "status": "Status",
            "category": "Category",
            "all_statuses": "All statuses",
            "all_categories": "All categories",
            "search": "Search",
            "hint": "Search by rule ID, title or message",
            "reset": "Reset filters",
            "count_template": "Showing {visible} of {total}",
            "count": f"Showing {total} of {total}",
            "empty": "No results match the current filters.",
        },
        "ru": {
            "filters": "Фильтры",
            "status": "Статус",
            "category": "Категория",
            "all_statuses": "Все статусы",  # noqa: RUF001
            "all_categories": "Все категории",  # noqa: RUF001
            "search": "Поиск",
            "hint": "Поиск по ID, названию или сообщению правила",
            "reset": "Сбросить фильтры",
            "count_template": "Показано {visible} из {total}",
            "count": f"Показано {total} из {total}",
            "empty": "Нет результатов, соответствующих фильтрам.",
        },
    }
    expected_categories = sorted({result.category.value for result in report.results})

    for locale, texts in expected.items():
        soup = BeautifulSoup(generator.render(report, locale=locale), "html.parser")
        controls = _tag(soup.find("div", class_="report-controls"))
        assert controls["role"] == "group"
        assert controls["aria-label"] == texts["filters"]

        # Visible labels are associated with focusable native controls.
        labels = {_tag(label).get("for"): _text(label) for label in controls.find_all("label")}
        assert labels == {
            "filter-status": texts["status"],
            "filter-category": texts["category"],
            "filter-search": texts["search"],
        }
        for target in ("filter-status", "filter-category", "filter-search"):
            assert controls.find(id=target) is not None

        status_select = _tag(controls.find("select", id="filter-status"))
        status_values = [option["value"] for option in status_select.find_all("option")]
        assert status_values == ["", "PASS", "WARN", "FAIL", "SKIP", "ERROR"]
        assert _text(status_select.find("option")) == texts["all_statuses"]

        category_select = _tag(controls.find("select", id="filter-category"))
        category_values = [option["value"] for option in category_select.find_all("option")]
        assert category_values == ["", *expected_categories]
        assert _text(category_select.find("option")) == texts["all_categories"]
        if locale == "ru":
            localized = {
                option["value"]: _text(option) for option in category_select.find_all("option")
            }
            assert localized["performance"] == "Производительность"

        search_input = _tag(controls.find("input", id="filter-search"))
        assert search_input["type"] == "search"
        assert search_input["autocomplete"] == "off"
        assert search_input["placeholder"] == texts["hint"]
        assert search_input["aria-label"] == texts["hint"]

        reset = _tag(controls.find("button", id="filter-reset"))
        assert reset["type"] == "button"
        assert _text(reset) == texts["reset"]

        count = _tag(soup.find(id="filter-count-text"))
        assert count["role"] == "status"
        assert count["aria-live"] == "polite"
        assert count["data-template"] == texts["count_template"]
        assert _text(count) == texts["count"]

        empty = _tag(soup.find(id="filter-empty"))
        assert empty.has_attr("hidden")
        assert _text(empty) == texts["empty"]


@pytest.mark.asyncio
async def test_html_report_filters_are_client_side_and_print_shows_all_results() -> None:
    report = _synthetic_report(await _report())
    html = get_generator("html").render(report, verbose=True)
    soup = BeautifulSoup(html, "html.parser")

    # Every card stays in the DOM and visible without JavaScript.
    wrapper = _tag(soup.find("div", id="rule-results"))
    cards = wrapper.find_all("article", class_="rule-card", recursive=False)
    assert len(cards) == len(report.results)
    for card in cards:
        assert card.has_attr("data-status")
        assert card.has_attr("data-category")
        assert "is-filtered-out" not in card["class"]
        assert not card.has_attr("hidden")
        assert card.find("span", class_="rule-message") is not None

    # Filtering combines status, category and case-insensitive search; it never
    # touches scores or recalculates them.
    for selector in ("data-status", "data-category", ".rule-id", ".rule-title", ".rule-message"):
        assert selector in _SCRIPT
    assert "matchesStatus && matchesCategory && matchesSearch" in _SCRIPT
    assert "toLowerCase()" in _SCRIPT
    assert "score" not in _SCRIPT.lower()
    assert "filter-reset" in _SCRIPT
    assert "filter-empty" in _SCRIPT
    assert "filter-count-text" in _SCRIPT

    # Printing hides controls and deliberately reveals filtered-out cards.
    assert ".report-controls, .filter-count, .filter-empty { display: none !important; }" in html
    assert ".rule-card.is-filtered-out { display: block !important; }" in html
    assert html.count("<script") == 1


def test_html_report_script_is_trusted_static_vanilla_js() -> None:
    # Single inline, static, dependency-free and DOM-safe script.
    assert _SCRIPT.strip().startswith("(function () {")
    assert _SCRIPT.strip().endswith("})();")
    for forbidden in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
        "fetch(",
        "XMLHttpRequest",
        "WebSocket",
        "import(",
        "localStorage",
        "sessionStorage",
        "http://",
        "https://",
        "javascript:",
    ):
        assert forbidden not in _SCRIPT, forbidden


@pytest.mark.asyncio
async def test_html_report_untrusted_data_never_enters_the_script() -> None:
    report = _synthetic_report(await _report())
    malicious = '</script><img src="x" onerror="alert(1)">'
    report = report.model_copy(
        update={
            "results": tuple(
                result.model_copy(
                    update={
                        "message": Message.of(f"{result.rule_id}.m", malicious),
                        "evidence": (malicious,),
                    }
                )
                for result in report.results
            )
        }
    )
    html = get_generator("html").render(report, verbose=True)
    soup = BeautifulSoup(html, "html.parser")
    scripts = soup.find_all("script")
    assert len(scripts) == 1
    assert scripts[0].string == _SCRIPT
    assert malicious not in _SCRIPT
    assert html.count("<script") == 1
    assert "&lt;/script&gt;" in html


def test_html_report_format_registered() -> None:
    generator = get_generator("html")
    assert generator.name == "html"
    assert generator.file_extension == "html"


@pytest.mark.asyncio
async def test_html_report_embeds_developer_dark_css() -> None:
    report = await _report()
    html = get_generator("html").render(report)
    assert "<style>" in html
    assert "</style>" in html
    # Developer UI palette and dark surfaces.
    for color in (
        "#0c0c0e",
        "#141416",
        "#29292e",
        "#4ade80",
        "#eab308",
        "#f87171",
        "#e879f9",
        "#a1a1aa",
        "#a3e635",
        "#fb923c",
    ):
        assert color in html
    assert "max-width: 1200px" in html
    assert "monospace" in html
    assert "overflow-wrap: anywhere" in html
    assert "@media print" in html
    assert "background: #ffffff" in html
    # No external assets; the only script is the bundled static enhancement.
    assert html.count("<script") == 1
    assert _SCRIPT in html
    assert "<link" not in html
    assert "@import" not in html
    assert "url(" not in html


@pytest.mark.asyncio
async def test_html_report_localizes_page_units_and_fix_in_ru() -> None:
    report = _synthetic_report(await _report())
    ru = get_generator("html").render(report, locale="ru")
    assert "HTTP-статус" in ru
    assert "Полный ответ" in ru
    assert "байт" in ru
    assert "мс" in ru
    assert "Исправить:" in ru
    assert "HTTP status" not in ru
    assert "Total time" not in ru
    assert " bytes" not in ru
    assert " ms" not in ru
    assert "<strong>Fix" not in ru


@pytest.mark.asyncio
async def test_html_report_score_panel_gauge_bars_summary_and_order() -> None:
    report = await _report()
    html = get_generator("html").render(report)
    soup = BeautifulSoup(html, "html.parser")

    # The score panel comes before detailed page information.
    assert html.index('class="score-panel"') < html.index("<h2>Page information</h2>")
    panel = soup.find("section", class_="score-panel")
    assert panel is not None

    # Circular gauge uses the overall score and grade from the Report.
    assert report.score.overall is not None
    assert report.score.grade is not None
    gauge = panel.find("div", class_="score-gauge")
    assert gauge is not None
    assert _text(gauge.find("span", class_="score-gauge-value")) == (f"{report.score.overall:.1f}")
    assert _text(gauge.find("span", class_="score-gauge-grade")) == report.score.grade
    arc = gauge.find("circle", class_="gauge-value")
    assert arc is not None
    assert arc["stroke-dasharray"] == (
        f"{report.score.overall:.1f} {100.0 - report.score.overall:.1f}"
    )

    # Horizontal category bars mirror the Report categories and scores.
    bars = panel.find_all("div", class_="category-bar-row")
    assert len(bars) == len(report.score.categories)
    for bar, category_score in zip(bars, report.score.categories, strict=True):
        assert category_score.score is not None
        assert category_score.grade is not None
        assert _text(bar.find("span", class_="category-bar-score")) == (
            f"{category_score.score:.1f} ({category_score.grade})"
        )
        fill = bar.find("span", class_="category-bar-fill")
        assert fill is not None
        assert fill["style"] == f"width: {category_score.score:.1f}%"
        assert f"grade-{category_score.grade.lower()}" in fill["class"]

    # Compact summary shows every status count from the Report results.
    summary = panel.find("ul", class_="status-summary")
    assert summary is not None
    items = summary.find_all("li")
    assert [_text(item.find("span", class_="status-label")) for item in items] == [
        status.value
        for status in (Status.PASS, Status.WARN, Status.FAIL, Status.SKIP, Status.ERROR)
    ]
    for status, item in zip(
        (Status.PASS, Status.WARN, Status.FAIL, Status.SKIP, Status.ERROR), items, strict=True
    ):
        expected = sum(1 for result in report.results if result.status is status)
        assert _text(item.find("span", class_="status-count")) == str(expected)

    # Existing category table is preserved.
    assert "<h2>Category scores</h2>" in html
    assert "<td>Performance</td>" in html


@pytest.mark.asyncio
async def test_html_report_score_panel_missing_scores_and_selected_categories() -> None:
    report = await _report()
    counts_seo = {
        Status.PASS: 1,
        Status.WARN: 0,
        Status.FAIL: 0,
        Status.SKIP: 0,
        Status.ERROR: 0,
    }
    counts_perf = {
        Status.PASS: 0,
        Status.WARN: 0,
        Status.FAIL: 1,
        Status.SKIP: 0,
        Status.ERROR: 0,
    }
    score = ScoreCard(
        overall=None,
        grade=None,
        categories=(
            CategoryScore(category=Category.SEO, score=80.0, grade="B", counts=counts_seo),
            CategoryScore(
                category=Category.PERFORMANCE, score=None, grade=None, counts=counts_perf
            ),
        ),
    )
    report = report.model_copy(update={"score": score})
    html = get_generator("html").render(report)
    soup = BeautifulSoup(html, "html.parser")

    gauge = soup.find("div", class_="score-gauge")
    assert gauge is not None
    assert "is-missing" in gauge["class"]
    assert _text(gauge.find("span", class_="score-gauge-value")) == "n/a"
    assert gauge.find("span", class_="score-gauge-grade") is None
    assert gauge.find("circle", class_="gauge-value") is None

    bars = soup.find_all("div", class_="category-bar-row")
    assert len(bars) == 2  # Only the selected categories present in the Report.
    assert [_text(bar.find("span", class_="category-bar-name")) for bar in bars] == [
        "SEO",
        "Performance",
    ]
    seo_fill = bars[0].find("span", class_="category-bar-fill")
    assert seo_fill is not None
    assert seo_fill["style"] == "width: 80.0%"
    perf_bar = bars[1]
    assert "is-missing" in perf_bar["class"]
    assert _text(perf_bar.find("span", class_="category-bar-score")) == "n/a"
    perf_fill = perf_bar.find("span", class_="category-bar-fill")
    assert perf_fill is not None
    assert perf_fill["style"] == "width: 0"

    # Missing score label is localized in RU.
    ru = get_generator("html").render(report, locale="ru")
    assert "н/д" in ru


@pytest.mark.asyncio
async def test_html_report_zero_counters_are_muted() -> None:
    report = _synthetic_report(await _report())
    only_fail = tuple(result for result in report.results if result.status is Status.FAIL)[:1]
    score = ScoreCard(
        overall=0.0,
        grade="F",
        categories=(
            CategoryScore(
                category=Category.SEO,
                score=0.0,
                grade="F",
                counts={
                    Status.PASS: 0,
                    Status.WARN: 0,
                    Status.FAIL: 1,
                    Status.SKIP: 0,
                    Status.ERROR: 0,
                },
            ),
        ),
    )
    report = report.model_copy(update={"results": only_fail, "score": score})
    soup = BeautifulSoup(get_generator("html").render(report), "html.parser")

    summary = soup.find("ul", class_="status-summary")
    assert summary is not None
    items = {
        _text(item.find("span", class_="status-label")): item for item in summary.find_all("li")
    }
    assert "is-zero" not in items["FAIL"]["class"]
    assert _text(items["FAIL"].find("span", class_="status-count")) == "1"
    for status in (Status.PASS, Status.WARN, Status.SKIP, Status.ERROR):
        assert "is-zero" in items[status.value]["class"]
        assert _text(items[status.value].find("span", class_="status-count")) == "0"

    table = _tag(_tag(soup.find("h2", string="Category scores")).find_next("table"))
    zero_cells = table.find_all("td", class_="is-zero")
    assert len(zero_cells) == 4


@pytest.mark.asyncio
async def test_html_report_score_panel_narrow_and_print_css() -> None:
    html = get_generator("html").render(await _report())
    assert "@media (max-width: 720px)" in html
    assert ".score-overview { grid-template-columns: 1fr; gap: 16px; }" in html
    assert "@media print" in html
    assert "tr, h2, h3, .score-overview { break-inside: avoid; }" in html
    assert html.count("<script") == 1
    assert _SCRIPT in html
    assert "url(" not in html


@pytest.mark.asyncio
async def test_html_report_rule_cards_have_status_category_and_sorting() -> None:
    report = await _report()
    generator = get_generator("html")
    expected = sorted(
        report.results,
        key=lambda result: (
            (
                Status.ERROR,
                Status.FAIL,
                Status.WARN,
                Status.SKIP,
                Status.PASS,
            ).index(result.status),
            result.rule_id,
        ),
    )
    for locale, category_label in (("en", "Best Practices"), ("ru", "Лучшие практики")):
        soup = BeautifulSoup(generator.render(report, locale=locale), "html.parser")
        cards = soup.find_all("article", class_="rule-card")
        assert len(cards) == len(expected)
        assert [_text(card.find("span", class_="rule-id")) for card in cards] == [
            result.rule_id for result in expected
        ]
        for card, result in zip(cards, expected, strict=True):
            assert card["data-status"] == result.status.value
            assert card["data-category"] == result.category.value
            badge = _tag(card.find("span", class_="status-badge"))
            assert f"status-{result.status.value.lower()}" in badge["class"]
            assert _text(badge) == result.status.value
            assert _text(card.find("span", class_="rule-category")) != ""
            title = _tag(card.find("h3", class_="rule-title"))
            assert title.find_parent("header", class_="rule-card-header") is not None
            assert title.find_parent("div", class_="rule-result") is None
        best_practices = [
            card for card in cards if card["data-category"] == Category.BEST_PRACTICES.value
        ]
        assert best_practices
        assert all(
            _text(card.find("span", class_="rule-category")) == category_label
            for card in best_practices
        )


@pytest.mark.asyncio
async def test_html_report_rule_card_recommendation_and_verbose_details() -> None:
    report = _synthetic_report(await _report())
    generator = get_generator("html")
    brief = generator.render(report)
    full = generator.render(report, verbose=True)
    ru_full = generator.render(report, verbose=True, locale="ru")

    assert "<details" not in brief
    assert "<summary" not in brief
    assert "length = 1 chars" not in brief
    assert "é.png" not in brief

    soup = BeautifulSoup(full, "html.parser")
    cards = {
        _text(card.find("span", class_="rule-id")): card
        for card in soup.find_all("article", class_="rule-card")
    }
    fail_card = cards["seo.b"]
    fix = _tag(fail_card.find("p", class_="rule-fix"))
    assert _text(fix) == "Fix: fix b"
    assert fix.find("strong") is None
    # Status and message remain visually separate from the title header.
    result_body = _tag(fail_card.find("div", class_="rule-result"))
    assert "Message:" in _text(result_body)
    assert "T" not in _text(result_body)

    details = fail_card.find_all("details", class_="rule-details")
    assert [_text(item.find("summary")) for item in details] == ["Metrics", "Evidence"]
    assert "length = 1 chars" in _text(details[0])
    assert "é.png" in _text(details[1])

    ru_cards = BeautifulSoup(ru_full, "html.parser").find_all("article", class_="rule-card")
    ru_fail = next(
        card for card in ru_cards if _text(card.find("span", class_="rule-id")) == "seo.b"
    )
    assert [_text(item.find("summary")) for item in ru_fail.find_all("details")] == [
        "Метрики",
        "Доказательства",
    ]
    assert "Исправить: fix b" in _text(_tag(ru_fail.find("p", class_="rule-fix")))


@pytest.mark.asyncio
async def test_html_report_overall_score_not_visually_duplicated() -> None:
    report = await _report()
    html = get_generator("html").render(report)
    soup = BeautifulSoup(html, "html.parser")
    overall_line = soup.find("p", class_="overall-line")
    assert overall_line is not None
    assert "sr-only" in overall_line["class"]
    assert "sr-only" in html
    expected = f"Overall: {report.score.overall:.1f} ({report.score.grade})"
    assert _text(overall_line) == expected
    # The gauge remains the single visible representation of the overall score.
    assert _text(soup.find("span", class_="score-gauge-value")) == f"{report.score.overall:.1f}"


@pytest.mark.asyncio
async def test_html_report_rule_cards_do_not_duplicate_status() -> None:
    report = _synthetic_report(await _report())
    for locale in ("en", "ru"):
        soup = BeautifulSoup(
            get_generator("html").render(report, verbose=True, locale=locale), "html.parser"
        )
        cards = soup.find_all("article", class_="rule-card")
        assert cards
        for card in cards:
            badges = card.select(".rule-card-header .status-badge.status")
            assert len(badges) == 1
            result_body = _tag(card.find("div", class_="rule-result"))
            assert result_body.select(".status") == []
            assert "Status:" not in _text(result_body)
            assert "Статус:" not in _text(result_body)


@pytest.mark.asyncio
async def test_html_report_rule_titles_are_neutral_check_names() -> None:
    report = _synthetic_report(await _report())
    html_en = get_generator("html").render(report, locale="en")
    html_ru = get_generator("html").render(report, locale="ru")
    soup_en = BeautifulSoup(html_en, "html.parser")
    soup_ru = BeautifulSoup(html_ru, "html.parser")
    en_titles = [title.get_text() for title in soup_en.select("h3.rule-title")]
    ru_titles = [title.get_text() for title in soup_ru.select("h3.rule-title")]
    assert en_titles
    assert ru_titles
    for title in en_titles:
        assert not title.startswith(("Page has", "Page is", "Site has", "No ", "All "))
    for title in ru_titles:
        lowered = title.lower()
        assert "имеет" not in lowered
        assert "не использует" not in lowered
        assert "содержит" not in lowered
    # Rule ids and machine data stay intact.
    assert '<span class="rule-id">seo.b</span>' in html_en
    assert '<span class="rule-id">seo.b</span>' in html_ru
    assert 'data-status="FAIL"' in html_en


@pytest.mark.asyncio
async def test_html_report_generated_at_is_readable_utc() -> None:
    from datetime import datetime, timedelta, timezone

    report = await _report()
    report = report.model_copy(
        update={
            "generated_at": datetime(2026, 12, 21, 15, 4, 5, tzinfo=timezone(timedelta(hours=3)))
        }
    )
    html_en = get_generator("html").render(report, locale="en")
    html_ru = get_generator("html").render(report, locale="ru")
    assert "Generated: 2026-12-21 12:04:05 UTC" in html_en
    assert "Сформировано: 2026-12-21 12:04:05 UTC" in html_ru
    assert "2026-12-21T12:04:05" not in html_en
    assert "+03:00" not in html_en


@pytest.mark.asyncio
async def test_html_report_contrast_focus_responsive_and_light_print_css() -> None:
    html = get_generator("html").render(await _report())
    # Stronger secondary/recommendation contrast.
    assert "--muted: #c4c4cc;" in html
    assert (
        ".rule-fix {\n"
        "  margin: 10px 0 0;\n"
        "  padding: 8px 10px;\n"
        "  border-left: 2px solid var(--focus);\n"
        "  border-radius: 4px;\n"
        "  background: var(--bg);\n"
        "  color: var(--text);"
    ) in html
    assert ".is-zero { color: var(--muted); opacity: 0.7; }" in html
    # Visible keyboard focus for all interactive elements, including details summaries.
    assert ".rule-details summary:focus-visible" in html
    assert "outline: 2px solid var(--focus);" in html
    # Responsive breakpoints cover 320/375 (<=480), 768 (<=720 rules wrap), and 1200 max width.
    assert "max-width: 1200px" in html
    assert "@media (max-width: 720px)" in html
    assert "@media (max-width: 480px)" in html
    assert "overflow-x: auto;" in html
    assert "overflow-wrap: anywhere;" in html
    # Light print theme with readable variables, chart/card colors and all cards visible.
    print_css = html[html.index("@media print") :]
    for token in (
        "--bg: #ffffff;",
        "--text: #111111;",
        "--muted: #333333;",
        "--strong: #000000;",
        "--status-pass: #15803d;",
        "--status-fail: #b91c1c;",
        "--grade-c: #a16207;",
        ".score-gauge-value { color: #000000; }",
        ".gauge-track { stroke: #cccccc; }",
        ".category-bar-track { background: #e5e5e5; }",
        ".rule-card, .rule-fix, .rule-details {",
        ".rule-card.is-filtered-out { display: block !important; }",
        "table { min-width: 0; }",
    ):
        assert token in print_css, token
    assert "#a1a1aa" not in print_css
