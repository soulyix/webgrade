"""Self-contained HTML5 report generator.

Turns a :class:`~webgrade.models.Report` into a standalone HTML5 document.
Pure rendering layer: no I/O, no network, no third-party dependencies -- HTML
escaping uses the standard library ``html`` module and every page-derived value
(URL, messages, evidence, metrics, ...) is escaped before it enters the DOM.

Localization reuses the existing ``en``/``ru`` catalogs (rule titles, category
names, messages, recommendations, shared report labels). Machine identifiers
(rule ids, statuses, message codes, params, metric names) and numeric values stay
language-neutral and identical across locales.
"""

from datetime import UTC
from html import escape as _escape
from typing import ClassVar, Final

from webgrade.locales import Catalog, load_catalog, render_message, render_text
from webgrade.models import Message, Report, Status

_PRIORITY: tuple[Status, ...] = (
    Status.ERROR,
    Status.FAIL,
    Status.WARN,
    Status.SKIP,
    Status.PASS,
)
_PRIORITY_RANK: dict[Status, int] = {status: rank for rank, status in enumerate(_PRIORITY)}
_COLUMNS: tuple[Status, ...] = (
    Status.PASS,
    Status.WARN,
    Status.FAIL,
    Status.SKIP,
    Status.ERROR,
)
_ATTENTION: frozenset[Status] = frozenset({Status.WARN, Status.FAIL, Status.ERROR})
_GRADE_CLASSES: Final[dict[str, str]] = {
    "A": "grade-a",
    "B": "grade-b",
    "C": "grade-c",
    "D": "grade-d",
    "F": "grade-f",
}
_STATUS_CLASSES: Final[dict[Status, str]] = {
    Status.PASS: "status-pass",
    Status.WARN: "status-warn",
    Status.FAIL: "status-fail",
    Status.SKIP: "status-skip",
    Status.ERROR: "status-error",
}
_STYLES: Final = """\
:root {
  color-scheme: dark;
  --bg: #0c0c0e;
  --surface: #141416;
  --border: #29292e;
  --text: #e4e4e7;
  --muted: #c4c4cc;
  --strong: #fafafa;
  --status-pass: #4ade80;
  --status-warn: #eab308;
  --status-fail: #f87171;
  --status-error: #e879f9;
  --status-skip: #a1a1aa;
  --focus: #60a5fa;
  --grade-a: #4ade80;
  --grade-b: #a3e635;
  --grade-c: #eab308;
  --grade-d: #fb923c;
  --grade-f: #f87171;
}
*, *::before, *::after { box-sizing: border-box; }
html { background: var(--bg); }
body {
  margin: 0 auto;
  max-width: 1200px;
  padding: 24px clamp(16px, 3vw, 32px) 48px;
  background: var(--bg);
  color: var(--text);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas,
    "Liberation Mono", "Courier New", monospace;
  font-size: 14px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
h1 {
  margin: 0 0 16px;
  font-size: 1.75rem;
  line-height: 1.2;
  letter-spacing: -0.02em;
}
h2 {
  margin: 32px 0 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
  font-size: 1.15rem;
}
h3 { margin: 20px 0 8px; font-size: 1rem; overflow-wrap: anywhere; }
p { margin: 8px 0; }
strong { color: var(--strong); font-weight: 600; }
hr { margin: 24px 0; border: 0; border-top: 1px solid var(--border); }
ul { margin: 8px 0; padding-left: 20px; }
li { margin: 4px 0; overflow-wrap: anywhere; }
.table-wrap {
  width: 100%;
  margin: 12px 0 20px;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--surface);
}
table { width: 100%; border-collapse: collapse; background: var(--surface); }
th, td {
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  text-align: left;
  vertical-align: top;
  overflow-wrap: anywhere;
  word-break: break-word;
}
th {
  color: var(--muted);
  font-size: 0.8rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
tr:last-child td, tr:last-child th { border-bottom: 0; }
.score { font-weight: 600; }
.status { font-weight: 700; }
.status-pass, .grade-a { color: var(--status-pass); }
.status-warn, .grade-c { color: var(--status-warn); }
.status-fail, .grade-f { color: var(--status-fail); }
.status-error { color: var(--status-error); }
.status-skip { color: var(--status-skip); }
.grade-b { color: var(--grade-b); }
.grade-d { color: var(--grade-d); }
.score-panel { margin: 20px 0 28px; }
.score-panel h2 { margin-top: 0; }
.score-overview {
  display: grid;
  grid-template-columns: minmax(180px, 220px) minmax(0, 1fr);
  gap: 24px;
  align-items: center;
  margin: 12px 0 20px;
}
.score-gauge {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 200px;
  max-width: 100%;
  aspect-ratio: 1;
  margin: 0 auto;
}
.score-gauge svg { display: block; width: 100%; height: 100%; }
.gauge-track { fill: none; stroke: var(--border); stroke-width: 12; }
.gauge-value {
  fill: none;
  stroke: currentColor;
  stroke-width: 12;
  stroke-linecap: round;
  transform: rotate(-90deg);
  transform-origin: 50% 50%;
}
.score-gauge-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
}
.score-gauge-value { color: var(--strong); font-size: 2.6rem; font-weight: 700; line-height: 1; }
.score-gauge-grade { margin-top: 4px; font-size: 1.1rem; font-weight: 700; }
.score-gauge.is-missing .score-gauge-value { color: var(--muted); }
.score-categories { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.category-bar-head { display: flex; justify-content: space-between; gap: 8px; }
.category-bar-name { min-width: 0; overflow-wrap: anywhere; }
.category-bar-score { color: var(--muted); white-space: nowrap; }
.category-bar-track {
  height: 8px;
  margin-top: 4px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--border);
}
.category-bar-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: currentColor;
}
.category-bar-row.is-missing .category-bar-score { color: var(--muted); opacity: 0.7; }
.status-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.summary-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface);
  font-size: 0.85rem;
}
.summary-item .status-count { font-weight: 700; }
.is-zero { color: var(--muted); opacity: 0.7; }
.overall-line { margin: 12px 0 0; color: var(--muted); font-size: 0.9rem; }
.report-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  margin: 12px 0 8px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--surface);
}
.filter-field { display: flex; flex-direction: column; gap: 4px; min-width: 160px; }
.filter-field label { color: var(--muted); font-size: 0.8rem; font-weight: 600; }
.filter-field select,
.filter-field input {
  width: 100%;
  padding: 6px 8px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--bg);
  color: var(--text);
  font: inherit;
}
.filter-field select:focus-visible,
.filter-field input:focus-visible,
.filter-reset:focus-visible,
.rule-details summary:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}
.filter-search { flex: 1 1 260px; }
.filter-search input { min-width: 220px; }
.filter-reset {
  padding: 6px 12px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--bg);
  color: var(--text);
  font: inherit;
  cursor: pointer;
}
.filter-reset:hover { border-color: var(--muted); }
.filter-count { margin: 8px 0 12px; color: var(--muted); font-size: 0.85rem; }
.filter-empty {
  margin: 12px 0;
  padding: 12px;
  border: 1px dashed var(--border);
  border-radius: 6px;
  color: var(--muted);
  text-align: center;
}
.is-filtered-out { display: none; }
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
.rule-card {
  margin: 0 0 12px;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  break-inside: avoid;
}
.rule-card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
}
.rule-meta { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.rule-id {
  color: var(--muted);
  font-size: 0.8rem;
  overflow-wrap: anywhere;
}
.rule-category {
  padding: 1px 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--muted);
  font-size: 0.75rem;
  overflow-wrap: anywhere;
}
.rule-title {
  flex-basis: 100%;
  margin: 0;
  color: var(--strong);
  font-size: 1rem;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.rule-result p { margin: 6px 0; }
.rule-fix {
  margin: 10px 0 0;
  padding: 8px 10px;
  border-left: 2px solid var(--focus);
  border-radius: 4px;
  background: var(--bg);
  color: var(--text);
  font-weight: 400;
}
.rule-details {
  margin: 8px 0 0;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--bg);
}
.rule-details summary {
  cursor: pointer;
  color: var(--muted);
  font-size: 0.85rem;
  font-weight: 600;
}
.rule-details ul { margin: 6px 0 0; }
.status-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border: 1px solid currentColor;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 700;
  letter-spacing: 0.04em;
}
@media (max-width: 720px) {
  body { padding: 16px 12px 32px; font-size: 13px; }
  h1 { font-size: 1.4rem; }
  h2 { margin-top: 24px; }
  th, td { padding: 6px 8px; }
  table { min-width: 520px; }
  .score-overview { grid-template-columns: 1fr; gap: 16px; }
  .score-gauge { width: min(180px, 60vw); }
  .summary-item { font-size: 0.8rem; }
  .rule-card { padding: 10px 12px; }
  .report-controls { align-items: stretch; }
  .filter-field, .filter-search { min-width: 100%; }
  .filter-search input { min-width: 0; width: 100%; }
  .filter-reset { width: 100%; }
}
@media (max-width: 480px) {
  body { padding: 14px 10px 28px; }
  h1 { font-size: 1.3rem; }
  h2 { font-size: 1.05rem; }
  .score-gauge { width: min(160px, 70vw); }
  .rule-card { padding: 10px; }
  .rule-meta { gap: 6px; }
  .summary-item { padding: 4px 8px; }
  .status-summary { gap: 6px; }
  table { min-width: 440px; }
}
@media print {
  :root {
    color-scheme: light;
    --bg: #ffffff;
    --surface: #ffffff;
    --border: #cccccc;
    --text: #111111;
    --muted: #333333;
    --strong: #000000;
    --status-pass: #15803d;
    --status-warn: #a16207;
    --status-fail: #b91c1c;
    --status-error: #a21caf;
    --status-skip: #52525b;
    --focus: #1d4ed8;
    --grade-a: #15803d;
    --grade-b: #4d7c0f;
    --grade-c: #a16207;
    --grade-d: #c2410c;
    --grade-f: #b91c1c;
  }
  html, body { background: #ffffff; color: #111111; }
  body { max-width: none; padding: 0; font-size: 11pt; }
  h1, h2, h3, strong { color: #000000; }
  h2 { border-bottom-color: #cccccc; }
  .table-wrap, table, th, td { background: #ffffff; border-color: #cccccc; }
  th { color: #333333; }
  hr { border-top-color: #cccccc; }
  .table-wrap { overflow: visible; }
  table { min-width: 0; }
  .status-pass, .grade-a { color: #15803d; }
  .status-warn, .grade-c { color: #a16207; }
  .status-fail, .grade-f { color: #b91c1c; }
  .status-error { color: #a21caf; }
  .status-skip { color: #52525b; }
  .grade-b { color: #4d7c0f; }
  .grade-d { color: #c2410c; }
  .summary-item, .score-panel { background: #ffffff; border-color: #cccccc; }
  .rule-card, .rule-fix, .rule-details {
    background: #ffffff;
    border-color: #cccccc;
    color: #111111;
  }
  .rule-card-header { border-bottom-color: #cccccc; }
  .rule-fix { color: #111111; border-left-color: #666666; }
  .rule-details summary { color: #333333; }
  .rule-id, .rule-category, .category-bar-score, .overall-line { color: #333333; }
  .rule-category { border-color: #999999; }
  .score-gauge-value { color: #000000; }
  .gauge-track { stroke: #cccccc; }
  .category-bar-track { background: #e5e5e5; }
  .category-bar-row.is-missing .category-bar-score { color: #333333; opacity: 1; }
  .is-zero { color: #666666; opacity: 1; }
  .report-controls, .filter-count, .filter-empty { display: none !important; }
  .rule-card.is-filtered-out { display: block !important; }
  tr, h2, h3, .score-overview { break-inside: avoid; }
  .rule-card { break-inside: avoid; }
}"""

