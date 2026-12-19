import json
from typing import ClassVar

from webgrade.models import Report


class JsonReportGenerator:
    """Machine-readable report (schema: ``Report``). ASCII-only output, safe for any console."""

    name: ClassVar[str] = "json"
    file_extension: ClassVar[str] = "json"

    def render(self, report: Report, *, verbose: bool = False) -> str:
        return json.dumps(
            report.model_dump(mode="json"), indent=2, ensure_ascii=True, allow_nan=False
        )
