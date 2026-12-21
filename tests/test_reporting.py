import json
import re

import pytest

from helpers import FakeFetcher, make_page
from webgrade.engine import AnalysisEngine
from webgrade.errors import ReportError
from webgrade.models import Category, Message, Metric, Report, RuleResult, ScoreCard, Status
from webgrade.reporting import (
    available_formats,
    generator_for_extension,
    get_generator,
    write_report,
)
from webgrade.rules.builtin import build_default_registry

URL = "http://example.com/"


async def _report() -> Report:
    page = make_page(
        url=URL, html="<html><head><title>x</title></head><body><img src='é.png'></body></html>"
    )
    return await AnalysisEngine(build_default_registry(), FakeFetcher({URL: page})).analyze(URL)


async def test_json_report_round_trips_through_the_schema() -> None:
    report = await _report()
    text = get_generator("json").render(report)
    # JSON report now uses ensure_ascii=False to preserve Unicode
    data = json.loads(text)
    assert data["schema_version"] == 2
    assert data["tool"] == "webgrade"
    assert Report.model_validate_json(text) == report
    assert {r["status"] for r in data["results"]} <= {s.value for s in Status}


async def test_text_report_modes() -> None:
    report = await _report()
    generator = get_generator("text")
    brief = generator.render(report)
    full = generator.render(report, verbose=True)
    assert "Overall:" in brief
    assert "best-practices.https" in brief  # FAIL is shown
    assert "performance.compression" not in brief  # SKIP is hidden unless verbose
    assert "performance.compression" in full
    assert "title_length = 1 chars" in full
    # Text report preserves printable Unicode (including Cyrillic), but sanitizes
    # control characters, ANSI escape sequences, and Rich markup.
    assert "é.png" in full  # non-ASCII evidence is preserved, not escaped
    # Verify sanitization still works
    assert "\x00" not in full  # control chars replaced
    assert "\x1b[31m" not in full  # ANSI stripped
    assert "[bold]" not in full  # Rich markup stripped


async def test_text_report_header_contains_technical_summary() -> None:
    report = await _report()
    lines = get_generator("text").render(report).splitlines()
    assert lines[:6] == [
        f"WebGrade {report.tool_version}",
        f"URL: {URL}",
        f"HTTP status: {report.page.status_code}",
        f"Total response: {report.page.total_ms:.1f} ms",
        f"Checks: {len(report.results)}",
        "-" * 48,
    ]
    assert lines[6] == ""


async def test_text_report_header_localized_ru_and_sanitized() -> None:
    report = await _report()
    page = report.page.model_copy(
        update={
            "requested_url": "https://example.com/\x1b[31m[bold]page\x00",
            "final_url": "https://example.com/\x1b[31m[bold]page\x00",
            "total_ms": 123.46,
        }
    )
    report = report.model_copy(update={"page": page})
    text = get_generator("text").render(report, locale="ru")
    lines = text.splitlines()
    assert lines[0] == f"WebGrade {report.tool_version}"
    assert lines[1] == "URL: https://example.com/page\ufffd"
    assert lines[2] == "HTTP-статус: 200"
    assert lines[3] == "Полный ответ: 123.5 мс"
    assert lines[4] == f"Проверок: {len(report.results)}"
    assert "Предупреждение" not in lines[1]
    assert "\x1b" not in text
    assert "[bold]" not in text


def _is_separator(line: str) -> bool:
    return bool(line.strip()) and set(line) <= {"-", " "}


def _table_section(text: str, header_label: str) -> tuple[str, str, list[str]]:
    lines = text.splitlines()
    for index, line in enumerate(lines[:-1]):
        if line.startswith(header_label) and _is_separator(lines[index + 1]):
            rows: list[str] = []
            for row in lines[index + 2 :]:
                if _is_separator(row):
                    break
                if row.strip():
                    rows.append(row)
            return line, lines[index + 1], rows
    raise AssertionError(f"table header {header_label!r} not found")


def _column_spans(separator: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in re.finditer(r"-+", separator)]


