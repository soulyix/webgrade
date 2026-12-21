# Contracts

Source of truth is the code; this is the summary. Change both together.

## Enums (`models.py`)
- `Status`: `PASS WARN FAIL SKIP ERROR`. Rules may return PASS/WARN/FAIL/SKIP (SKIP = not applicable). ERROR is produced only by the engine when a rule crashes or returns a non-`Finding`.
- `Category` (value = id prefix = `--only` value): `seo`, `accessibility`, `performance`, `security` ("Security Headers"), `best-practices`. `Category.display_name` for UI.
  - **Note**: The `security` category ("Security Headers") evaluates the *configuration of HTTP security headers* only. It does not assess overall site security, application-level vulnerabilities, or server-side configuration beyond the observed headers. A high score means headers are well-configured; it does not guarantee the site is secure.
- `ResourceKind`: `robots.txt`, `sitemap.xml`, `favicon.ico` (`.path` = `/robots.txt`...).

## `robots.txt` handling
The engine fetches `robots.txt` as an auxiliary resource when a rule declares `required_resources = frozenset({ResourceKind.ROBOTS_TXT})`. It does **not** honour `Disallow` directives for the target URL being analysed. The CLI user explicitly chose the URL, and treating `robots.txt` as a block list would prevent legitimate analysis of pages the user wants to audit. This behaviour is documented and will not change. Rules that need `robots.txt` content (e.g. to check for its presence) should still declare the dependency; the fetch is best-effort and failures become `engine.resource-unavailable` warnings.

## Message (localization contract, `models.py`)
```python
Message(code: str, text: str, params: Mapping[str, int|float|str|bool])   # frozen, params immutable
Message.of("seo.title.length-out-of-range", "The title is {length} characters long.", length=7)
```
- `code`: stable, lowercase `area.slug[.slug]` (`[a-z0-9-]` segments). **Rule messages must start with the rule id + "."**; engine messages use `engine.*` (`engine.rule-error`, `engine.http-status`, `engine.resource-unavailable`). The engine turns a rule result with a foreign code into an `ERROR` result.
- `Message.of(code, template, /, **params)`: placeholders are plain identifiers (format specs like `{x:.1f}` allowed) and must equal the param names exactly; `text = template.format(**params)`.
- `code` and `template` must be **string literals** (checked by `tests/test_messages.py`); one code ⇒ one template. Changing a template's meaning or placeholders ⇒ new code. Never reuse a retired code.
- Params are the only variable parts: numbers, ids, header values, counts, or other language-neutral tokens. Never build English prose into a param; page-derived snippets and diagnostic details belong in `evidence` (not translated).
- Used for `Finding.message`, `Finding.recommendation`, `RuleResult.*`, `Report.warnings`. `Metric.name` is already a stable id. `engine.rule-error` carries `error_type`; the exception detail goes to `evidence`.
- Catalogs (`src/webgrade/locales/en.json`, `ru.json`) also hold non-`Message.of` UI strings: `<rule-id>.title` for every rule, `category.<value>` for categories, `report.*` for text-report labels, and `cli.*` for CLI errors/status text. They are package data: every key/placeholder set must match across catalogs; missing keys fall back to the English source string via `render_text`.

## Rule (`rules/base.py`)
```python
class Rule(ABC):
    id: ClassVar[str]            # "<category.value>.<slug>", [a-z0-9-], unique
    title: ClassVar[str]
    category: ClassVar[Category]
    weight: ClassVar[float] = 1.0                      # > 0
    required_resources: ClassVar[frozenset[ResourceKind]] = frozenset()
    def evaluate(self, ctx: AnalysisContext) -> Finding: ...   # sync, no I/O
```
`RuleRegistry.register` validates id format, id prefix == category, non-empty title, weight > 0, uniqueness (`RegistryError`). 41 built-in rules total across the 5 categories, listed explicitly in `rules/builtin.py` (no import-time registration).

## Finding / RuleResult (`models.py`)
```python
Finding(status, message: Message, recommendation: Message | None = None, metrics=(), evidence=())
Finding.passed(msg, *, recommendation=None, metrics=(), evidence=())   # also .warn .fail
Finding.skip(msg, *, metrics=(), evidence=())      # msg and recommendation are Message objects
Metric(name, value: int|float|str|bool, unit=None)
```
`evidence`: short strings (use `evidence_sample`, ≤5 items, ≤160 chars). `RuleResult` = `Finding` fields + `rule_id, title, category, weight, duration_ms` (set by engine).

## AnalysisContext (`context.py`)
`page: FetchResult`, `final_url`, `status_code`, `is_https`, `html: str`, `soup: BeautifulSoup` (read-only!), `header(name)`, `header_values(name)`, `resource(kind) -> FetchResult | None` (None = not requested or fetch failed; any HTTP status otherwise).

## Fetcher / FetchResult (`source.py`)
```python
class Fetcher(Protocol):
    async def fetch(self, url: str) -> FetchResult: ...   # any HTTP status returns; failures raise FetchError
FetchResult(requested_url, final_url, status_code, headers: tuple[tuple[str,str],...] (lowercase names),
            body: bytes (decoded), transfer_bytes, headers_ms, total_ms, redirect_chain)
  .header(name) .header_values(name) .media_type .charset (HTTP) .encoding (detected) .text .is_html
detect_encoding(body, http_charset) -> codec name   # BOM > HTTP charset > <meta> (first 4 KiB) > utf-8
```
Timings (client side, final request, pacing waits excluded, DNS/connect/TLS included): `headers_ms` = until response headers received (approximates but is **not** an exact TTFB), `total_ms` = until body fully read, `total_ms >= headers_ms`.

