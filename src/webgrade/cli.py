"""Command-line interface. A thin adapter over ``webgrade.api``; contains no analysis logic."""

import asyncio
import logging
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
from webgrade.config import AnalysisConfig, HttpConfig
from webgrade.errors import ExitCode, WebGradeError, to_error_info
from webgrade.models import Category
from webgrade.reporting import (
    available_formats,
    generator_for_extension,
    get_generator,
    write_report,
)

app = typer.Typer(
    name="webgrade",
    add_completion=False,
    help=(
        "Passive static analysis of a public web page: SEO, accessibility, performance, "
        "security headers and best practices.\n\n"
        "Exit codes: 0 success, 1 analysis error, 2 invalid usage or input, 130 interrupted."
    ),
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"webgrade {__version__}")
        raise typer.Exit()


def _parse_categories(values: list[str]) -> frozenset[Category]:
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
                    f"Unknown category '{name}'. Choose from: {options}", param_hint="--only"
                ) from None
    return frozenset(chosen)


def _resolve_format(fmt: str | None, output: Path | None) -> str:
    if fmt is not None:
        if fmt not in available_formats():
            raise typer.BadParameter(
                f"Unknown format '{fmt}'. Available: {', '.join(available_formats())}",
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


def _print_error(console: Console, exc: BaseException, verbose: bool) -> int:
    info = to_error_info(exc)
    console.print(Text(f"Error [{info.code}]: {info.message}", style="bold red"))
    if verbose and not isinstance(exc, WebGradeError):
        console.print_exception()  # must be called while the exception is being handled
    return info.exit_code


@app.command(no_args_is_help=True, context_settings={"help_option_names": ["-h", "--help"]})
def run(
    url: Annotated[str, typer.Argument(help="Public page URL (https:// is assumed if omitted).")],
    only: Annotated[
        list[str] | None,
        typer.Option(
            "--only",
            help="Run only these categories (repeatable or comma-separated): "
            + ", ".join(c.value for c in Category),
        ),
    ] = None,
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
    allow_private_hosts: Annotated[
        bool,
        typer.Option(
            "--allow-private-hosts", help="Allow localhost and private network addresses."
        ),
    ] = False,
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
    categories = _parse_categories(only or [])
    generator = get_generator(_resolve_format(fmt, output))
    console = Console(stderr=True)
    exit_code = ExitCode.OK

    try:
        defaults = HttpConfig()
        http = HttpConfig(
            timeout_s=timeout if timeout is not None else defaults.timeout_s,
            allow_private_hosts=allow_private_hosts,
        )
        config = AnalysisConfig(http=http, only_categories=categories)

        progress = (
            console.status("Analyzing...") if console.is_terminal and not verbose else nullcontext()
        )
        with _verbose_logging(console, verbose), progress:
            report = asyncio.run(analyze(url, config))

        content = generator.render(report, verbose=verbose)
        if output is None:
            typer.echo(content)
        else:
            write_report(output, content)
            console.print(Text(f"Report written to {output}"))
    except KeyboardInterrupt:
        console.print("Interrupted.")
        exit_code = ExitCode.INTERRUPTED
    except Exception as exc:
        exit_code = ExitCode(_print_error(console, exc, verbose))

    if exit_code != ExitCode.OK:
        raise typer.Exit(int(exit_code))


def main() -> None:
    app()
