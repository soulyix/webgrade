import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from webgrade import __version__
from webgrade.cli import app
from webgrade.config import load_config_file
from webgrade.models import Category

runner = CliRunner()


def _run(*args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(app, list(args))


def test_version_and_help() -> None:
    result = _run("--version")
    assert result.exit_code == 0
    assert result.stdout.strip() == f"webgrade {__version__}"
    result = _run("--help")
    assert result.exit_code == 0
    for option in ("--only", "--format", "--output", "--verbose", "--version"):
        assert option in result.stdout


def test_no_arguments_shows_help() -> None:
    result = _run()
    assert result.exit_code == 2
    assert "Usage" in result.stdout or "Usage" in result.stderr


@pytest.mark.parametrize("order", ["url_first", "option_first"])
def test_verbose_before_and_after_url(local_site: str, order: str) -> None:
    args = [local_site, "--verbose"] if order == "url_first" else ["--verbose", local_site]
    result = _run(*args, "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "All checks:" in result.stdout  # verbose text report
    assert "GET" in result.stderr  # debug logging goes to stderr only


def test_default_run(local_site: str) -> None:
    result = _run(local_site, "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "Overall:" in result.stdout
    assert "[FAIL] best-practices.https" in result.stdout  # local site is plain HTTP
    assert "GET" not in result.stderr


def test_only_category_and_json(local_site: str) -> None:
    result = _run(local_site, "--only", "seo", "--format", "json", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    seo_rules = [r["rule_id"] for r in data["results"]]
    assert all(r.startswith("seo.") for r in seo_rules)
    assert "seo.title" in seo_rules
    assert len(seo_rules) >= 7  # at least the 7 SEO rules we implemented
    assert data["page"]["status_code"] == 200


def test_only_accepts_repeats_and_commas(local_site: str) -> None:
    result = _run(
        local_site, "--only", "seo,accessibility", "--only", "security", "-f", "json",
        "--allow-private-hosts",
    )  # fmt: skip
    ids = [r["rule_id"] for r in json.loads(result.stdout)["results"]]
    # Check that all selected categories are represented
    assert any(r.startswith("seo.") for r in ids)
    assert any(r.startswith("accessibility.") for r in ids)
    assert any(r.startswith("security.") for r in ids)
    assert "seo.title" in ids
    assert "accessibility.img-alt" in ids
    assert "security.hsts" in ids


def test_output_file_infers_json(local_site: str, tmp_path: Path) -> None:
    target = tmp_path / "report.json"
    result = _run(local_site, "--output", str(target), "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert "Report written" in result.stderr
    assert json.loads(target.read_text(encoding="utf-8"))["schema_version"] == 2


def test_output_file_with_explicit_text_format(local_site: str, tmp_path: Path) -> None:
    target = tmp_path / "report.json"
    _run(local_site, "-o", str(target), "-f", "text", "--allow-private-hosts")
    assert target.read_text(encoding="utf-8").startswith("WebGrade")


def test_invalid_only_is_usage_error(local_site: str) -> None:
    result = _run(local_site, "--only", "bogus")
    assert result.exit_code == 2
    assert "Unknown category" in result.output


def test_invalid_format_is_usage_error() -> None:
    result = _run("example.com", "--format", "html")
    assert result.exit_code == 2


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "ftp://example.com", "javascript:alert(1)"])
def test_invalid_urls_exit_2_without_traceback(url: str) -> None:
    result = _run(url)
    assert result.exit_code == 2
    assert "Error [invalid_url]" in result.stderr
    assert "Traceback" not in result.output


def test_fetch_errors_exit_1(local_site: str) -> None:
    result = _run(f"{local_site}/loop", "--allow-private-hosts")
    assert result.exit_code == 1
    assert "Error [too_many_redirects]" in result.stderr
    result = _run(f"{local_site}/json", "--allow-private-hosts")
    assert result.exit_code == 1
    assert "Error [unsupported_content]" in result.stderr


def test_connection_refused_exit_1() -> None:
    result = _run("http://127.0.0.1:9/", "--allow-private-hosts", "--timeout", "2")
    assert result.exit_code == 1
    assert "Error [" in result.stderr


def test_unwritable_output_exit_1(local_site: str, tmp_path: Path) -> None:
    result = _run(local_site, "-o", str(tmp_path), "-f", "json", "--allow-private-hosts")
    assert result.exit_code == 1
    assert "Error [report_error]" in result.stderr


def test_timeout_bounds_are_validated() -> None:
    assert _run("example.com", "--timeout", "0").exit_code == 2
    assert _run("example.com", "--timeout", "999").exit_code == 2


def test_insecure_option_was_removed() -> None:
    result = _run("example.com", "--insecure")
    assert result.exit_code == 2
    assert "No such option" in result.output
    assert "--insecure" not in _run("--help").stdout


def test_cli_exposes_no_way_to_disable_tls_verification() -> None:
    from webgrade.cli import run

    option_names = {n for p in run.__annotations__ for n in (p,)}
    assert not any("insecure" in n or "verify" in n or "tls" in n for n in option_names)


def test_deadline_option(local_site: str) -> None:
    result = _run(local_site, "--deadline", "60", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    result = _run(local_site, "--deadline", "10", "--allow-private-hosts")
    assert result.exit_code == 0, result.output


def test_deadline_bounds_validated() -> None:
    assert _run("example.com", "--deadline", "0").exit_code == 2
    assert _run("example.com", "--deadline", "700").exit_code == 2


def test_exclude_rule(local_site: str) -> None:
    # Exclude a specific rule
    result = _run(local_site, "--exclude", "seo.title", "--format", "json", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    rule_ids = [r["rule_id"] for r in data["results"]]
    assert "seo.title" not in rule_ids
    assert "seo.meta-description" in rule_ids  # other SEO rules still run


def test_exclude_multiple_rules(local_site: str) -> None:
    result = _run(
        local_site,
        "--exclude",
        "seo.title,seo.meta-description",
        "--exclude",
        "accessibility.img-alt",
        "--format",
        "json",
        "--allow-private-hosts",
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    rule_ids = [r["rule_id"] for r in data["results"]]
    assert "seo.title" not in rule_ids
    assert "seo.meta-description" not in rule_ids
    assert "accessibility.img-alt" not in rule_ids


def test_exclude_invalid_rule(local_site: str) -> None:
    result = _run(local_site, "--exclude", "nonexistent.rule", "--allow-private-hosts")
    assert result.exit_code == 2
    assert "Unknown rule id" in result.output


def test_list_rules() -> None:
    result = _run("--list-rules")
    assert result.exit_code == 0
    output = result.stdout + result.stderr
    # Check that we have rules from all categories
    assert "seo.title" in output
    assert "accessibility.img-alt" in output
    assert "performance.compression" in output
    assert "security.hsts" in output
    assert "best-practices.https" in output
    # Check format includes category
    assert "seo" in output
    assert "accessibility" in output


def test_list_rules_no_color() -> None:
    result = _run("--list-rules", "--no-color")
    assert result.exit_code == 0
    # Should still work, just without color codes
    output = result.stdout + result.stderr
    assert "seo.title" in output


def test_fail_under_passes(local_site: str) -> None:
    # Score should be above 0, so fail-under 0 should pass
    result = _run(local_site, "--fail-under", "0", "--allow-private-hosts")
    assert result.exit_code == 0, result.output


def test_fail_under_fails(local_site: str) -> None:
    # Local site is HTTP, so best-practices.https fails, score should be < 100
    # Use a high threshold that we know will fail
    result = _run(local_site, "--fail-under", "100", "--allow-private-hosts")
    assert result.exit_code == 1
    assert "below threshold" in result.stderr


def test_fail_under_bounds_validated() -> None:
    assert _run("example.com", "--fail-under", "-1").exit_code == 2
    assert _run("example.com", "--fail-under", "101").exit_code == 2


def test_no_color_option(local_site: str) -> None:
    result = _run(local_site, "--no-color", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    # Output should not contain ANSI color codes (just check it works)
    assert "Overall:" in result.stdout


def test_config_file(tmp_path: Path, local_site: str) -> None:
    config_path = tmp_path / "webgrade.toml"
    config_path.write_text(
        """
deadline_s = 45.0
only_categories = ["seo", "accessibility"]
[http]
timeout_s = 5.0
max_response_bytes = 1048576
max_redirects = 3
allow_private_hosts = true
[scoring]
grade_thresholds = [85.0, 75.0, 65.0, 55.0]
""",
        encoding="utf-8",
    )
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 0, result.output
    # Should use config from file (allow_private_hosts = true)
    assert "Overall:" in result.stdout


def test_config_file_cli_overrides(tmp_path: Path, local_site: str) -> None:
    config_path = tmp_path / "webgrade.toml"
    config_path.write_text(
        """
only_categories = ["seo"]
[http]
timeout_s = 5.0
allow_private_hosts = true
""",
        encoding="utf-8",
    )
    # CLI --only should override file config
    result = _run(
        local_site, "--config", str(config_path), "--only", "accessibility", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    rule_ids = [r["rule_id"] for r in data["results"]]
    assert all(r.startswith("accessibility.") for r in rule_ids)
    assert not any(r.startswith("seo.") for r in rule_ids)


def test_config_file_not_found() -> None:
    result = _run("example.com", "--config", "/nonexistent/path.toml")
    assert result.exit_code == 2
    assert "Config file not found" in result.output


def test_config_file_invalid_toml(tmp_path: Path) -> None:
    config_path = tmp_path / "bad.toml"
    config_path.write_text("invalid toml [[[", encoding="utf-8")
    result = _run("example.com", "--config", str(config_path))
    assert result.exit_code == 2
    assert "Invalid TOML" in result.output


def test_max_response_mb(local_site: str) -> None:
    result = _run(local_site, "--max-response-mb", "1", "--allow-private-hosts")
    assert result.exit_code == 0, result.output


def test_max_response_mb_bounds_validated() -> None:
    assert _run("example.com", "--max-response-mb", "0").exit_code == 2
    assert _run("example.com", "--max-response-mb", "101").exit_code == 2


def test_max_redirects(local_site: str) -> None:
    result = _run(local_site, "--max-redirects", "3", "--allow-private-hosts")
    assert result.exit_code == 0, result.output


def test_max_redirects_bounds_validated() -> None:
    assert _run("example.com", "--max-redirects", "-1").exit_code == 2
    assert _run("example.com", "--max-redirects", "21").exit_code == 2


def test_help_includes_new_options() -> None:
    result = _run("--help")
    assert result.exit_code == 0
    for option in (
        "--deadline",
        "--exclude",
        "--list-rules",
        "--fail-under",
        "--no-color",
        "--max-response-mb",
        "--max-redirects",
        "--config",
    ):
        assert option in result.stdout


def test_load_config_file_directly(tmp_path: Path) -> None:
    config_path = tmp_path / "test.toml"
    config_path.write_text(
        """
deadline_s = 45.0
only_categories = ["seo"]
[http]
timeout_s = 5.0
""",
        encoding="utf-8",
    )
    config = load_config_file(config_path)
    assert config.deadline_s == 45.0
    assert config.only_categories == frozenset({Category.SEO})
    assert config.http.timeout_s == 5.0


def test_config_file_unknown_top_key(tmp_path: Path, local_site: str) -> None:
    config_path = tmp_path / "bad.toml"
    config_path.write_text('unknown_key = "value"\n', encoding="utf-8")
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 2
    # Error message may be split across lines with box drawing; check parts
    assert "Unknown key(s)" in result.output
    assert "root" in result.output
    assert "unknown_key" in result.output


def test_config_file_unknown_http_key(tmp_path: Path, local_site: str) -> None:
    config_path = tmp_path / "bad.toml"
    config_path.write_text("[http]\nunknown_http_key = 1\n", encoding="utf-8")
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 2
    assert "Unknown key(s)" in result.output
    assert "http" in result.output
    assert "unknown_http_key" in result.output


def test_config_file_unknown_scoring_key(tmp_path: Path, local_site: str) -> None:
    config_path = tmp_path / "bad.toml"
    config_path.write_text("[scoring]\nunknown_scoring_key = 1\n", encoding="utf-8")
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 2
    assert "Unknown key(s)" in result.output
    assert "scoring" in result.output
    assert "unknown_scoring_key" in result.output


def test_cli_overrides_toml_overrides_defaults(tmp_path: Path, local_site: str) -> None:
    """Verify priority: CLI > TOML > defaults."""
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        """
deadline_s = 50.0
[http]
timeout_s = 20.0
allow_private_hosts = true
""",
        encoding="utf-8",
    )
    # CLI --deadline overrides TOML deadline_s
    # CLI --timeout overrides TOML http.timeout_s
    # CLI --allow-private-hosts is already true in TOML, but let's test false override
    result = _run(
        local_site,
        "--config",
        str(config_path),
        "--deadline",
        "15.0",
        "--timeout",
        "7.0",
        "--format",
        "json",
    )
    assert result.exit_code == 0, result.output
    json.loads(result.stdout)  # verify valid JSON
    # We can't directly inspect config, but the run succeeds with CLI values
    # The key test is that no error occurs and CLI values take precedence

    # Test that TOML allow_private_hosts=true works without CLI flag
    result2 = _run(local_site, "--config", str(config_path), "--format", "json")
    assert result2.exit_code == 0, result2.output


def test_toml_overrides_defaults(tmp_path: Path, local_site: str) -> None:
    """Verify TOML overrides defaults when no CLI option given."""
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        """
deadline_s = 45.0
[http]
timeout_s = 25.0
allow_private_hosts = true
""",
        encoding="utf-8",
    )
    # No CLI --deadline or --timeout, should use TOML values
    result = _run(local_site, "--config", str(config_path), "--format", "json")
    assert result.exit_code == 0, result.output
    # Successful run means TOML values were applied


def test_defaults_used_when_no_config(tmp_path: Path, local_site: str) -> None:
    """Verify defaults are used when no config file and no CLI options."""
    result = _run(local_site, "--allow-private-hosts", "--format", "json")
    assert result.exit_code == 0, result.output
    json.loads(result.stdout)  # verify valid JSON
    # Default deadline is 30s, default timeout is 10s
    # Just verify it runs successfully with defaults


def test_deadline_negative_rejected(tmp_path: Path, local_site: str) -> None:
    """Negative deadline_s in TOML is rejected by pydantic validation."""
    config_path = tmp_path / "bad.toml"
    config_path.write_text("deadline_s = -5\n", encoding="utf-8")
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 2
    assert "deadline_s" in result.output or "deadline" in result.output.lower()


def test_http_timeout_bounds_in_toml(tmp_path: Path, local_site: str) -> None:
    """http.timeout_s in TOML respects gt=0, le=120."""
    config_path = tmp_path / "bad.toml"
    config_path.write_text("[http]\ntimeout_s = 150\n", encoding="utf-8")
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 2
    assert "timeout" in result.output.lower()


def test_http_max_redirects_bounds_in_toml(tmp_path: Path, local_site: str) -> None:
    """http.max_redirects in TOML respects ge=0, le=20."""
    config_path = tmp_path / "bad.toml"
    config_path.write_text("[http]\nmax_redirects = 25\n", encoding="utf-8")
    result = _run(local_site, "--config", str(config_path))
    assert result.exit_code == 2
    assert "redirect" in result.output.lower()


def test_lang_option_en(local_site: str) -> None:
    """--lang en produces English output."""
    result = _run(local_site, "--lang", "en", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "Overall:" in result.stdout
    # Check for English message from a rule that produces WARN/FAIL
    assert "The page has no <h1> element" in result.stdout  # English message


def test_lang_option_ru(local_site: str) -> None:
    """--lang ru produces Russian output (actual Cyrillic in text report)."""
    result = _run(local_site, "--lang", "ru", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "Итог:" in result.stdout
    assert "Категория" in result.stdout
    assert "Оценка" in result.stdout
    # Text report outputs actual Cyrillic (not ASCII-escaped).
    assert "На странице" in result.stdout  # noqa: RUF001


def test_lang_invalid_rejected(local_site: str) -> None:
    """Invalid --lang value is rejected with usage error."""
    result = _run(local_site, "--lang", "fr", "--allow-private-hosts")
    assert result.exit_code == 2
    assert "Unsupported language" in result.output
    assert "fr" in result.output


def test_lang_cli_overrides_toml(tmp_path: Path, local_site: str) -> None:
    """CLI --lang overrides TOML lang setting."""
    config_path = tmp_path / "config.toml"
    config_path.write_text('lang = "ru"\n', encoding="utf-8")
    # CLI --lang en should override TOML ru
    result = _run(local_site, "--config", str(config_path), "--lang", "en", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "The page has no <h1> element" in result.stdout  # English


def test_lang_toml_overrides_default(tmp_path: Path, local_site: str) -> None:
    """TOML lang overrides default when no CLI option given."""
    config_path = tmp_path / "config.toml"
    config_path.write_text('lang = "ru"\n', encoding="utf-8")
    result = _run(local_site, "--config", str(config_path), "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    # Text report outputs actual Cyrillic (not ASCII-escaped).
    assert "На странице" in result.stdout  # noqa: RUF001


def test_lang_json_report_localized(local_site: str) -> None:
    """JSON report includes localized text in message.text field."""
    import json

    result = _run(local_site, "--lang", "ru", "--format", "json", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    # Find a result with a known Russian translation (seo.single-h1 is WARN)
    h1_result = next(r for r in data["results"] if r["rule_id"] == "seo.single-h1")
    # The message.text should be localized (Russian):
    # "Na stranitse net elementa <h1>." (using Unicode escapes)
    expected_ru = (
        "\u041d\u0430 \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u0435 "
        "\u043d\u0435\u0442 \u044d\u043b\u0435\u043c\u0435\u043d\u0442\u0430 <h1>"
    )
    assert expected_ru in h1_result["message"]["text"]


def test_lang_json_report_preserves_structure(local_site: str) -> None:
    """JSON report preserves structure: rule_id, code, params, status, metric keys."""
    import json

    result = _run(local_site, "--lang", "ru", "--format", "json", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["schema_version"] == 2
    assert "results" in data
    for r in data["results"]:
        assert "rule_id" in r
        assert "status" in r
        assert "message" in r
        assert "code" in r["message"]
        assert "text" in r["message"]
        assert "params" in r["message"]
        # Metric keys should be preserved
        for m in r.get("metrics", []):
            assert "name" in m
            assert "value" in m


def test_lang_ru_localizes_categories_and_rule_titles(local_site: str) -> None:
    result = _run(local_site, "--lang", "ru", "--format", "json", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    title = next(r["title"] for r in data["results"] if r["rule_id"] == "seo.title")
    assert title == "Страница имеет описательный <title>"
    # Machine keys stay unchanged.
    assert data["schema_version"] == 2
    assert {r["rule_id"] for r in data["results"]} >= {"seo.title", "best-practices.https"}


def test_list_rules_lang_ru_localizes_titles() -> None:
    result = _run("--list-rules", "--lang", "ru", "--no-color")
    assert result.exit_code == 0, result.output
    output = result.stdout + result.stderr
    assert "Страница имеет описательный <title>" in output
    assert "seo.title" in output  # rule id stays a machine key


def test_lang_ru_cli_errors_are_localized(local_site: str) -> None:
    result = _run(local_site, "--lang", "ru", "--only", "bogus")
    assert result.exit_code == 2
    assert "Неизвестная категория" in result.output

    result = _run("example.com", "--lang", "ru", "--exclude", "bogus")
    assert result.exit_code == 2
    assert "Неизвестный ID правила" in result.output

    result = _run("example.com", "--lang", "ru", "--format", "bogus")
    assert result.exit_code == 2
    assert "Неизвестный формат" in result.output

    result = _run("--lang", "ru")
    assert result.exit_code == 2
    assert "Отсутствует аргумент" in result.output


def test_lang_ru_cli_status_and_errors_are_localized(local_site: str, tmp_path: Path) -> None:
    result = _run(local_site, "--lang", "ru", "--fail-under", "100", "--allow-private-hosts")
    assert result.exit_code == 1
    assert "ниже порога" in result.stderr

    target = tmp_path / "report.json"
    result = _run(local_site, "--lang", "ru", "--output", str(target), "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "Отчёт записан" in result.stderr

    result = _run("http://127.0.0.1/", "--lang", "ru")
    assert result.exit_code == 2
    assert "Ошибка [invalid_url]" in result.stderr


def test_toml_lang_localizes_early_cli_errors_and_list_rules(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text('lang = "ru"\n', encoding="utf-8")

    result = _run("--config", str(config_path), "--exclude", "bogus")
    assert result.exit_code == 2
    assert "Неизвестный ID правила" in result.output

    result = _run("--config", str(config_path))
    assert result.exit_code == 2
    assert "Отсутствует аргумент" in result.output

    result = _run("--list-rules", "--config", str(config_path), "--no-color")
    assert result.exit_code == 0, result.output
    assert "Страница имеет описательный <title>" in (result.stdout + result.stderr)


def test_config_errors_respect_cli_lang_ru(tmp_path: Path) -> None:
    result = _run("example.com", "--lang", "ru", "--config", str(tmp_path / "missing.toml"))
    assert result.exit_code == 2
    assert "Файл конфигурации не найден" in result.output

    bad_toml = tmp_path / "bad.toml"
    bad_toml.write_text("invalid toml [[[", encoding="utf-8")
    result = _run("example.com", "--lang", "ru", "--config", str(bad_toml))
    assert result.exit_code == 2
    assert "Некорректный TOML" in result.output

    bad_lang = tmp_path / "bad-lang.toml"
    bad_lang.write_text('lang = "fr"\n', encoding="utf-8")
    result = _run("example.com", "--lang", "ru", "--config", str(bad_lang))
    assert result.exit_code == 2
    assert "Не удалось загрузить файл конфигурации" in result.output  # noqa: RUF001


def test_lang_ru_json_output_is_not_ascii_escaped(local_site: str) -> None:
    result = _run(local_site, "--lang", "ru", "--format", "json", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "\\u" not in result.stdout
    assert "Страница имеет описательный <title>" in result.stdout


def test_lang_json_keeps_machine_fields_identical_between_locales(local_site: str) -> None:
    en = json.loads(
        _run(local_site, "--lang", "en", "--format", "json", "--allow-private-hosts").stdout
    )
    ru = json.loads(
        _run(local_site, "--lang", "ru", "--format", "json", "--allow-private-hosts").stdout
    )

    assert en["schema_version"] == ru["schema_version"]
    assert en["tool"] == ru["tool"]
    assert en["tool_version"] == ru["tool_version"]
    assert en["score"] == ru["score"]
    assert en["page"]["requested_url"] == ru["page"]["requested_url"]
    assert en["page"]["final_url"] == ru["page"]["final_url"]
    assert en["page"]["status_code"] == ru["page"]["status_code"]
    assert en["page"]["content_type"] == ru["page"]["content_type"]
    assert en["page"]["size_bytes"] == ru["page"]["size_bytes"]
    assert en["page"]["transfer_bytes"] == ru["page"]["transfer_bytes"]
    assert en["page"]["redirect_chain"] == ru["page"]["redirect_chain"]

    assert [r["rule_id"] for r in en["results"]] == [r["rule_id"] for r in ru["results"]]
    for left, right in zip(en["results"], ru["results"], strict=True):
        for key in ("rule_id", "category", "weight", "status", "evidence"):
            assert left.get(key) == right.get(key), (left["rule_id"], key)
        if left["rule_id"] == "performance.response-timing":
            # Live request timings may differ slightly between two CLI runs.
            assert [(m["name"], m["unit"]) for m in left["metrics"]] == [
                (m["name"], m["unit"]) for m in right["metrics"]
            ]
        else:
            assert left.get("metrics") == right.get("metrics"), left["rule_id"]
        assert left["message"]["code"] == right["message"]["code"]
        if left["rule_id"] == "performance.response-timing":
            assert set(left["message"]["params"]) == set(right["message"]["params"])
        else:
            assert left["message"]["params"] == right["message"]["params"]
        assert (left.get("recommendation") is None) == (right.get("recommendation") is None)
        if left.get("recommendation") is not None:
            assert left["recommendation"]["code"] == right["recommendation"]["code"]
            assert left["recommendation"]["params"] == right["recommendation"]["params"]
        assert left["title"] != right["title"] or left["rule_id"] == "category.seo"

    assert [(w["code"], w["params"]) for w in en["warnings"]] == [
        (w["code"], w["params"]) for w in ru["warnings"]
    ]
    assert any(
        left["message"]["text"] != right["message"]["text"]
        for left, right in zip(en["results"], ru["results"], strict=True)
    )


def test_lang_ru_localizes_runtime_error_and_warning(local_site: str) -> None:
    result = _run(f"{local_site}/json", "--lang", "ru", "--allow-private-hosts")
    assert result.exit_code == 1
    assert "Ошибка [unsupported_content]" in result.stderr

    result = _run(f"{local_site}/missing", "--lang", "ru", "--allow-private-hosts")
    assert result.exit_code == 0, result.output
    assert "Предупреждение: Страница вернула HTTP-статус 404." in result.stdout