@pytest.mark.parametrize(
    ("locale", "header_label"),
    [("en", "Category"), ("ru", "Категория")],
)
async def test_text_report_table_alignment(locale: str, header_label: str) -> None:
    report = await _report()
    header, separator, rows = _table_section(
        get_generator("text").render(report, locale=locale), header_label
    )
    spans = _column_spans(separator)
    assert len(spans) == 7
    assert separator == "  ".join("-" * (end - start) for start, end in spans)

    header_cells = [header[start:end] for start, end in spans]
    assert [cell.strip() for cell in header_cells[2:]] == [status.value for status in Status]
    # Numeric headers are right-aligned.
    assert header_cells[1].endswith(header_cells[1].strip())
    assert all(cell.endswith(cell.strip()) for cell in header_cells[2:])

    row_cells = [[row[start:end] for start, end in spans] for row in rows]
    assert len(row_cells) == len(report.score.categories)
    for cells in row_cells:
        # Categories are left-aligned, numeric values right-aligned.
        assert cells[0].strip()
        assert not cells[0].startswith(" ")
        assert all(cell.strip() for cell in cells[1:])
        assert all(cell == cell.rstrip() for cell in cells[1:])

    # Widths cover the localized header labels and all cell values.
    for index, (start, end) in enumerate(spans):
        values = [header_cells[index].strip(), *(cells[index].strip() for cells in row_cells)]
        assert end - start == max(len(value) for value in values)


def test_format_registry() -> None:
    assert available_formats() == ("html", "json", "text")
    assert generator_for_extension(".JSON") is get_generator("json")
    assert generator_for_extension("txt") is get_generator("text")
    assert generator_for_extension("HTML") is get_generator("html")
    assert generator_for_extension("html") is get_generator("html")


def test_write_report(tmp_path) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "nested" / "r.json"
    write_report(target, "{}")
    assert target.read_text(encoding="utf-8") == "{}\n"
    with pytest.raises(ReportError):
        write_report(tmp_path, "{}")  # a directory


_INCOMPLETE_WARNING = Message.of(
    "engine.incomplete-analysis",
    "Analysis is incomplete: {errors} check(s) ended with an internal error.",
    errors=1,
)


@pytest.mark.parametrize(
    ("locale", "warning_text", "not_available"),
    [
        (
            "en",
            "Analysis is incomplete: 1 check(s) ended with an internal error.",
            "n/a",
        ),
        (
            "ru",
            "Анализ неполный: проверок, завершившихся внутренней ошибкой: 1.",
            "н/д",
        ),
    ],
)
async def test_incomplete_analysis_warning_and_missing_score_in_all_formats(
    locale: str, warning_text: str, not_available: str
) -> None:
    base = await _report()
    report = base.model_copy(
        update={
            "warnings": (_INCOMPLETE_WARNING,),
            "score": ScoreCard(overall=None, grade=None, categories=base.score.categories),
        }
    )

    text = get_generator("text").render(report, locale=locale)
    assert warning_text in text
    assert not_available in text

    html = get_generator("html").render(report, locale=locale)
    assert warning_text in html
    assert not_available in html

    data = json.loads(get_generator("json").render(report, locale=locale))
    assert data["score"]["overall"] is None
    assert data["warnings"] == [
        {
            "code": "engine.incomplete-analysis",
            "text": warning_text,
            "params": {"errors": 1},
        }
    ]


async def test_text_report_localized_headings_labels_and_categories() -> None:
    report = await _report()
    text = get_generator("text").render(report, verbose=True, locale="ru")
    assert "Итог:" in text
    assert "Категория" in text
    assert "Оценка" in text
    assert "Все проверки:" in text  # noqa: RUF001
    assert "Исправить:" in text
    assert "Доступность" in text
    assert "Лучшие практики" in text
    assert "Категория" in text
    # Rule id and status codes stay machine-readable.
    assert "best-practices.https" in text
    assert "[FAIL]" in text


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
        make("seo.b", Status.FAIL, "bad b", recommendation="fix b"),
        make(
            "seo.a",
            Status.FAIL,
            "bad \x1b[31m[bold]a\x00",
            recommendation="fix a",
            metrics=(Metric(name="length", value=2, unit="chars"),),
            evidence=("é.png\x1b[31m[bold]\x00",),
        ),
        make("seo.c", Status.WARN, "warn c"),
        make("seo.d", Status.SKIP, "skip d"),
        make("seo.e", Status.ERROR, "error e"),
    )
    return report.model_copy(update={"results": results})


