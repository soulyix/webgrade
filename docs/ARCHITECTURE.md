# Architecture

## Data flow
```
cli.py ──► api.analyze(url, config)
              │
              ▼
        engine.AnalysisEngine.analyze
   normalize_url ─► Fetcher.fetch (page) ─► prefetch required resources
        │                                         │
        ▼                                         ▼
   AnalysisContext (html decoded + parsed once, shared by all rules)
        │
        ▼
   RuleRegistry.select ─► Rule.evaluate(ctx) -> Finding   (sync, no I/O, crash => ERROR result)
        │
        ▼
   ScoringEngine.score(results) ─► ScoreCard ─► Report ─► ReportGenerator.render ─► stdout/file
```

## Layers (arrow = may import)
```
errors, models, source           (leaf contracts, no webgrade imports)
url ► errors                     config ► models
context ► models, source         scoring ► models, config
rules.base ► models, context     rules.registry ► rules.base, models, errors
rules.<category>.* ► models, context, rules.base
engine ► config, context, models, scoring, source, url, rules.base/registry
http_fetcher ► config, errors, source, url          (only module using httpx)
reporting.* ► models, errors, locales                 (pure: Report -> str)
api ► engine, http_fetcher, rules.builtin, config    (public facade)
cli ► api, reporting, config, models, errors, locales (only module using typer/rich)
```
Enforced by `tests/test_architecture.py`.

## Modules
| Module | Responsibility |
|---|---|
| `errors.py` | `WebGradeError` hierarchy, `ExitCode`, `to_error_info()` — the single exception→message/exit-code mapping |
| `models.py` | Pydantic contracts: `Status`, `Category`, `ResourceKind`, `Message`, `Metric`, `Finding`, `RuleResult`, `CategoryScore`, `ScoreCard`, `PageInfo`, `Report`; `FrozenMap` (immutable mapping) |
| `config.py` | `HttpConfig`, `ScoringConfig`, `AnalysisConfig` (deeply immutable, finite numbers only, `deadline_s`) |
| `url.py` | `normalize_url`, `join_url`, `origin`; rejects non-http(s), credentials, private hosts (unless allowed) |
| `source.py` | `FetchResult` (internal dataclass: split timings, encoding detection) and the `Fetcher` protocol |
| `http_fetcher.py` | `HttpFetcher`: GET, mandatory TLS verification, per-request timeout, size cap on decoded body, manual redirects with per-hop lexical validation, pacing, concurrency limit, request budget, `headers_ms`/`total_ms` timings |
| `context.py` | `AnalysisContext`: `html`, `soup` (lazy, once), headers, prefetched resources |
| `rules/base.py` | `Rule` ABC, `evidence_sample` |
| `rules/registry.py` | `RuleRegistry`: validates ids/categories/weights, rejects duplicates, `select(categories)` |
| `rules/<category>/` | Rule modules + `RULES` tuple per package (`seo`, `accessibility`, `performance`, `security`, `best_practices`) |
| `rules/builtin.py` | `build_default_registry()` — explicit list of all 41 built-in rules |
| `scoring.py` | `ScoringEngine`: weighted, deterministic category/overall scores and grades |
| `engine.py` | `AnalysisEngine`: orchestration, overall deadline, rule isolation, message-code check, resource prefetch, `Report` assembly |
| `reporting/` | `ReportGenerator` protocol, `json`, `text`, `html` generators, format table, `write_report` |
| `api.py` | `analyze()` — entry point for CLI, future REST/GUI |
| `cli.py` | Typer app: argument parsing, logging, error display, exit codes |

