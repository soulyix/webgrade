import re
import unicodedata
from typing import Any, ClassVar, Final

from webgrade.locales import Catalog, load_catalog, render_message, render_text
from webgrade.models import Report, Status

_ATTENTION: Final = frozenset({Status.WARN, Status.FAIL, Status.ERROR})
_COLUMNS: Final = (Status.PASS, Status.WARN, Status.FAIL, Status.SKIP, Status.ERROR)
_PRIORITY: Final = (
    Status.ERROR,
    Status.FAIL,
    Status.WARN,
    Status.SKIP,
    Status.PASS,
)
_PRIORITY_RANK: Final = {status: rank for rank, status in enumerate(_PRIORITY)}
_INDENT: Final = "    "

# ANSI escape sequence pattern (CSI, OSC, etc.)
_ANSI_PATTERN = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]|\x1b\][^\x07]*\x07|\x1b[PX^_][^\x1b]*\x1b\\")
# Rich markup pattern (e.g., [bold], [/red], [link=...])
_RICH_MARKUP_PATTERN = re.compile(r"\[/?[a-zA-Z][a-zA-Z0-9 _=#-]*\]")
# Control characters (except newline, tab, carriage return)
_CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HEADER_SEPARATOR: Final = "-" * 48
_COLUMN_GAP: Final = "  "
_LEADING_WHITESPACE_PATTERN: Final = re.compile(r"^[ \t]*")
_WRAP_TOKEN_PATTERN: Final = re.compile(r"(?:PASS|WARN|FAIL|SKIP|ERROR) \d+|\S+|\s+")


def _char_width(char: str) -> int:
    if unicodedata.combining(char) or unicodedata.category(char) in {"Mn", "Me", "Cf"}:
        return 0
    return 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1


def _display_width(text: str) -> int:
    """Terminal cell width of ``text`` (ANSI escapes ignored; wide chars count as two)."""
    text = _ANSI_PATTERN.sub("", text)
    return sum(_char_width(char) for char in text)


def _split_long_token(token: str, width: int) -> list[str]:
    parts: list[str] = []
    current = ""
    current_width = 0
    for char in token:
        char_width = _char_width(char)
        if current and current_width + char_width > width:
            parts.append(current)
            current = char
            current_width = char_width
        else:
            current += char
            current_width += char_width
    if current or not parts:
        parts.append(current)
    return parts


def _wrap_content(content: str, width: int) -> list[str]:
    limit = max(width, 1)
    parts: list[str] = []
    current = ""
    current_width = 0
    for token in _WRAP_TOKEN_PATTERN.findall(content):
        if token.isspace():
            if current:
                token_width = _display_width(token)
                if current_width + token_width <= limit:
                    current += token
                    current_width += token_width
            continue
        token_width = _display_width(token)
        if current_width and current_width + token_width > limit:
            parts.append(current.rstrip())
            current = ""
            current_width = 0
        if token_width > limit:
            if current:
                parts.append(current.rstrip())
                current = ""
                current_width = 0
            chunks = _split_long_token(token, limit)
            parts.extend(chunks[:-1])
            current = chunks[-1]
            current_width = _display_width(current)
        else:
            current += token
            current_width += token_width
    if current or not parts:
        parts.append(current.rstrip())
    return parts


def _wrap_line(line: str, width: int) -> list[str]:
    if not line or _display_width(line) <= width:
        return [line]
    match = _LEADING_WHITESPACE_PATTERN.match(line)
    indent = match.group(0) if match is not None else ""
    content = line[len(indent) :]
    available = max(width - _display_width(indent), 1)
    return [indent + part for part in _wrap_content(content, available)]


def _pad(text: str, width: int, *, right: bool = False) -> str:
    padding = " " * max(width - _display_width(text), 0)
    return padding + text if right else text + padding


