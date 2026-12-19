# Adding a rule

Touch exactly three places: the rule module, its package `RULES`, a test.

## 1. Create `src/webgrade/rules/seo/meta_description.py`
```python
from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class MetaDescriptionRule(Rule):
    """Page has a meta description of reasonable length."""

    id = "seo.meta-description"          # "<category value>.<slug>", unique
    title = "Page has a meta description"
    category = Category.SEO
    weight = 1.5                          # relative importance inside the category

    _MIN: ClassVar[int] = 50
    _MAX: ClassVar[int] = 160

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        tag = ctx.soup.select_one('meta[name="description" i]')
        content = " ".join(str(tag.get("content", "")).split()) if tag else ""
        metrics = (Metric(name="description_length", value=len(content), unit="chars"),)
        advice = Message.of(
            "seo.meta-description.advice",
            "Add a unique description of {min_length}-{max_length} characters.",
            min_length=self._MIN,
            max_length=self._MAX,
        )
        if not content:
            return Finding.fail(
                Message.of("seo.meta-description.missing", "The page has no meta description."),
                recommendation=advice,
                metrics=metrics,
            )
        if not self._MIN <= len(content) <= self._MAX:
            return Finding.warn(
                Message.of(
                    "seo.meta-description.length-out-of-range",
                    "The description is {length} characters long.",
                    length=len(content),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(content,),
            )
        return Finding.passed(
            Message.of("seo.meta-description.ok", "The meta description is present."),
            metrics=metrics,
        )
```

## Messages (localization contract)
- Every message and recommendation is `Message.of(code, template, **params)`.
- `code` and `template` are **string literals**: no f-strings, variables, `+` or `.format()`. Adjacent literals (`"a " "b"`) are fine for long templates.
- `code` starts with the rule id and a dot (`seo.meta-description.missing`); lowercase, `[a-z0-9-]` segments.
- Variable parts (counts, sizes, thresholds, header values) are keyword params and placeholders `{name}`; placeholders and params must match exactly.
- Different outcomes get different codes even if the text is the same (`...some-missing` vs `...many-missing`). One code = one template, forever; change meaning ⇒ new code.
- Page-derived text goes to `evidence`, not into messages.
- The engine converts violations (foreign code prefix) into an `ERROR` result; `tests/test_messages.py` checks literals, uniqueness and prefixes statically.

## 2. Register in `src/webgrade/rules/seo/__init__.py`
```python
from webgrade.rules.seo.meta_description import MetaDescriptionRule
RULES: Final[tuple[Rule, ...]] = (TitleRule(), MetaDescriptionRule())
```
`build_default_registry()` picks it up automatically. Nothing else changes (CLI, engine, scoring).

## 3. Test in `tests/test_rules.py` (or a new `tests/test_rules_<category>.py`)
```python
@pytest.mark.parametrize(("html", "status"), [
    ('<meta name="description" content="' + "x" * 80 + '">', Status.PASS),
    ("<p>none</p>", Status.FAIL),
])
def test_seo_meta_description(html: str, status: Status) -> None:
    assert MetaDescriptionRule().evaluate(make_ctx(f"<html><head>{html}</head></html>")).status is status
```
`make_ctx(html, url=..., headers={...}, status=..., transfer_bytes=...)` builds an `AnalysisContext` without any network.

## Needing robots.txt / sitemap.xml
Declare it; the engine prefetches it (same origin, through the limited fetcher):
```python
required_resources = frozenset({ResourceKind.ROBOTS_TXT})
def evaluate(self, ctx):
    robots = ctx.resource(ResourceKind.ROBOTS_TXT)       # None => could not be fetched
    if robots is None or robots.status_code != 200:
        return Finding.fail(
            Message.of("seo.robots.missing", "robots.txt is missing."),
            recommendation=Message.of("seo.robots.advice", "Publish a robots.txt file."),
        )
```
Need another file kind? Add it to `ResourceKind` in `models.py` (value = file name) and update `docs/CONTRACTS.md`.
Test with `FakeFetcher` through `AnalysisEngine` (see `tests/test_engine.py::test_required_resources_are_prefetched_by_engine`).

## Checklist
- Status semantics: `PASS` OK · `WARN` improvable · `FAIL` clear problem · `SKIP` not applicable (excluded from score). Never return `ERROR`.
- Weight 1–3 typical; security/critical checks heavier.
- No I/O, no globals, no imports from other rules or from `engine`/`http_fetcher`/`cli`/`reporting`.
- Do not mutate `ctx.soup`. Data needed by ≥2 rules → add a `cached_property` to `AnalysisContext` instead of recomputing.
- Always give a `recommendation` (a `Message`) for WARN/FAIL. Keep messages one sentence, English default text.
- Time-based rules: use `ctx.page.headers_ms` / `total_ms` (client-side; `headers_ms` is not an exact TTFB, do not call it TTFB in messages).
- Text decoding is already done (`ctx.html`); do not re-decode `ctx.page.body`.
- Run `ruff check . && ruff format --check . && mypy && pytest`.