## Key decisions
- **One fetch, one parse.** `AnalysisContext` caches decoded HTML and the soup; rules never fetch. Extra same-origin files (robots.txt, sitemap.xml) are declared via `Rule.required_resources` and prefetched by the engine through the same limited fetcher.
- **Rules are sync.** They are pure CPU on an in-memory document; the engine runs them in id order.
- **Fault isolation.** Any exception, wrong return type or message code outside the rule's namespace becomes an `ERROR` result; analysis continues.
- **Overall deadline.** `AnalysisConfig.deadline_s` bounds fetching, prefetching and rules via `asyncio.timeout_at`; it is checked between rules (a running sync rule cannot be interrupted) and raises `AnalysisTimeoutError`. Per-request network timeouts and the request budget still apply.
- **Localization contract.** Every user-facing string in a result is a `Message(code, text, params)`; `text` is the default English rendering produced from the template, so reports work without catalogs. Catalogs (`en`/`ru`) also localize rule titles, category names, report labels and CLI text; raw `Report` models stay language-neutral and rendering localizes copies.
- **Timings.** `headers_ms` = client-side time until response headers arrive (includes DNS/connect/TLS, excludes pacing waits); `total_ms` = until the body is fully read. `headers_ms` is an approximation, not an exact TTFB, and must not be labelled as one.
- **Encoding.** `FetchResult.text` decodes using: BOM, then HTTP `charset`, then `<meta charset>`/`http-equiv` in the first 4 KiB, then UTF-8 (invalid bytes replaced).
- **Scoring.** `PASS=1, WARN=0.5, FAIL=0`; `SKIP`/`ERROR` are excluded from the score but counted. Configurable via `ScoringConfig.status_points` (`None` = excluded).
- **Immutability.** Configs and contracts are frozen, including nested mappings (`FrozenMap`); numbers must be finite.
- **No global state.** Registries, fetchers, engines are instances; format table is an immutable mapping.

## Network safety (read before reuse)
The bundled `HttpFetcher` + `url.normalize_url` are designed for **a local CLI user analyzing URLs they chose**. They are **not** an SSRF defence and **must not** be used as-is by a service that fetches untrusted URLs.
- TLS certificates are always verified (no switch).
- Private-address rejection is **lexical and best-effort**: literal non-public IPs, `localhost`, `*.localhost/.local/.internal/.lan/.home.arpa`, single-label and numeric-TLD hosts, `http(s)` only, no credentials; repeated for each redirect hop.
- **Not covered:** DNS resolution (a public name resolving to a private/loopback/link-local/metadata IP is accepted); DNS rebinding and check-to-connect races; the address actually connected to (no IP pinning); proxies from `HTTP(S)_PROXY` (`trust_env=True`) which resolve and connect on the client's behalf; unusual IP notations an OS resolver may accept; IPv6 transition/translation forms beyond what `ipaddress.is_global` flags.
- Limits (timeouts, size cap, request budget, deadline) bound resource use but do not make fetching safe.
- Making it server-safe is a separate task (TASKS #14): validate the connected peer address at connect time (custom transport/resolver), disable env proxies or use an egress proxy, then add auth and rate limiting.

## Static-analysis scope

WebGrade performs passive, client-side static analysis of a single page chosen by the local user:

- GET requests only; the HTML is fetched once, parsed once, and **JavaScript is never executed**. DOM built after load, inline event handlers, and `postMessage` channels are outside the analysis.
- The `security` category reviews the **observed HTTP security headers only**. A high score means headers are well configured; it does not prove the site is free of application-level vulnerabilities, and a missing header does not by itself mean an exploit exists.
- **One URL per run**: no crawling, link following, or active probing. Findings cover the fetched document plus same-origin auxiliary resources a rule explicitly declares (`robots.txt`, `sitemap.xml`, `favicon.ico`).
- Reports and terminal output never contain raw exception text: rule crashes surface only the exception type, and verbose errors omit tracebacks, so URLs, tokens, and page data cannot leak into reports or logs.

Private-address protection stays lexical and best-effort: literal private/loopback hosts, `localhost`, and `*.localhost/.local/.internal/.lan/.home.arpa` names are rejected unless `--allow-private-hosts` is set, and the check is repeated for every redirect hop. **DNS resolution, DNS rebinding, the connected peer address, and env proxies are not validated**, so the bundled client is not for untrusted URLs on a server.

## Extension points
- **New rule:** `docs/RULES.md`.
- **New report format:** class implementing `ReportGenerator`, add to `_GENERATORS` in `reporting/__init__.py`.
- **Browser engine:** implement `Fetcher` (returns `FetchResult` with rendered DOM as `body`); pass via `analyze(..., fetcher=...)`. Core unchanged.
- **REST API / Desktop GUI:** call `api.analyze()` (async) and `errors.to_error_info()`; serialize `Report` directly; new `HttpFetcher` per analysis (budget and pacing are per instance). A GUI for the local user is fine with the current client; a REST service for untrusted URLs requires TASKS #14 first.
- **Different scoring:** pass `ScoringConfig` or a custom `ScoringEngine` to `AnalysisEngine`.
