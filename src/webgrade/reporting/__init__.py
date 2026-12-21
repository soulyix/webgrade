"""Report generators and the (immutable) format table."""

from pathlib import Path
from types import MappingProxyType
from typing import Final

from webgrade.errors import ReportError
from webgrade.reporting.base import ReportGenerator
from webgrade.reporting.html_report import HtmlReportGenerator
from webgrade.reporting.json_report import JsonReportGenerator
from webgrade.reporting.text_report import TextReportGenerator

_GENERATORS: Final[MappingProxyType[str, ReportGenerator]] = MappingProxyType(
    {g.name: g for g in (TextReportGenerator(), JsonReportGenerator(), HtmlReportGenerator())}
)


def available_formats() -> tuple[str, ...]:
    return tuple(sorted(_GENERATORS))


def get_generator(name: str) -> ReportGenerator:
    try:
        return _GENERATORS[name]
    except KeyError:
        raise ReportError(
            f"Unknown report format '{name}'. Available: {', '.join(available_formats())}"
        ) from None


def generator_for_extension(extension: str) -> ReportGenerator | None:
    wanted = extension.lstrip(".").lower()
    return next((g for g in _GENERATORS.values() if g.file_extension == wanted), None)


def write_report(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content + "\n", encoding="utf-8")
    except OSError as exc:
        raise ReportError(f"Cannot write report to '{path}': {exc}") from exc


__all__ = [
    "ReportGenerator",
    "available_formats",
    "generator_for_extension",
    "get_generator",
    "write_report",
]