`HttpFetcher(config, *, transport=None)`: async context manager, one per analysis. Per-request `timeout_s`, budget `max_requests`, pacing `min_request_interval_s`, `max_concurrency`, `max_response_bytes` (decoded), `max_redirects`, `allow_private_hosts` (lexical check only), `trust_env`. **TLS verification is always on; there is no option to disable it.** Not suitable for untrusted URLs on a server (see ARCHITECTURE "Network safety").

## Config (`config.py`)
`AnalysisConfig(http: HttpConfig, scoring: ScoringConfig, only_categories: frozenset[Category] = ∅ (all), deadline_s: float = 30, lang: Literal["en", "ru"] = "en")`. `deadline_s` bounds the whole analysis (fetch, prefetch, rules; checked between rules) and raises `AnalysisTimeoutError`; it complements, not replaces, `timeout_s` and `max_requests`. `lang` selects the output language only; it never changes scores, statuses, ids, codes, params or metrics. CLI `--lang` overrides the config file's `lang`, which overrides the default.
All models are frozen and deeply immutable (`FrozenMap` for mappings); all floats must be finite (NaN/±Infinity rejected); `Rule.weight` must be a finite number > 0.
`ScoringConfig(status_points={PASS:1, WARN:.5, FAIL:0, SKIP:None, ERROR:None}, category_weights={} (default 1.0), grade_thresholds=(90,80,70,60))`.

## Scoring (`scoring.py`)
Category score = Σ(weight·points) / Σ(weight) × 100 over results whose points are not `None`; `None` if nothing scored. Overall = category-weighted mean of unrounded category scores. Rounded to 1 decimal. Grade from rounded score: A ≥90, B ≥80, C ≥70, D ≥60, else F. Result order never matters.

## Report (JSON, `schema_version: 2`)
```
{schema_version, tool, tool_version, generated_at (UTC ISO),
 page: {requested_url, final_url, status_code, content_type, size_bytes, transfer_bytes, headers_ms, total_ms, redirect_chain[]},
 score: {overall, grade, categories: [{category, score, grade, counts: {PASS,WARN,FAIL,SKIP,ERROR}}]},
 results: [RuleResult...] (sorted by rule_id; message/recommendation = Message), warnings: [Message]}
Message = {code, text, params{}}
```

## ReportGenerator (`reporting/base.py`)
```python
class ReportGenerator(Protocol):
    name: ClassVar[str]; file_extension: ClassVar[str]
    def render(self, report: Report, *, verbose: bool = False, locale: str = "en", width: int | None = None) -> str: ...   # pure
```
Register in `reporting/__init__.py::_GENERATORS`. Renderers localize messages, rule titles and labels via catalogs; machine identifiers (`schema_version`, `rule_id`, `category`, `code`, `params`, metric names, statuses) and numeric values remain language-neutral and identical across locales. JSON keeps Unicode unescaped (`ensure_ascii=False`) and the text renderer sanitizes ANSI/Rich markup and control characters while preserving printable Unicode. Output must be safe for any console unless it is written to a file by design. The text renderer accepts an optional terminal `width` (display cells, Unicode-aware); when set it wraps long lines preserving indentation and switches to a stacked category table if needed. `width=None` (used for files) does not wrap. JSON ignores `width` and its schema/content never depend on terminal width. The CLI applies Rich colours only to interactive TTY text output and disables them for `--no-color`, `NO_COLOR`, non-TTY output, and all exported files; exported files contain no ANSI escapes.

The `html` generator (`reporting/html_report.py`, extension `.html`) emits a standalone HTML5 document with embedded CSS and exactly one trusted, static inline script; no external assets or network calls. Every page-derived string (URLs, titles, messages, recommendations, metrics, evidence, warnings, attributes, SVG labels) is HTML-escaped; untrusted data never enters `<style>`, `<script>` or URL attributes, and the script performs no unsafe DOM/HTML writes or network I/O. All rule results (including PASS/SKIP) are always rendered, sorted deterministically; `verbose` only adds metrics/evidence; missing scores render the localized `report.not-available`; partial reports are supported. The script progressively enhances client-side status/category filters, case-insensitive search, reset and an `aria-live` visible-count counter; cards stay in the DOM and visible without JS, filtering never recalculates scores, and print CSS hides controls while showing all cards. Labels come from the `en`/`ru` catalogs; `width` is ignored.

## Errors (`errors.py`)
`WebGradeError` (`code`, `exit_code`) → `InvalidUrlError`(2), `AnalysisTimeoutError` (`deadline_exceeded`), `FetchError` → `FetchTimeoutError, TlsError, NetworkError, TooManyRedirectsError, UnsafeRedirectError, ResponseTooLargeError, UnsupportedContentError, RequestBudgetExceededError`; `RegistryError`, `ReportError`. `to_error_info(exc) -> ErrorInfo(code, message, exit_code)`; `pydantic.ValidationError` → `invalid_config` (2); anything else → `internal_error` (1).

## Public API (`api.py`)
`async analyze(url, config=None, *, registry=None, fetcher=None) -> Report`. A passed `registry` is always used, even if empty; omitted (`None`) means the built-in rules.

## CLI exit codes
0 success · 1 analysis/runtime error · 2 invalid usage or input · 130 interrupted. Findings (FAIL) do not change the exit code.
