"""Layering contract. If this fails, a module imports something it must not.

Do not edit ALLOWED to make a test pass unless docs/ARCHITECTURE.md is updated accordingly.
"""

import ast
import importlib
import pkgutil
from pathlib import Path

import pytest

import webgrade

SRC = Path(webgrade.__file__).parent
PKG = "webgrade"

# Intra-package imports each module may use (prefix match; "webgrade" matches exactly).
ALLOWED: dict[str, set[str]] = {
    "webgrade": set(),
    "webgrade.errors": set(),
    "webgrade.models": set(),
    "webgrade.source": set(),
    "webgrade.url": {"webgrade.errors"},
    "webgrade.config": {"webgrade", "webgrade.models"},
    "webgrade.context": {"webgrade.models", "webgrade.source"},
    "webgrade.scoring": {"webgrade.models", "webgrade.config"},
    "webgrade.rules": set(),
    "webgrade.rules.base": {"webgrade.models", "webgrade.context"},
    "webgrade.rules.registry": {
        "webgrade.models",
        "webgrade.errors",
        "webgrade.rules.base",
    },
    "webgrade.locales": {
        "webgrade.models",
        "webgrade.locales.catalog",
        "webgrade.locales.extractor",
    },
    "webgrade.locales.catalog": {"webgrade.models"},
    "webgrade.locales.extractor": {"webgrade"},
    "webgrade.engine": {
        "webgrade",
        "webgrade.config",
        "webgrade.context",
        "webgrade.errors",
        "webgrade.models",
        "webgrade.rules.base",
        "webgrade.rules.registry",
        "webgrade.scoring",
        "webgrade.source",
        "webgrade.url",
    },
    "webgrade.http_fetcher": {
        "webgrade.config",
        "webgrade.errors",
        "webgrade.source",
        "webgrade.url",
    },
    "webgrade.rules.builtin": {"webgrade.rules"},
    "webgrade.api": {
        "webgrade.config",
        "webgrade.engine",
        "webgrade.http_fetcher",
        "webgrade.models",
        "webgrade.rules",
        "webgrade.source",
    },
    "webgrade.cli": {
        "webgrade",
        "webgrade.api",
        "webgrade.config",
        "webgrade.errors",
        "webgrade.locales",
        "webgrade.models",
        "webgrade.reporting",
        "webgrade.rules.builtin",
        "webgrade.rules.registry",
    },
    "webgrade.__main__": {"webgrade.cli"},
}
# Reporting modules: only models/errors, locales, and their own package.
REPORTING = {"webgrade.models", "webgrade.errors", "webgrade.locales", "webgrade.reporting"}
# Third-party packages confined to specific modules (prefix match on module name).
CONFINED = {
    "httpx": ("webgrade.http_fetcher",),
    "typer": ("webgrade.cli",),
    "rich": ("webgrade.cli",),
    "bs4": ("webgrade.context", "webgrade.rules."),
}


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: relative imports are forbidden"
            assert node.module is not None
            if node.module == PKG:
                names.update(
                    PKG if alias.name.startswith("__") else f"{PKG}.{alias.name}"
                    for alias in node.names
                )
            else:
                names.add(node.module)
    return names


def _matches(name: str, allowed: str) -> bool:
    return name == allowed or (allowed != PKG and name.startswith(allowed + "."))


def _allowed_for(module: str) -> set[str] | None:
    if module in ALLOWED:
        return ALLOWED[module]
    if module.startswith("webgrade.reporting"):
        return REPORTING
    parts = module.split(".")
    if module.startswith("webgrade.rules.") and len(parts) >= 3:
        category_pkg = ".".join(parts[:3])
        shared = {"webgrade.models", "webgrade.context", "webgrade.rules.base"}
        # a category __init__ may import its own rule modules; rule modules may not
        return shared | ({category_pkg} if len(parts) == 3 else set())
    return None


MODULE_FILES = sorted(SRC.rglob("*.py"))


@pytest.mark.parametrize("path", MODULE_FILES, ids=lambda p: _module_name(p))
def test_layering(path: Path) -> None:
    module = _module_name(path)
    allowed = _allowed_for(module)
    assert allowed is not None, f"{module} is not covered by the layering table"
    imports = _imports(path)

    for name in imports:
        if name == PKG or name.startswith(PKG + "."):
            assert any(_matches(name, a) for a in allowed), f"{module} must not import {name}"
        top = name.split(".")[0]
        if top in CONFINED:
            homes = CONFINED[top]
            assert any(module == h or module.startswith(h) for h in homes), (
                f"{module} must not import third-party '{top}'"
            )


def test_no_global_statements() -> None:
    for path in MODULE_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not any(isinstance(n, ast.Global) for n in ast.walk(tree)), f"{path} uses 'global'"


def test_every_module_imports_cleanly() -> None:
    for info in pkgutil.walk_packages(webgrade.__path__, prefix="webgrade."):
        importlib.import_module(info.name)
