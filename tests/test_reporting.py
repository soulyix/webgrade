import json

import pytest

from helpers import FakeFetcher, make_page
from webgrade.engine import AnalysisEngine
from webgrade.errors import ReportError
from webgrade.models import Report, Status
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


def test_format_registry() -> None:
    assert available_formats() == ("json", "text")
    assert generator_for_extension(".JSON") is get_generator("json")
    assert generator_for_extension("txt") is get_generator("text")
    assert generator_for_extension("html") is None
    with pytest.raises(ReportError):
        get_generator("html")


def test_write_report(tmp_path) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "nested" / "r.json"
    write_report(target, "{}")
    assert target.read_text(encoding="utf-8") == "{}\n"
    with pytest.raises(ReportError):
        write_report(tmp_path, "{}")  # a directory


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


async def test_json_report_localizes_rule_titles_but_keeps_schema_and_ids() -> None:
    report = await _report()
    text = get_generator("json").render(report, locale="ru")
    data = json.loads(text)
    assert data["schema_version"] == 2
    by_id = {r["rule_id"]: r for r in data["results"]}
    assert by_id["seo.title"]["title"] == "Страница имеет описательный <title>"
    assert by_id["seo.title"]["message"]["code"] == "seo.title.length-out-of-range"
    assert set(by_id["seo.title"]["message"]["params"]) == {"length", "min", "max"}
    # Raw Report model remains English.
    assert next(r for r in report.results if r.rule_id == "seo.title").title == (
        "Page has a descriptive <title>"
    )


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
