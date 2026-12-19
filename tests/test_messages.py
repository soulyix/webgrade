"""Static message contract: literal codes/templates, rule-namespaced codes, one template per code.

These properties let a later task extract a translation catalog by scanning the source.
"""

import ast
from collections import defaultdict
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


def test_codes_and_templates_are_literals_and_consistent() -> None:
    templates: dict[str, set[str]] = defaultdict(set)
    count = 0
    for path in sorted(SRC.rglob("*.py")):
        for call in _message_calls(ast.parse(path.read_text(encoding="utf-8"))):
            count += 1
            assert len(call.args) == 2, f"{path.name}:{call.lineno}: pass code and template"
            code, template = _literal(call.args[0]), _literal(call.args[1])
            assert code is not None, f"{path.name}:{call.lineno}: message code must be a literal"
            assert template is not None, f"{path.name}:{call.lineno}: template must be a literal"
            templates[code].add(template)
    assert count >= 20
    inconsistent = {code: t for code, t in templates.items() if len(t) > 1}
    assert not inconsistent, f"one code, several templates: {inconsistent}"


def test_rule_message_codes_start_with_the_rule_id() -> None:
    checked = 0
    for path in sorted((SRC / "rules").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            rule_id = next(
                (
                    value
                    for stmt in cls.body
                    if isinstance(stmt, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "id" for t in stmt.targets)
                    and (value := _literal(stmt.value)) is not None
                ),
                None,
            )
            if rule_id is None:
                continue
            for call in _message_calls(cls):
                code = _literal(call.args[0])
                assert code is not None
                assert code.startswith(rule_id + "."), f"{path.name}: {code} vs {rule_id}"
                checked += 1
    assert checked >= 20


def test_non_rule_codes_use_the_engine_namespace() -> None:
    for path in sorted(SRC.glob("*.py")):
        for call in _message_calls(ast.parse(path.read_text(encoding="utf-8"))):
            code = _literal(call.args[0])
            assert code is not None
            if path.name != "models.py":  # models.py only shows examples in docstrings
                assert code.startswith("engine."), f"{path.name}: {code}"
