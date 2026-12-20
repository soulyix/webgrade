"""Command-line interface. A thin adapter over ``webgrade.api``; contains no analysis logic."""

import asyncio
import logging
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.logging import RichHandler
from rich.text import Text

from webgrade import __version__
from webgrade.api import analyze
from webgrade.config import AnalysisConfig, HttpConfig, load_config_file
from webgrade.errors import ExitCode, WebGradeError, to_error_info
from webgrade.locales import DEFAULT_LOCALE, SUPPORTED_LOCALES, load_catalog, render_text
from webgrade.models import Category
from webgrade.reporting import (
    available_formats,
    generator_for_extension,
    get_generator,
    write_report,
)
from webgrade.rules.builtin import build_default_registry
from webgrade.rules.registry import RuleRegistry

app = typer.Typer(
    name="webgrade",
    add_completion=False,
    help=(
        "Passive static analysis of a public web page: SEO, accessibility, performance, "
        "security headers and best practices.\n\n"
        "Exit codes: 0 success, 1 analysis error, 2 invalid usage or input, 130 interrupted."
    ),
)

_LANG_HELP = f"Report language: {', '.join(sorted(SUPPORTED_LOCALES))}. Default: en."


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"webgrade {__version__}")
        raise typer.Exit()


def _parse_categories(values: list[str], locale: str = DEFAULT_LOCALE) -> frozenset[Category]:
    chosen: set[Category] = set()
    for value in values:
        for item in value.split(","):
            name = item.strip().lower()
            if not name:
                continue
            try:
                chosen.add(Category(name))
            except ValueError:
                options = ", ".join(c.value for c in Category)
                raise typer.BadParameter(
                    render_text(
                        "cli.unknown-category",
                        "Unknown category '{name}'. Choose from: {options}",
                        locale=locale,
                        name=name,
                        options=options,
                    ),
                    param_hint="--only",
                ) from None
    return frozenset(chosen)


def _parse_excluded_rules(
    values: list[str], registry: RuleRegistry, locale: str = DEFAULT_LOCALE
) -> frozenset[str]:
    excluded: set[str] = set()
    for value in values:
        for item in value.split(","):
            rule_id = item.strip()
            if not rule_id:
                continue
            if rule_id not in registry:
                raise typer.BadParameter(
                    render_text(
                        "cli.unknown-rule",
                        "Unknown rule id '{rule_id}'. Use --list-rules to see available rules.",
                        locale=locale,
                        rule_id=rule_id,
                    ),
                    param_hint="--exclude",
                )
            excluded.add(rule_id)
    return frozenset(excluded)


def _load_config_file(
    config_file: Path | None, locale: str = DEFAULT_LOCALE
) -> AnalysisConfig | None:
    if config_file is None:
        return None
    if not config_file.exists():
        raise typer.BadParameter(
            render_text(
                "cli.config-not-found",
                "Config file not found: {path}",
                locale=locale,
                path=config_file,
            ),
            param_hint="--config",
        )
    if not config_file.is_file():
        raise typer.BadParameter(
            render_text(
                "cli.config-not-file",
                "Config path is not a file: {path}",
                locale=locale,
                path=config_file,
            ),
            param_hint="--config",
        )
    try:
        return load_config_file(config_file)
    except tomllib.TOMLDecodeError as exc:
        raise typer.BadParameter(
            render_text(
                "cli.invalid-toml",
                "Invalid TOML in config file: {error}",
                locale=locale,
                error=exc,
            ),
            param_hint="--config",
        ) from exc
    except Exception as exc:
        raise typer.BadParameter(
            render_text(
                "cli.config-load-failed",
                "Failed to load config file: {error}",
                locale=locale,
                error=exc,
            ),
            param_hint="--config",
        ) from exc


def _print_rules_list(console: Console, color: bool, locale: str = DEFAULT_LOCALE) -> None:
    registry = build_default_registry()
    catalog = load_catalog(locale)
    for rule in registry.all():
        title = render_text(f"{rule.id}.title", rule.title, locale=locale, catalog=catalog)
        if color:
            console.print(f"  [bold]{rule.id}[/bold]  [dim]{rule.category.value}[/dim]  {title}")
        else:
            console.print(f"  {rule.id}  {rule.category.value}  {title}")