def _table_separator(widths: tuple[int, ...]) -> str:
    return _COLUMN_GAP.join("-" * width for width in widths)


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

    def render(
        self,
        report: Report,
        *,
        verbose: bool = False,
        locale: str = "en",
        width: int | None = None,
    ) -> str:
        catalog = load_catalog(locale)

        def text(code: str, default: str, **params: Any) -> str:
            return render_text(code, default, catalog=catalog, **params)

        page = report.page
        lines = [
            f"WebGrade {report.tool_version}",
            text("report.url", "URL: {url}", url=_sanitize(page.final_url)),
        ]
        if page.requested_url != page.final_url:
            lines.append(
                text("report.requested", "Requested: {url}", url=_sanitize(page.requested_url))
            )
        lines += [
            text("report.http-status", "HTTP status: {status}", status=page.status_code),
            text(
                "report.total-time",
                "Total response: {ms:.1f} ms",
                ms=page.total_ms,
            ),
            text("report.checks", "Checks: {count}", count=len(report.results)),
            "-" * max(1, min(48, width)) if width is not None else _HEADER_SEPARATOR,
            "",
            text(
                "report.overall",
                "Overall: {score}",
                score=_score(report.score.overall, report.score.grade, catalog),
            ),
        ]
        lines.append("")
        category_label = _sanitize(text("report.category-column", "Category"))
        score_label = _sanitize(text("report.score-column", "Score"))
        status_labels = [status.value for status in _COLUMNS]
        rows = [
            (
                _sanitize(text(f"category.{cat.category.value}", cat.category.display_name)),
                _score(cat.score, cat.grade, catalog),
                [str(cat.counts.get(status, 0)) for status in _COLUMNS],
            )
            for cat in report.score.categories
        ]
        category_width = max(
            _display_width(category_label),
            *(_display_width(name) for name, _, _ in rows),
        )
        score_width = max(
            _display_width(score_label),
            *(_display_width(score) for _, score, _ in rows),
        )
        status_widths = tuple(
            max(
                _display_width(label),
                *(_display_width(counts[index]) for _, _, counts in rows),
            )
            for index, label in enumerate(status_labels)
        )
        widths = (category_width, score_width, *status_widths)
        full_table_width = sum(widths) + len(_COLUMN_GAP) * (len(widths) - 1)
        if width is not None and full_table_width > width:
            for index, (name, score, counts) in enumerate(rows):
                if index:
                    lines.append("")
                lines.append(f"{category_label}: {name}")
                lines.append(f"{score_label}: {score}")
                lines.append(
                    _COLUMN_GAP.join(
                        f"{label} {value}"
                        for label, value in zip(status_labels, counts, strict=True)
                    )
                )
        else:
            numeric_headers = [
                _pad(label, status_width, right=True)
                for label, status_width in zip(status_labels, status_widths, strict=True)
            ]
            header = _COLUMN_GAP.join(
                (
                    _pad(category_label, category_width),
                    _pad(score_label, score_width, right=True),
                    *numeric_headers,
                )
            )
            lines.extend((header, _table_separator(widths)))
            for name, score, counts in rows:
                cells = (
                    _pad(name, category_width),
                    _pad(score, score_width, right=True),
                    *(
                        _pad(value, column_width, right=True)
                        for value, column_width in zip(counts, status_widths, strict=True)
                    ),
                )
                lines.append(_COLUMN_GAP.join(cells))
            lines.append(_table_separator(widths))

        shown = sorted(
            (r for r in report.results if verbose or r.status in _ATTENTION),
            key=lambda r: (_PRIORITY_RANK[r.status], r.rule_id),
        )
        if shown:
            label = (
                text("report.all-checks", "All checks: {count}", count=len(shown))
                if verbose
                else text("report.findings", "Findings: {count}", count=len(shown))
            )
            lines += ["", label]
        for index, result in enumerate(shown):
            if index:
                lines.append("")
            lines.append(f"[{result.status.value}] {result.rule_id}")
            msg_text = _sanitize(render_message(result.message, locale, catalog=catalog))
            lines.append(_INDENT + msg_text)
            if result.recommendation and result.status in _ATTENTION:
                rec_text = _sanitize(render_message(result.recommendation, locale, catalog=catalog))
                lines.append(_INDENT + text("report.fix", "Fix: {text}", text=rec_text))
            if verbose:
                lines.extend(
                    f"{_INDENT}{m.name} = {m.value}{' ' + m.unit if m.unit else ''}"
                    for m in result.metrics
                )
                lines.extend(f"{_INDENT}- {_sanitize(e)}" for e in result.evidence)
        if report.warnings:
            lines.append("")
            for w in report.warnings:
                warning_text = _sanitize(render_message(w, locale, catalog=catalog))
                lines.append(text("report.warning", "Warning: {text}", text=warning_text))
        summary_counts = dict.fromkeys(Status, 0)
        for result in report.results:
            summary_counts[result.status] += 1
        summary = " · ".join(f"{status.value} {summary_counts[status]}" for status in _COLUMNS)
        lines += ["", text("report.summary", "Summary: {counts}", counts=summary)]
        if width is not None:
            wrapped: list[str] = []
            for line in lines:
                wrapped.extend(_wrap_line(line, width))
            lines = wrapped
        return "\n".join(lines)


def _score(score: float | None, grade: str | None, catalog: Catalog | None = None) -> str:
    if score is None:
        if catalog is None:
            return "n/a"
        return render_text("report.not-available", "n/a", catalog=catalog)
    return f"{score:.1f} ({grade})"
