import json
from typing import Any, ClassVar

from webgrade.locales import Catalog, load_catalog, render_message, render_text
from webgrade.models import Message, Report


def _localize_messages(obj: Any, locale: str, catalog: Catalog) -> Any:
    """Recursively localize Message text and rule titles in the serialized report."""
    if isinstance(obj, dict):
        result: dict[str, Any] = {}
        for key, value in obj.items():
            if key == "title" and isinstance(value, str) and isinstance(obj.get("rule_id"), str):
                rule_id = obj["rule_id"]
                result[key] = render_text(f"{rule_id}.title", value, locale=locale, catalog=catalog)
            elif key == "text" and isinstance(value, str) and {"code", "params"} <= obj.keys():
                # This dict is a serialized Message object.
                try:
                    msg = Message(code=obj["code"], text=value, params=obj["params"])
                    result[key] = render_message(msg, locale, catalog=catalog)
                except Exception:
                    result[key] = value
            else:
                result[key] = _localize_messages(value, locale, catalog)
        return result
    if isinstance(obj, list):
        return [_localize_messages(item, locale, catalog) for item in obj]
    if isinstance(obj, tuple):
        return tuple(_localize_messages(item, locale, catalog) for item in obj)
    return obj


class JsonReportGenerator:
    """Machine-readable report (schema: ``Report``).

    Localized text is UTF-8 (Unicode is not ASCII-escaped); machine fields stay neutral.
    """

    name: ClassVar[str] = "json"
    file_extension: ClassVar[str] = "json"

    def render(
        self,
        report: Report,
        *,
        verbose: bool = False,
        locale: str = "en",
        width: int | None = None,
    ) -> str:
        del width  # machine-readable output is never wrapped to a terminal width
        catalog = load_catalog(locale)
        data = report.model_dump(mode="json")
        data = _localize_messages(data, locale, catalog)
        return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