def _resolve_format(fmt: str | None, output: Path | None, locale: str = DEFAULT_LOCALE) -> str:
    if fmt is not None:
        if fmt not in available_formats():
            formats = ", ".join(available_formats())
            raise typer.BadParameter(
                render_text(
                    "cli.unknown-format",
                    "Unknown format '{fmt}'. Available: {formats}",
                    locale=locale,
                    fmt=fmt,
                    formats=formats,
                ),
                param_hint="--format",
            )
        return fmt
    if output is not None:
        inferred = generator_for_extension(output.suffix)
        if inferred is not None:
            return inferred.name
    return "text"


@contextmanager
def _verbose_logging(console: Console, enabled: bool) -> Iterator[None]:
    if not enabled:
        yield
        return
    logger = logging.getLogger("webgrade")
    handler = RichHandler(console=console, show_path=False, markup=False)
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


def _print_error(
    console: Console, exc: BaseException, verbose: bool, locale: str = DEFAULT_LOCALE
) -> int:
    info = to_error_info(exc)
    message = render_text(
        "cli.error",
        "Error [{code}]: {message}",
        locale=locale,
        code=info.code,
        message=info.message,
    )
    console.print(Text(message, style="bold red"))
    if verbose and not isinstance(exc, WebGradeError):
        console.print_exception()  # must be called while the exception is being handled
    return info.exit_code


