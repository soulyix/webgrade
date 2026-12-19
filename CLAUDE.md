# CLAUDE.md

Follow `AGENTS.md` (rules, commands, definition of done). Quick map:

- Add a rule → `docs/RULES.md` (one new file in `src/webgrade/rules/<category>/`, one line in that package's `RULES`, one test).
- Interfaces/models → `docs/CONTRACTS.md`. Module roles → `docs/ARCHITECTURE.md`. Next work → `docs/TASKS.md`.
- Verify with: `ruff check . && ruff format --check . && mypy && pytest`.
- Never add network calls to rules, never import `httpx`/`typer`/`rich` outside `http_fetcher.py`/`cli.py`; `tests/test_architecture.py` will fail.
- Do one task at a time; don't refactor the core unless the task says so.
- Messages: `Message.of("<rule-id>.<slug>", "literal template {param}", param=value)` only; TLS verification can never be disabled; the HTTP client is not for untrusted URLs on a server.
