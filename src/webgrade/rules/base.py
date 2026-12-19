"""The Rule contract."""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, ResourceKind


class Rule(ABC):
    """One independent check. Stateless, synchronous, network-free.

    Subclasses define ``id`` ("<category-value>.<slug>"), ``title``, ``category`` and implement
    ``evaluate``. Rules read the ``AnalysisContext`` and return a ``Finding``; they must not
    perform I/O, mutate the context, or depend on other rules. An exception raised from
    ``evaluate`` is converted to an ERROR result by the engine.
    """

    id: ClassVar[str]
    title: ClassVar[str]
    category: ClassVar[Category]
    weight: ClassVar[float] = 1.0
    required_resources: ClassVar[frozenset[ResourceKind]] = frozenset()

    @abstractmethod
    def evaluate(self, ctx: AnalysisContext) -> Finding: ...


def evidence_sample(items: Iterable[str], limit: int = 5, max_len: int = 160) -> tuple[str, ...]:
    """First ``limit`` items, each truncated to ``max_len`` characters. For ``Finding.evidence``."""
    sample: list[str] = []
    for item in items:
        if len(sample) == limit:
            break
        sample.append(item if len(item) <= max_len else item[: max_len - 3] + "...")
    return tuple(sample)