_SCRIPT: Final = """\
(function () {
  "use strict";
  var root = document.getElementById("rule-results");
  var statusFilter = document.getElementById("filter-status");
  var categoryFilter = document.getElementById("filter-category");
  var searchInput = document.getElementById("filter-search");
  var resetButton = document.getElementById("filter-reset");
  var countText = document.getElementById("filter-count-text");
  var emptyState = document.getElementById("filter-empty");
  if (!root || !statusFilter || !categoryFilter || !searchInput || !resetButton
      || !countText || !emptyState) {
    return;
  }
  var cards = Array.prototype.slice.call(root.querySelectorAll("article.rule-card"));
  var template = countText.getAttribute("data-template") || "";
  function textOf(card, selector) {
    var node = card.querySelector(selector);
    return node ? (node.textContent || "") : "";
  }
  function applyFilters() {
    var status = statusFilter.value;
    var category = categoryFilter.value;
    var query = (searchInput.value || "").trim().toLowerCase();
    var visible = 0;
    cards.forEach(function (card) {
      var matchesStatus = status === "" || card.getAttribute("data-status") === status;
      var matchesCategory = category === "" || card.getAttribute("data-category") === category;
      var haystack = (
        textOf(card, ".rule-id") + " " +
        textOf(card, ".rule-title") + " " +
        textOf(card, ".rule-message")
      ).toLowerCase();
      var matchesSearch = query === "" || haystack.indexOf(query) !== -1;
      var matches = matchesStatus && matchesCategory && matchesSearch;
      card.classList.toggle("is-filtered-out", !matches);
      if (matches) {
        visible += 1;
      }
    });
    countText.textContent = template
      .replace("{visible}", String(visible))
      .replace("{total}", String(cards.length));
    emptyState.hidden = visible !== 0;
  }
  statusFilter.addEventListener("change", applyFilters);
  categoryFilter.addEventListener("change", applyFilters);
  searchInput.addEventListener("input", applyFilters);
  resetButton.addEventListener("click", function () {
    statusFilter.value = "";
    categoryFilter.value = "";
    searchInput.value = "";
    applyFilters();
    searchInput.focus();
  });
  applyFilters();
})();
"""


