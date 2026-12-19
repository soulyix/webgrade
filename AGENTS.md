# AGENTS.md — working rules for WebGrade

WebGrade: passive static analyzer of public web pages (CLI, Python 3.11+). Author: soulyix. MIT.

## Before you start
1. Read only the doc your task needs: new rule → `docs/RULES.md`; new/changed interface → `docs/CONTRACTS.md`; anything structural → `docs/ARCHITECTURE.md`; what to do next → `docs/TASKS.md`.
2. Do exactly one task from `docs/TASKS.md`; touch only the files it lists.

## Commands (run all before finishing)
```
pip install -e ".[dev]"
ruff check . && ruff format --check .
mypy
pytest
```
All four must pass. Never claim a check you did not run.

## Hard rules
- **Layering is enforced** by `tests/test_architecture.py`. Core (`models`, `config`, `scoring`, `engine`, `context`, `source`, `rules`, `reporting`) never imports `cli`, `rich`, `typer`, or `httpx`. `httpx` lives only in `http_fetcher.py`; `typer`/`rich` only in `cli.py`; `bs4` only in `context.py` and `rules/`.
- **Rules are network-free, stateless, independent.** A rule imports only `models`, `context`, `rules.base`. No rule imports another rule. Need extra data from the site? Add a `ResourceKind` and declare `required_resources` (engine prefetches).
- Rules return a `Finding`; never set rule id/category/weight on results manually, never return `ERROR` yourself.
- No global mutable state, no `global`, no import-time registration. Registries are instances.
- Absolute imports only. Fully typed (`mypy --strict`). Pydantic models are frozen; use tuples, not lists, in contracts.
- Scoring must stay deterministic: no randomness, no clock, no dict-order dependence.
- Passive analysis only: GET requests, respect the request budget in `HttpConfig` and the overall `AnalysisConfig.deadline_s`. Do not add crawling or active probing.
- **TLS certificate verification is mandatory.** Never add a flag, option or config field that disables it.
- **Messages are localizable contracts.** Rules build every message and recommendation with `Message.of("<rule-id>.<slug>", "template with {params}", name=value)`: code and template are string literals (no f-strings), the code starts with the rule id, placeholders match the keyword params exactly, one code = one template. Never put numbers or page data into the template by string formatting.
- **Immutability.** Contracts and configs are frozen; use `tuple`/`frozenset`/`FrozenMap`, never plain `dict`/`list` fields. Floats must be finite (`allow_inf_nan=False` is inherited from `FrozenModel`).
- Pass optional objects with `is None` checks, never `x or default` (an empty `RuleRegistry` is falsy but valid).
- **Not for servers.** The bundled `HttpFetcher`/URL checks are for a local CLI user. Do not expose them to untrusted URLs (see "Network safety" in `docs/ARCHITECTURE.md`).
- Changing a contract (`models.py`, `Rule`, `Fetcher`, `ReportGenerator`, `Report` JSON shape) requires updating `docs/CONTRACTS.md` in the same change; bump `Report.schema_version` for breaking JSON changes.
- New dependency only if the task needs it; add it to `pyproject.toml` with a lower bound and say why in the task summary.
- Keep code minimal; no speculative abstractions; no new files beyond the task.
- Default message text is English; translations come from catalogs in a later task (see `docs/TASKS.md`).

## Definition of done
Tests for new behavior added (unit, isolated, no real internet — use `tests/helpers.py`: `make_ctx`, `make_page`, `FakeFetcher`, `local_site` fixture), the four commands pass, docs updated if a contract changed, task entry removed or marked done in `docs/TASKS.md`.
