"""Extract message catalog from source code (AST-based)."""

from __future__ import annotations

import ast
import string
from pathlib import Path

import webgrade

SRC = Path(webgrade.__file__).parent


def _message_calls(tree: ast.AST) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "of"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "Message"
    ]


def _literal(node: ast.expr) -> str | None:
    """String literal, including implicit concatenation ("a" "b"); f-strings are not literal."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def extract_catalog() -> dict[str, str]:
    """Extract (code, template) pairs from all Message.of calls in source code.

    Returns a dict mapping code -> template.
    """
    templates: dict[str, str] = {}
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for call in _message_calls(tree):
            if len(call.args) != 2:
                continue
            code, template = _literal(call.args[0]), _literal(call.args[1])
            if code is not None and template is not None:
                templates[code] = template
    return templates


def _validate_placeholders(template: str) -> set[str]:
    """Extract placeholder names from a template string."""
    return {name for _, name, _, _ in string.Formatter().parse(template) if name is not None}


def validate_catalog(catalog: dict[str, str]) -> list[str]:
    """Validate a catalog for consistency.

    Returns list of error messages.
    """
    errors = []
    for code, template in catalog.items():
        # Check template is valid format string
        try:
            _validate_placeholders(template)
        except ValueError as e:
            errors.append(f"{code}: invalid template: {e}")
            continue
    return errors
