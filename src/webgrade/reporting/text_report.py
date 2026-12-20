import re
from typing import Any, ClassVar, Final

from webgrade.locales import Catalog, load_catalog, render_message, render_text
from webgrade.models import Report, Status

_ATTENTION: Final = frozenset({Status.WARN, Status.FAIL, Status.ERROR})
_COLUMNS: Final = (Status.PASS, Status.WARN, Status.FAIL, Status.SKIP, Status.ERROR)

# ANSI escape sequence pattern (CSI, OSC, etc.)
_ANSI_PATTERN = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]|\x1b\][^\x07]*\x07|\x1b[PX^_][^\x1b]*\x1b\\")
# Rich markup pattern (e.g., [bold], [/red], [link=...])
_RICH_MARKUP_PATTERN = re.compile(r"\[/?[a-zA-Z][a-zA-Z0-9 _=#-]*\]")
# Control characters (except newline, tab, carriage return)
_CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _sanitize(text: str) -> str:
    """Sanitize text for safe terminal output.

    Preserves printable Unicode (including Cyrillic), removes control characters,
    ANSI escape sequences, and Rich markup.
    """
    # Remove ANSI escape sequences
    text = _ANSI_PATTERN.sub("", text)
    # Remove Rich markup
    text = _RICH_MARKUP_PATTERN.sub("", text)
    # Replace control characters with replacement character
    text = _CONTROL_CHARS_PATTERN.sub("\ufffd", text)
    return text


class TextReportGenerator:
    """Plain text summary. Terminal styling belongs to the CLI layer."""

    name: ClassVar[str] = "text"
    file_extension: ClassVar[str] = "txt"

    def render(self, report: Report, *, verbose: bool = False, locale: str = "en") -> str:
        catalog = load_catalog(locale)

        def text(code: str, default: str, **params: Any) -> str:
            return render_text(code, default, catalog=catalog, **params)

        page = report.page
        header_line = (
            f"WebGrade {report.tool_version} - {_sanitize(page.final_url)} "
            f"(HTTP {page.status_code})"
        )
        lines = [header_line]
        if page.requested_url != page.final_url:
            lines.append(
                text("report.requested", "Requested: {url}", url=_sanitize(page.requested_url))
            )
        lines.append(
            text(
                "report.overall",
                "Overall: {score}",
                score=_score(report.score.overall, report.score.grade, catalog),
            )
        )
        lines.append("")
        category_label = text("report.category-column", "Category")
        score_label = text("report.score-column", "Score")
        header = f"{category_label:<18}{score_label:>14}   " + " ".join(
            f"{s.value:>5}" for s in _COLUMNS
        )
        lines.append(header)
        for cat in report.score.categories:
            counts = " ".join(f"{cat.counts.get(s, 0):>5}" for s in _COLUMNS)
            category_name = text(f"category.{cat.category.value}", cat.category.display_name)
            lines.append(
                f"{category_name:<18}{_score(cat.score, cat.grade, catalog):>14}   {counts}"
            )

        shown = [r for r in report.results if verbose or r.status in _ATTENTION]
        if shown:
            label = (
                text("report.all-checks", "All checks:")
                if verbose
                else text("report.findings", "Findings:")
            )
            lines += ["", label]
        for result in shown:
            msg_text = _sanitize(render_message(result.message, locale, catalog=catalog))
            lines.append(f"[{result.status.value}] {result.rule_id} - {msg_text}")
            if result.recommendation and result.status in _ATTENTION:
                rec_text = _sanitize(render_message(result.recommendation, locale, catalog=catalog))
                lines.append("      " + text("report.fix", "Fix: {text}", text=rec_text))
            if verbose:
                lines.extend(
                    f"      {m.name} = {m.value}{' ' + m.unit if m.unit else ''}"
                    for m in result.metrics
                )
                lines.extend(f"      - {_sanitize(e)}" for e in result.evidence)
        if report.warnings:
            lines.append("")
            for w in report.warnings:
                warning_text = _sanitize(render_message(w, locale, catalog=catalog))
                lines.append(text("report.warning", "Warning: {text}", text=warning_text))
        return "\n".join(lines)


def _score(score: float | None, grade: str | None, catalog: Catalog | None = None) -> str:
    if score is None:
        if catalog is None:
            return "n/a"
        return render_text("report.not-available", "n/a", catalog=catalog)
    return f"{score:.1f} ({grade})"
