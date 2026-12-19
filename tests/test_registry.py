from typing import ClassVar

import pytest

from webgrade.context import AnalysisContext
from webgrade.errors import RegistryError
from webgrade.models import Category, Finding, Message
from webgrade.rules.base import Rule, evidence_sample
from webgrade.rules.builtin import build_default_registry
from webgrade.rules.registry import RuleRegistry


class _Base(Rule):
    id = "seo.sample"
    title = "Sample"
    category = Category.SEO

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        return Finding.passed(Message.of("seo.sample.ok", "ok"))


def _rule(**attrs: object) -> Rule:
    rule: Rule = type("Custom", (_Base,), attrs)()
    return rule


def test_register_get_select() -> None:
    a = _rule(id="seo.b")
    b = _rule(id="accessibility.a", category=Category.ACCESSIBILITY)
    registry = RuleRegistry([a, b])
    assert len(registry) == 2
    assert "seo.b" in registry
    assert registry.get("seo.b") is a
    assert [r.id for r in registry.all()] == ["accessibility.a", "seo.b"]
    assert registry.select({Category.SEO}) == (a,)
    assert registry.select(set()) == registry.all()
    assert registry.select(None) == registry.all()


@pytest.mark.parametrize(
    "attrs",
    [
        {"id": "Bad Id"},
        {"id": "no-dot"},
        {"id": "performance.x"},  # prefix must match category
        {"title": " "},
        {"weight": 0.0},
        {"weight": -1.0},
        {"weight": float("nan")},
        {"weight": float("inf")},
        {"weight": True},
        {"weight": "2"},
        {"weight": None},
    ],
)
def test_rejects_invalid_rules(attrs: dict[str, object]) -> None:
    with pytest.raises(RegistryError):
        RuleRegistry([_rule(**attrs)])


def test_rejects_duplicates_unknown_ids_and_non_rules() -> None:
    registry = RuleRegistry([_rule()])
    with pytest.raises(RegistryError):
        registry.register(_rule())
    with pytest.raises(RegistryError):
        registry.get("seo.missing")
    with pytest.raises(RegistryError):
        registry.register(object())  # type: ignore[arg-type]


def test_registries_are_independent() -> None:
    first, second = RuleRegistry(), RuleRegistry()
    first.register(_rule())
    assert len(first) == 1
    assert len(second) == 0
    assert build_default_registry() is not build_default_registry()


def test_default_registry_has_rules_per_category() -> None:
    registry = build_default_registry()
    # At least one rule per category
    for category in Category:
        rules = registry.select({category})
        assert len(rules) >= 1, f"Category {category} has no rules"
    # SEO should have multiple rules now
    seo_rules = registry.select({Category.SEO})
    assert len(seo_rules) >= 7
    for rule in registry.all():
        assert isinstance(rule.required_resources, frozenset)


def test_evidence_sample_limits_count_and_length() -> None:
    sample = evidence_sample([f"item-{i}" * 50 for i in range(10)], limit=3, max_len=20)
    assert len(sample) == 3
    assert all(len(item) == 20 and item.endswith("...") for item in sample)


def test_rule_without_evaluate_cannot_be_instantiated() -> None:
    class Incomplete(Rule):
        id: ClassVar[str] = "seo.x"

    with pytest.raises(TypeError):
        Incomplete()  # type: ignore[abstract]