@pytest.mark.parametrize(
    ("locale", "findings", "checks", "fix", "summary"),
    [
        ("en", "Findings: 4", "All checks: 6", "Fix:", "Summary:"),
        ("ru", "Замечания: 4", "Все проверки: 6", "Исправить:", "Сводка:"),  # noqa: RUF001
    ],
)
async def test_text_report_findings_layout_sorting_and_summary(
    locale: str, findings: str, checks: str, fix: str, summary: str
) -> None:
    report = _synthetic_report(await _report())
    generator = get_generator("text")
    brief = generator.render(report, locale=locale)
    full = generator.render(report, verbose=True, locale=locale)

    assert findings in brief
    assert checks in full
    assert summary in brief
    # Priority order ERROR -> FAIL -> WARN -> SKIP -> PASS, then rule id.
    positions = [
        brief.index("seo.e"),
        brief.index("seo.a"),
        brief.index("seo.b"),
        brief.index("seo.c"),
    ]
    assert positions == sorted(positions)
    # Status/id on its own line; message and recommendation indented below.
    lines = brief.splitlines()
    index = lines.index("[ERROR] seo.e")
    assert lines[index + 1] == "    error e"
    index = lines.index("[FAIL] seo.a")
    assert lines[index + 1] == "    bad a\ufffd"
    assert lines[index + 2].startswith(f"    {fix} ")
    assert "seo.a - " not in brief
    # Results separated by a blank line.
    assert "\n\n[FAIL] seo.a\n" in brief
    assert "\n\n[FAIL] seo.b\n" in brief
    # Compact summary of all statuses.
    assert f"{summary} PASS 1 · WARN 1 · FAIL 2 · SKIP 1 · ERROR 1" in brief
    # Verbose keeps all results, metrics, and sanitized evidence.
    assert "seo.z" in full
    assert "seo.d" in full
    assert "    length = 2 chars" in full
    assert "    - é.png\ufffd" in full
    assert "\x1b" not in brief
    assert "\x1b" not in full
    assert "[bold]" not in brief
    assert "[bold]" not in full


async def test_json_report_localizes_rule_titles_but_keeps_schema_and_ids() -> None:
    report = await _report()
    text = get_generator("json").render(report, locale="ru")
    data = json.loads(text)
    assert data["schema_version"] == 2
    by_id = {r["rule_id"]: r for r in data["results"]}
    assert by_id["seo.title"]["title"] == "Заголовок <title>"
    assert by_id["seo.title"]["message"]["code"] == "seo.title.length-out-of-range"
    assert set(by_id["seo.title"]["message"]["params"]) == {"length", "min", "max"}
    # Raw Report model remains English.
    assert next(r for r in report.results if r.rule_id == "seo.title").title == ("Document <title>")


