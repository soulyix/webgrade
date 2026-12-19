from typing import ClassVar, Final

from webgrade.models import Report, Status

_ATTENTION: Final = frozenset({Status.WARN, Status.FAIL, Status.ERROR})
_COLUMNS: Final = (Status.PASS, Status.WARN, Status.FAIL, Status.SKIP, Status.ERROR)


class TextReportGenerator:
    """Plain, ASCII-only text summary. Terminal styling belongs to the CLI layer."""

    name: ClassVar[str] = "text"
    file_extension: ClassVar[str] = "txt"

    def render(self, report: Report, *, verbose: bool = False) -> str:
        page = report.page
        lines = [
            f"WebGrade {report.tool_version} - {_ascii(page.final_url)} (HTTP {page.status_code})"
        ]
        if page.requested_url != page.final_url:
            lines.append(f"Requested: {_ascii(page.requested_url)}")
        lines.append(f"Overall: {_score(report.score.overall, report.score.grade)}")
        lines.append("")
        header = f"{'Category':<18}{'Score':>14}   " + " ".join(f"{s.value:>5}" for s in _COLUMNS)
        lines.append(header)
        for cat in report.score.categories:
            counts = " ".join(f"{cat.counts.get(s, 0):>5}" for s in _COLUMNS)
            lines.append(
                f"{cat.category.display_name:<18}{_score(cat.score, cat.grade):>14}   {counts}"
            )

        shown = [r for r in report.results if verbose or r.status in _ATTENTION]
        if shown:
            lines += ["", "All checks:" if verbose else "Findings:"]
        for result in shown:
            lines.append(
                f"[{result.status.value}] {result.rule_id} - {_ascii(result.message.text)}"
            )
            if result.recommendation and result.status in _ATTENTION:
                lines.append(f"      Fix: {_ascii(result.recommendation.text)}")
            if verbose:
                lines.extend(
                    f"      {m.name} = {m.value}{' ' + m.unit if m.unit else ''}"
                    for m in result.metrics
                )
                lines.extend(f"      - {_ascii(e)}" for e in result.evidence)
        if report.warnings:
            lines.append("")
            lines.extend(f"Warning: {_ascii(w.text)}" for w in report.warnings)
        return "\n".join(lines)


def _score(score: float | None, grade: str | None) -> str:
    return "n/a" if score is None else f"{score:.1f} ({grade})"


def _ascii(text: str) -> str:
    return text.encode("ascii", errors="backslashreplace").decode("ascii")
