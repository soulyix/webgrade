"""Rule registry. Instance-based: no module-level state, so tests and callers stay isolated."""

import math
import re
from collections.abc import Collection, Iterable
from typing import Final

from webgrade.errors import RegistryError
from webgrade.models import Category
from webgrade.rules.base import Rule

_ID_PATTERN: Final = re.compile(r"^[a-z0-9-]+\.[a-z0-9-]+$")


class RuleRegistry:
    def __init__(self, rules: Iterable[Rule] = ()) -> None:
        self._rules: dict[str, Rule] = {}
        for rule in rules:
            self.register(rule)

    def register(self, rule: Rule) -> None:
        if not isinstance(rule, Rule):
            raise RegistryError(f"{rule!r} is not a Rule instance")
        rule_id = getattr(rule, "id", None)
        category = getattr(rule, "category", None)
        title = getattr(rule, "title", None)
        if not isinstance(rule_id, str) or not _ID_PATTERN.match(rule_id):
            raise RegistryError(
                f"{type(rule).__name__}: id must look like 'seo.title', got {rule_id!r}"
            )
        if not isinstance(category, Category):
            raise RegistryError(f"{rule_id}: category must be a Category")
        if rule_id.split(".", 1)[0] != category.value:
            raise RegistryError(f"{rule_id}: id must start with '{category.value}.'")
        if not isinstance(title, str) or not title.strip():
            raise RegistryError(f"{rule_id}: title must be a non-empty string")
        weight = getattr(rule, "weight", None)
        if (
            isinstance(weight, bool)
            or not isinstance(weight, int | float)
            or not math.isfinite(weight)
            or weight <= 0
        ):
            raise RegistryError(f"{rule_id}: weight must be a finite number > 0, got {weight!r}")
        if rule_id in self._rules:
            raise RegistryError(f"Duplicate rule id '{rule_id}'")
        self._rules[rule_id] = rule

    def get(self, rule_id: str) -> Rule:
        try:
            return self._rules[rule_id]
        except KeyError:
            raise RegistryError(f"Unknown rule id '{rule_id}'") from None

    def all(self) -> tuple[Rule, ...]:
        return tuple(self._rules[rule_id] for rule_id in sorted(self._rules))

    def select(self, categories: Collection[Category] | None = None) -> tuple[Rule, ...]:
        """Rules sorted by id; restricted to ``categories`` when it is non-empty."""
        if not categories:
            return self.all()
        return tuple(rule for rule in self.all() if rule.category in categories)

    def __len__(self) -> int:
        return len(self._rules)

    def __contains__(self, rule_id: object) -> bool:
        return rule_id in self._rules
