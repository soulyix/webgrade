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
    assert text.isascii()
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
    assert full.isascii()
    assert "\\xe9" in full  # non-ASCII evidence is escaped, not dropped or crashing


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