def _escape_text(value: str) -> str:
    """Escape text for safe insertion into HTML (text or attribute context)."""
    return _escape(value, quote=True)


def _format_score(score: float | None, grade: str | None, catalog: Catalog) -> str:
    if score is None:
        return render_text("report.not-available", "n/a", catalog=catalog)
    return f"{score:.1f} ({grade})"


def _grade_class(grade: str | None) -> str:
    if grade is None:
        return ""
    return _GRADE_CLASSES.get(grade, "")


def _class_attr(*classes: str) -> str:
    value = " ".join(item for item in classes if item)
    return f' class="{_escape_text(value)}"' if value else ""


def _render_gauge(
    score: float | None,
    grade: str | None,
    label_text: str,
    catalog: Catalog,
) -> str:
    missing = score is None
    classes = _class_attr("score-gauge", _grade_class(grade), "is-missing" if missing else "")
    value_text = (
        render_text("report.not-available", "n/a", catalog=catalog)
        if score is None
        else f"{score:.1f}"
    )
    parts = [f"<div{classes}>"]
    parts.append(
        '<svg viewBox="0 0 120 120" aria-hidden="true" focusable="false">'
        '<circle class="gauge-track" cx="60" cy="60" r="54"></circle>'
    )
    if score is not None:
        parts.append(
            f'<circle class="gauge-value" cx="60" cy="60" r="54" pathLength="100" '
            f'stroke-dasharray="{score:.1f} {100.0 - score:.1f}"></circle>'
        )
    parts.append("</svg>")
    parts.append(f'<div class="score-gauge-center" title="{_escape_text(label_text)}">')
    parts.append(f'<span class="score-gauge-value">{_escape_text(value_text)}</span>')
    if grade is not None:
        parts.append(f'<span class="score-gauge-grade">{_escape_text(grade)}</span>')
    parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def _render_category_bars(report: Report, locale: str, catalog: Catalog) -> str:
    parts: list[str] = ['<div class="score-categories">']
    for category_score in report.score.categories:
        name = render_text(
            f"category.{category_score.category.value}",
            category_score.category.display_name,
            locale=locale,
            catalog=catalog,
        )
        score_text = _format_score(category_score.score, category_score.grade, catalog)
        missing = category_score.score is None
        width = "0" if missing else f"{category_score.score:.1f}%"
        row_classes = _class_attr("category-bar-row", "is-missing" if missing else "")
        score_classes = _class_attr(
            "category-bar-score",
            "" if missing else _grade_class(category_score.grade),
        )
        fill_classes = _class_attr(
            "category-bar-fill",
            "" if missing else _grade_class(category_score.grade),
        )
        parts.append(f"<div{row_classes}>")
        parts.append('<div class="category-bar-head">')
        parts.append(f'<span class="category-bar-name">{_escape_text(name)}</span>')
        parts.append(f"<span{score_classes}>{_escape_text(score_text)}</span>")
        parts.append("</div>")
        parts.append('<div class="category-bar-track">')
        parts.append(f'<span{fill_classes} style="width: {width}"></span>')
        parts.append("</div>")
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def _render_summary(report: Report) -> str:
    counts = dict.fromkeys(_COLUMNS, 0)
    for result in report.results:
        counts[result.status] += 1
    parts: list[str] = ['<ul class="status-summary">']
    for status in _COLUMNS:
        count = counts[status]
        classes = _class_attr(
            "summary-item",
            _STATUS_CLASSES[status],
            "is-zero" if count == 0 else "",
        )
        parts.append(
            f"<li{classes}>"
            f'<span class="status-label">{_escape_text(status.value)}</span>'
            f'<span class="status-count">{_escape_text(str(count))}</span>'
            f"</li>"
        )
    parts.append("</ul>")
    return "".join(parts)