@app.command(context_settings={"help_option_names": ["-h", "--help"]})
def run(
    url: Annotated[
        str | None,
        typer.Argument(
            help=(
                "Public page URL (https:// is assumed if omitted). "
                "Required unless --list-rules or --version is used."
            ),
        ),
    ] = None,
    only: Annotated[
        list[str] | None,
        typer.Option(
            "--only",
            help="Run only these categories (repeatable or comma-separated): "
            + ", ".join(c.value for c in Category),
        ),
    ] = None,
    exclude: Annotated[
        list[str] | None,
        typer.Option(
            "--exclude",
            help=(
                "Exclude specific rules by ID (repeatable or comma-separated). "
                "Use --list-rules to see IDs."
            ),
        ),
    ] = None,
    list_rules: Annotated[
        bool,
        typer.Option(
            "--list-rules",
            help="List all available rules with their IDs and categories, then exit.",
        ),
    ] = False,
    fmt: Annotated[
        str | None,
        typer.Option(
            "--format", "-f", help="Report format: text or json. Inferred from --output if omitted."
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write the report to this file instead of stdout."),
    ] = None,
    verbose: Annotated[
        bool, typer.Option("--verbose", "-v", help="Show debug logs and full check details.")
    ] = False,
    timeout: Annotated[
        float | None,
        typer.Option("--timeout", min=0.1, max=120, help="Per-request timeout in seconds."),
    ] = None,
    deadline: Annotated[
        float | None,
        typer.Option("--deadline", min=0.1, max=600, help="Overall analysis deadline in seconds."),
    ] = None,
    max_response_mb: Annotated[
        float | None,
        typer.Option(
            "--max-response-mb",
            min=0.1,
            max=100,
            help="Maximum response body size in MB (decoded).",
        ),
    ] = None,
    max_redirects: Annotated[
        int | None,
        typer.Option(
            "--max-redirects",
            min=0,
            max=20,
            help="Maximum number of redirects to follow.",
        ),
    ] = None,
    fail_under: Annotated[
        float | None,
        typer.Option(
            "--fail-under",
            min=0,
            max=100,
            help="Exit with code 1 if overall score is below this threshold.",
        ),
    ] = None,
    no_color: Annotated[
        bool,
        typer.Option("--no-color", help="Disable colored output."),
    ] = False,
    allow_private_hosts: Annotated[
        bool,
        typer.Option(
            "--allow-private-hosts", help="Allow localhost and private network addresses."
        ),
    ] = False,
    config_file: Annotated[
        Path | None,
        typer.Option("--config", help="Load configuration from a TOML file (webgrade.toml)."),
    ] = None,
    lang: Annotated[
        str | None,
        typer.Option("--lang", help=_LANG_HELP),
    ] = None,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Analyze URL and print a report."""
    pre_locale = lang if lang is not None and lang in SUPPORTED_LOCALES else DEFAULT_LOCALE

    # Load config file early to fail fast with proper exit code and resolved language.
    try:
        file_config = _load_config_file(config_file, pre_locale)
    except typer.BadParameter:
        raise
    except Exception as exc:
        raise typer.BadParameter(
            render_text(
                "cli.config-load-failed",
                "Failed to load config file: {error}",
                locale=pre_locale,
                error=exc,
            ),
            param_hint="--config",
        ) from exc

    # Validate and determine lang: CLI > TOML > default
    if lang is not None:
        if lang not in SUPPORTED_LOCALES:
            choices = ", ".join(sorted(SUPPORTED_LOCALES))
            error_locale = file_config.lang if file_config is not None else DEFAULT_LOCALE
            msg = render_text(
                "cli.unsupported-language",
                "Unsupported language '{lang}'. Choose from: {choices}",
                locale=error_locale,
                lang=lang,
                choices=choices,
            )
            raise typer.BadParameter(msg, param_hint="--lang")
        resolved_lang = lang
    elif file_config is not None:
        resolved_lang = file_config.lang
    else:
        resolved_lang = DEFAULT_LOCALE

    registry = build_default_registry()
    excluded_rules = (
        _parse_excluded_rules(exclude or [], registry, resolved_lang) if exclude else frozenset()
    )
    if excluded_rules:
        filtered_rules = [r for r in registry.all() if r.id not in excluded_rules]
        registry = RuleRegistry(filtered_rules)

    if list_rules:
        console = Console(stderr=True, color_system="truecolor" if not no_color else None)
        _print_rules_list(console, not no_color, resolved_lang)
        raise typer.Exit(0)

    if url is None:
        # Show help if no URL and no special flags
        raise typer.BadParameter(
            render_text("cli.missing-url", "Missing argument 'URL'.", locale=resolved_lang),
            param_hint="url",
        )

    # Determine allow_private_hosts: CLI flag overrides config file
    allow_private = allow_private_hosts
    if not allow_private and file_config is not None:
        allow_private = file_config.http.allow_private_hosts

    categories = _parse_categories(only or [], resolved_lang)
    generator = get_generator(_resolve_format(fmt, output, resolved_lang))
    console = Console(stderr=True, color_system="truecolor" if not no_color else None)
    exit_code = ExitCode.OK

    try:
        http_kwargs = {}
        if timeout is not None:
            http_kwargs["timeout_s"] = timeout
        if max_response_mb is not None:
            http_kwargs["max_response_bytes"] = int(max_response_mb * 1024 * 1024)
        if max_redirects is not None:
            http_kwargs["max_redirects"] = max_redirects
        http_kwargs["allow_private_hosts"] = allow_private

        http = HttpConfig(**http_kwargs)

        if file_config is not None:
            # Merge: CLI options override file config
            config = AnalysisConfig(
                http=http,
                scoring=file_config.scoring,
                only_categories=categories if categories else file_config.only_categories,
                deadline_s=deadline if deadline is not None else file_config.deadline_s,
                lang=resolved_lang,
            )
        else:
            config = AnalysisConfig(
                http=http,
                only_categories=categories,
                deadline_s=deadline if deadline is not None else 30.0,
                lang=resolved_lang,
            )

        progress = (
            console.status(render_text("cli.analyzing", "Analyzing...", locale=resolved_lang))
            if console.is_terminal and not verbose
            else nullcontext()
        )
        with _verbose_logging(console, verbose), progress:
            report = asyncio.run(analyze(url, config, registry=registry))

        # Check fail-under threshold
        if (
            fail_under is not None
            and report.score.overall is not None
            and report.score.overall < fail_under
        ):
            msg = render_text(
                "cli.fail-under",
                "Score {score:.1f} is below threshold {threshold}",
                locale=resolved_lang,
                score=report.score.overall,
                threshold=fail_under,
            )
            console.print(Text(msg, style="bold red"))
            exit_code = ExitCode.ERROR

        content = generator.render(report, verbose=verbose, locale=resolved_lang)
        if output is None:
            typer.echo(content)
        else:
            write_report(output, content)
            console.print(
                Text(
                    render_text(
                        "cli.report-written",
                        "Report written to {path}",
                        locale=resolved_lang,
                        path=output,
                    )
                )
            )
    except KeyboardInterrupt:
        console.print(render_text("cli.interrupted", "Interrupted.", locale=resolved_lang))
        exit_code = ExitCode.INTERRUPTED
    except Exception as exc:
        exit_code = ExitCode(_print_error(console, exc, verbose, resolved_lang))

    if exit_code != ExitCode.OK:
        raise typer.Exit(int(exit_code))


def main() -> None:
    app()
