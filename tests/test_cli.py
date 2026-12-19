import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from webgrade import __version__
from webgrade.cli import app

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
    assert "Usage" in _run().stdout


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