class HtmlReportGenerator:
    """Standalone HTML5 report with embedded CSS and no JavaScript or external assets."""

    name: ClassVar[str] = "html"
    file_extension: ClassVar[str] = "html"

    def render(
        self,
        report: Report,
        *,
        verbose: bool = False,
        locale: str = "en",
        width: int | None = None,
    ) -> str:
        del width  # HTML output is never wrapped to a terminal width
        catalog = load_catalog(locale)

        def label(code: str, default: str, **params: object) -> str:
            return render_text(code, default, locale=locale, catalog=catalog, **params)

        def rendered(message: Message) -> str:
            return render_message(message, locale=locale, catalog=catalog)

        page = report.page
        parts: list[str] = []
        parts.append("<!DOCTYPE html>")
        parts.append(f'<html lang="{_escape_text(locale)}">')
        parts.append("<head>")
        parts.append('<meta charset="utf-8">')
        parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
        parts.append(f"<title>{_escape_text(label('report.title', 'WebGrade Report'))}</title>")
        parts.append(f"<style>{_STYLES}</style>")
        parts.append(
            "<noscript><style>.report-controls, .filter-count, .filter-empty "
            "{ display: none; }</style></noscript>"
        )
        parts.append("</head>")
        parts.append("<body>")

        # ---- Header -------------------------------------------------------
        parts.append("<h1>")
        parts.append(_escape_text(label("report.title", "WebGrade Report")))
        parts.append("</h1>")
        generated_at = label(
            "report.generated",
            "Generated: {at}",
            at=report.generated_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"),
        )
        parts.append("<p>")
        parts.append(f"<strong>{_escape_text(generated_at)}</strong>")
        parts.append("</p>")
        tool_line = label(
            "report.tool", "Tool: {tool} {version}", tool=report.tool, version=report.tool_version
        )
        parts.append("<p>")
        parts.append(f"<strong>{_escape_text(tool_line)}</strong>")
        parts.append("</p>")

        # ---- Score panel --------------------------------------------------
        overall_label = label(
            "report.overall",
            "Overall: {score}",
            score=_format_score(report.score.overall, report.score.grade, catalog),
        )
        parts.append('<section class="score-panel">')
        parts.append(f"<h2>{_escape_text(label('report.overall-score', 'Overall score'))}</h2>")
        parts.append('<div class="score-overview">')
        parts.append(
            _render_gauge(report.score.overall, report.score.grade, overall_label, catalog)
        )
        parts.append(_render_category_bars(report, locale, catalog))
        parts.append("</div>")
        parts.append(_render_summary(report))
        overall_classes = _class_attr(
            "score", "overall-line", "sr-only", _grade_class(report.score.grade)
        )
        parts.append(f"<p{overall_classes}>{_escape_text(overall_label)}</p>")
        parts.append("</section>")

        # ---- Page information --------------------------------------------
        parts.append(f"<h2>{_escape_text(label('report.page-info', 'Page information'))}</h2>")
        parts.append('<div class="table-wrap">')
        parts.append("<table>")
        info_rows: list[tuple[str, str]] = [
            (label("report.page-url", "Page URL"), _escape_text(page.final_url)),
        ]
        if page.requested_url != page.final_url:
            info_rows.append(
                (
                    label("report.requested-url", "Requested URL"),
                    _escape_text(page.requested_url),
                )
            )
        not_available = render_text("report.not-available", "n/a", catalog=catalog)
        info_rows += [
            (
                label("report.http-status-label", "HTTP status"),
                _escape_text(str(page.status_code)),
            ),
            (
                label("report.content-type", "Content type"),
                _escape_text(page.content_type or not_available),
            ),
            (
                label("report.size", "Size"),
                _escape_text(label("report.bytes", "{value} bytes", value=page.size_bytes)),
            ),
            (
                label("report.transfer-size", "Transfer size"),
                _escape_text(label("report.bytes", "{value} bytes", value=page.transfer_bytes)),
            ),
            (
                label("report.headers-time", "Headers time"),
                _escape_text(label("report.ms", "{value:.1f} ms", value=page.headers_ms)),
            ),
            (
                label("report.total-time-label", "Total time"),
                _escape_text(label("report.ms", "{value:.1f} ms", value=page.total_ms)),
            ),
        ]
        if page.redirect_chain:
            info_rows.append(
                (
                    label("report.redirects", "Redirects"),
                    _escape_text(" → ".join(page.redirect_chain)),
                )
            )
        for label_text, value in info_rows:
            parts.append("<tr>")
            parts.append(f"<td>{_escape_text(label_text)}</td>")
            parts.append(f"<td>{value}</td>")
            parts.append("</tr>")
        parts.append("</table>")
        parts.append("</div>")

        # ---- Category scores ---------------------------------------------
        parts.append(f"<h2>{_escape_text(label('report.category-scores', 'Category scores'))}</h2>")
        parts.append('<div class="table-wrap">')
        parts.append("<table>")
        parts.append("<thead><tr>")
        parts.append(f"<th>{_escape_text(label('report.category-column', 'Category'))}</th>")
        parts.append(f"<th>{_escape_text(label('report.score-column', 'Score'))}</th>")
        for status in _COLUMNS:
            parts.append(
                f"<th{_class_attr('status', _STATUS_CLASSES[status])}>"
                f"{_escape_text(status.value)}</th>"
            )
        parts.append("</tr></thead>")
        parts.append("<tbody>")
        for category_score in report.score.categories:
            name = render_text(
                f"category.{category_score.category.value}",
                category_score.category.display_name,
                locale=locale,
                catalog=catalog,
            )
            parts.append("<tr>")
            parts.append(f"<td>{_escape_text(name)}</td>")
            score_cell = _format_score(category_score.score, category_score.grade, catalog)
            parts.append(
                f"<td{_class_attr('score', _grade_class(category_score.grade))}>"
                f"{_escape_text(score_cell)}</td>"
            )
            for status in _COLUMNS:
                count = category_score.counts.get(status, 0)
                cell_classes = _class_attr(
                    "status", _STATUS_CLASSES[status], "is-zero" if count == 0 else ""
                )
                parts.append(f"<td{cell_classes}>{_escape_text(str(count))}</td>")
            parts.append("</tr>")
        parts.append("</tbody>")
        parts.append("</table>")
        parts.append("</div>")

        # ---- Rule results -------------------------------------------------
        # All results are always shown (PASS/SKIP included); verbose only adds
        # metrics and evidence. Sorting is deterministic: by status priority,
        # then by rule id.
        shown = sorted(report.results, key=lambda r: (_PRIORITY_RANK[r.status], r.rule_id))
        parts.append(f"<h2>{_escape_text(label('report.rule-results', 'Rule results'))}</h2>")
        checks_label = label("report.checks", "Checks: {count}", count=len(report.results))
        parts.append(f"<p>{_escape_text(checks_label)}</p>")

        # ---- Filters (progressive enhancement; all results stay in the DOM) --
        parts.append(
            f'<div class="report-controls" role="group" '
            f'aria-label="{_escape_text(label("report.filters", "Filters"))}">'
        )
        parts.append('<div class="filter-field">')
        parts.append(
            f'<label for="filter-status">'
            f"{_escape_text(label('report.filter-status', 'Status'))}</label>"
        )
        parts.append('<select id="filter-status">')
        parts.append(
            f'<option value="">'
            f"{_escape_text(label('report.filter-all-statuses', 'All statuses'))}</option>"
        )
        for status in _COLUMNS:
            parts.append(
                f'<option value="{_escape_text(status.value)}">'
                f"{_escape_text(status.value)}</option>"
            )
        parts.append("</select>")
        parts.append("</div>")
        parts.append('<div class="filter-field">')
        parts.append(
            f'<label for="filter-category">'
            f"{_escape_text(label('report.filter-category', 'Category'))}</label>"
        )
        parts.append('<select id="filter-category">')
        parts.append(
            f'<option value="">'
            f"{_escape_text(label('report.filter-all-categories', 'All categories'))}</option>"
        )
        categories = sorted({result.category for result in report.results}, key=lambda c: c.value)
        for category in categories:
            category_name = render_text(
                f"category.{category.value}",
                category.display_name,
                locale=locale,
                catalog=catalog,
            )
            parts.append(
                f'<option value="{_escape_text(category.value)}">'
                f"{_escape_text(category_name)}</option>"
            )
        parts.append("</select>")
        parts.append("</div>")
        parts.append('<div class="filter-field filter-search">')
        parts.append(
            f'<label for="filter-search">'
            f"{_escape_text(label('report.filter-search', 'Search'))}</label>"
        )
        search_hint = label("report.filter-search-hint", "Search by rule ID, title or message")
        parts.append(
            f'<input id="filter-search" type="search" autocomplete="off" '
            f'placeholder="{_escape_text(search_hint)}" '
            f'aria-label="{_escape_text(search_hint)}">'
        )
        parts.append("</div>")
        parts.append(
            f'<button type="button" class="filter-reset" id="filter-reset">'
            f"{_escape_text(label('report.filter-reset', 'Reset filters'))}</button>"
        )
        parts.append("</div>")
        total = len(report.results)
        count_template = catalog.get_template("report.filter-count")
        if count_template is None:
            count_template = "Showing {visible} of {total}"
        count_text = label(
            "report.filter-count",
            "Showing {visible} of {total}",
            visible=total,
            total=total,
        )
        parts.append('<p class="filter-count">')
        parts.append(
            f'<span id="filter-count-text" role="status" aria-live="polite" '
            f'data-template="{_escape_text(count_template)}">'
            f"{_escape_text(count_text)}</span>"
        )
        parts.append("</p>")
        empty_text = label("report.filter-empty", "No results match the current filters.")
        parts.append(
            f'<p id="filter-empty" class="filter-empty" hidden>{_escape_text(empty_text)}</p>'
        )

        # Filtering is client-side only: scores and counts in the report are never
        # recalculated, and the cards keep their data-status/data-category values.
        parts.append('<div id="rule-results">')
        for result in shown:
            title = render_text(
                f"{result.rule_id}.title",
                result.title,
                locale=locale,
                catalog=catalog,
            )
            category_name = render_text(
                f"category.{result.category.value}",
                result.category.display_name,
                locale=locale,
                catalog=catalog,
            )
            status_class = _STATUS_CLASSES[result.status]
            card_attrs = (
                f' class="rule-card"'
                f' data-status="{_escape_text(result.status.value)}"'
                f' data-category="{_escape_text(result.category.value)}"'
            )
            parts.append(f"<article{card_attrs}>")
            parts.append('<header class="rule-card-header">')
            parts.append('<div class="rule-meta">')
            parts.append(f'<span class="rule-id">{_escape_text(result.rule_id)}</span>')
            parts.append(f'<span class="rule-category">{_escape_text(category_name)}</span>')
            parts.append(
                f"<span{_class_attr('status-badge', 'status', status_class)}>"
                f"{_escape_text(result.status.value)}</span>"
            )
            parts.append("</div>")
            parts.append(f'<h3 class="rule-title">{_escape_text(title)}</h3>')
            parts.append("</header>")
            parts.append('<div class="rule-result">')
            parts.append("<p>")
            parts.append(
                f"<strong>{_escape_text(label('report.message', 'Message'))}:</strong> "
                f'<span class="rule-message">'
                f"{_escape_text(rendered(result.message))}</span>"
            )
            parts.append("</p>")
            if result.recommendation and result.status in _ATTENTION:
                fix_text = label(
                    "report.fix",
                    "Fix: {text}",
                    text=rendered(result.recommendation),
                )
                parts.append(f'<p class="rule-fix">{_escape_text(fix_text)}</p>')
            if verbose:
                if result.metrics:
                    metrics_heading = label("report.metrics", "Metrics")
                    parts.append('<details class="rule-details">')
                    parts.append(f"<summary>{_escape_text(metrics_heading)}</summary>")
                    parts.append("<ul>")
                    for metric in result.metrics:
                        unit = f" {metric.unit}" if metric.unit else ""
                        parts.append("<li>")
                        parts.append(f"{_escape_text(metric.name)} = ")
                        parts.append(f"{_escape_text(str(metric.value))}")
                        parts.append(f"{_escape_text(unit)}")
                        parts.append("</li>")
                    parts.append("</ul>")
                    parts.append("</details>")
                if result.evidence:
                    evidence_heading = label("report.evidence", "Evidence")
                    parts.append('<details class="rule-details">')
                    parts.append(f"<summary>{_escape_text(evidence_heading)}</summary>")
                    parts.append("<ul>")
                    for evidence in result.evidence:
                        parts.append(f"<li>{_escape_text(evidence)}</li>")
                    parts.append("</ul>")
                    parts.append("</details>")
            parts.append("</div>")
            parts.append("</article>")
        parts.append("</div>")

        # ---- Warnings ------------------------------------------------------
        if report.warnings:
            parts.append(f"<h2>{_escape_text(label('report.warnings', 'Warnings'))}</h2>")
            for warning in report.warnings:
                parts.append(f"<p>{_escape_text(rendered(warning))}</p>")

        parts.append(f"<script>{_SCRIPT}</script>")
        parts.append("</body>")
        parts.append("</html>")
        return "".join(parts)


__all__ = ["HtmlReportGenerator"]