async def test_json_report_machine_fields_identical_between_locales() -> None:
    report = await _report()
    generator = get_generator("json")
    en = json.loads(generator.render(report, locale="en"))
    ru = json.loads(generator.render(report, locale="ru"))

    def machine_view(value: object) -> object:
        if isinstance(value, dict):
            return {
                key: "<localized>" if key in ("title", "text") else machine_view(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [machine_view(item) for item in value]
        return value

    assert machine_view(en) == machine_view(ru)
    assert en != ru
    assert en["score"] == ru["score"]
    assert [r["rule_id"] for r in en["results"]] == [r["rule_id"] for r in ru["results"]]
    assert any(
        left["message"]["text"] != right["message"]["text"]
        for left, right in zip(en["results"], ru["results"], strict=True)
    )


async def test_json_report_unicode_text_is_not_ascii_escaped() -> None:
    report = await _report()
    en_text = get_generator("json").render(report, locale="en")
    ru_text = get_generator("json").render(report, locale="ru")
    assert "é.png" in en_text
    assert "\\u" not in en_text
    assert "Страница" in ru_text
    assert "\\u" not in ru_text


def _wrapping_report(report: Report) -> Report:
    long_token = "https://example.com/" + "Z" * 60
    wide = "漢字" * 20
    message = Message.of(
        "seo.wrap.message",
        "Alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi "
        "omicron pi rho sigma tau upsilon phi chi psi omega {wide}",
        wide=wide,
    )
    recommendation = Message.of(
        "seo.wrap.recommendation",
        "Fix the first thing, then the second thing, then the third thing and verify it.",
    )
    result = RuleResult(
        rule_id="seo.wrap",
        title="Wrap",
        category=Category.SEO,
        weight=1.0,
        status=Status.WARN,
        message=message,
        recommendation=recommendation,
        metrics=(Metric(name="long-metric", value=long_token),),
        evidence=(long_token, "Кириллица " * 12),
        duration_ms=0.1,
    )
    return report.model_copy(update={"results": (result,)})


def test_display_width_unicode_and_ansi() -> None:
    from webgrade.reporting.text_report import _display_width

    assert _display_width("abc") == 3
    assert _display_width("漢") == 2
    assert _display_width("e\u0301") == 1
    assert _display_width("\x1b[31mabc\x1b[0m") == 3


@pytest.mark.parametrize("width", [40, 60, 80, 120])
@pytest.mark.parametrize("locale", ["en", "ru"])
async def test_text_report_wraps_to_terminal_width(width: int, locale: str) -> None:
    from webgrade.reporting.text_report import _display_width

    report = _wrapping_report(await _report())
    text = get_generator("text").render(report, verbose=True, locale=locale, width=width)
    lines = text.splitlines()
    assert all(_display_width(line) <= width for line in lines)
    assert text.count("Z") == 120  # long evidence/metric tokens wrapped, not truncated
    assert text.count("漢") == 20
    assert "Кириллица" in text
    # Wrapped message/recommendation/metric/evidence continuations stay indented.
    status_index = lines.index("[WARN] seo.wrap")
    block = lines[status_index + 1 :]
    indented = []
    for line in block:
        if not line:
            break
        indented.append(line)
    assert len(indented) >= 5
    assert all(line.startswith("    ") for line in indented)


@pytest.mark.parametrize("locale", ["en", "ru"])
@pytest.mark.parametrize("width", [40, 60, 80, 120])
async def test_text_report_table_adapts_without_data_loss(width: int, locale: str) -> None:
    from webgrade.locales import render_text
    from webgrade.reporting.text_report import _display_width

    report = await _report()
    text = get_generator("text").render(report, locale=locale, width=width)
    lines = text.splitlines()
    assert all(_display_width(line) <= width for line in lines)
    category_label = "Категория" if locale == "ru" else "Category"
    score_label = "Оценка" if locale == "ru" else "Score"
    expected_rows = []
    for category in report.score.categories:
        localized_name = render_text(
            f"category.{category.category.value}", category.category.display_name, locale=locale
        )
        score_text = "n/a" if category.score is None else f"{category.score:.1f} ({category.grade})"
        counts = [str(category.counts.get(status, 0)) for status in Status]
        expected_rows.append((localized_name, score_text, counts))
    narrow = f"{category_label}: " in text
    if narrow:
        assert f"{score_label}: " in text
        assert not any(len(_column_spans(line)) == 7 for line in lines)
        for localized_name, score_text, counts in expected_rows:
            assert localized_name in text
            assert score_text in text
            for status, count in zip(Status, counts, strict=True):
                assert f"{status.value} {count}" in text
    else:
        _, separator, rows = _table_section(text, category_label)
        spans = _column_spans(separator)
        assert len(spans) == 7
        assert len(rows) == len(expected_rows)
        for row, (localized_name, score_text, counts) in zip(rows, expected_rows, strict=True):
            cells = [row[start:end].strip() for start, end in spans]
            assert cells == [localized_name, score_text, *counts]
