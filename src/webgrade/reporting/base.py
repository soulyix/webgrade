"""Report generator contract."""

from typing import ClassVar, Protocol

from webgrade.models import Report


class ReportGenerator(Protocol):
    """Turns a ``Report`` into text. Pure: no I/O, no access to anything but the report."""

    name: ClassVar[str]  # value of the CLI --format option
    file_extension: ClassVar[str]  # without dot; used to infer the format from --output

    def render(
        self,
        report: Report,
        *,
        verbose: bool = False,
        locale: str = "en",
        width: int | None = None,
    ) -> str: ...
