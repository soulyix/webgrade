"""Shared data contracts. Pure data: no I/O, no imports from other webgrade modules."""

import re
import string
from collections.abc import Iterator, Mapping, Sequence
from enum import StrEnum
from typing import Annotated, Final, Literal, Self, TypeAlias, TypeVar

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
)

MetricValue: TypeAlias = int | float | str | bool
Grade: TypeAlias = Literal["A", "B", "C", "D", "F"]

_K = TypeVar("_K")
_V = TypeVar("_V")


class FrozenMap(Mapping[_K, _V]):
    """Immutable, hashable, picklable mapping (``MappingProxyType`` is not deep-copyable)."""

    __slots__ = ("_data",)

    def __init__(self, data: Mapping[_K, _V] | None = None) -> None:
        self._data: dict[_K, _V] = dict(data) if data is not None else {}

    def __getitem__(self, key: _K) -> _V:
        return self._data[key]

    def __iter__(self) -> Iterator[_K]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __hash__(self) -> int:
        return hash(frozenset(self._data.items()))

    def __repr__(self) -> str:
        return f"FrozenMap({self._data!r})"

    def __reduce__(self) -> tuple[type["FrozenMap[_K, _V]"], tuple[dict[_K, _V]]]:
        return (FrozenMap, (self._data,))


def _freeze(value: Mapping[_K, _V]) -> FrozenMap[_K, _V]:
    return FrozenMap(value)


class FrozenModel(BaseModel):
    """Base for all contracts: immutable, strict about unknown fields, no NaN/Infinity."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Status(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIP = "SKIP"  # rule is not applicable to this page
    ERROR = "ERROR"  # rule crashed; set by the engine only


class Category(StrEnum):
    SEO = "seo"
    ACCESSIBILITY = "accessibility"
    PERFORMANCE = "performance"
    SECURITY = "security"
    BEST_PRACTICES = "best-practices"

    @property
    def display_name(self) -> str:
        return _CATEGORY_NAMES[self]


_CATEGORY_NAMES: Final[dict[Category, str]] = {
    Category.SEO: "SEO",
    Category.ACCESSIBILITY: "Accessibility",
    Category.PERFORMANCE: "Performance",
    Category.SECURITY: "Security Headers",
    Category.BEST_PRACTICES: "Best Practices",
}

FrozenParams: TypeAlias = Annotated[
    Mapping[str, MetricValue],
    AfterValidator(_freeze),
    PlainSerializer(dict, return_type=dict[str, MetricValue]),
]
FrozenStatusCounts: TypeAlias = Annotated[
    Mapping[Status, int],
    AfterValidator(_freeze),
    PlainSerializer(dict, return_type=dict[Status, int]),
]


class ResourceKind(StrEnum):
    """Auxiliary same-origin resources the engine can prefetch for rules."""

    ROBOTS_TXT = "robots.txt"
    SITEMAP_XML = "sitemap.xml"
    FAVICON = "favicon.ico"

    @property
    def path(self) -> str:
        return f"/{self.value}"


_CODE_PATTERN: Final = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)+$")


class Message(FrozenModel):
    """A localizable user-facing message.

    ``code`` is stable and identifies the message in translation catalogs; ``params`` are the
    values substituted into the template; ``text`` is the default English rendering. Build it
    with ``Message.of`` so that ``text`` and ``params`` cannot drift apart.
    """

    code: str
    text: str = Field(min_length=1)
    params: FrozenParams = Field(default_factory=FrozenMap)

    @field_validator("code")
    @classmethod
    def _check_code(cls, value: str) -> str:
        if not _CODE_PATTERN.match(value):
            raise ValueError(f"invalid message code {value!r}: expected 'area.slug[.slug...]'")
        return value

    @classmethod
    def of(cls, code: str, template: str, /, **params: MetricValue) -> Self:
        """``Message.of("seo.title.length", "Title has {length} characters.", length=7)``.

        Pass ``code`` and ``template`` as string literals (catalog extraction relies on it).
        Placeholders must be plain identifiers and must match ``params`` exactly.
        """
        fields = {name for _, name, _, _ in string.Formatter().parse(template) if name is not None}
        if not all(name.isidentifier() for name in fields):
            raise ValueError(f"template placeholders must be plain names: {template!r}")
        if fields != set(params):
            raise ValueError(
                f"template placeholders {sorted(fields)} do not match params {sorted(params)}"
            )
        return cls(code=code, text=template.format(**params), params=params)


class Metric(FrozenModel):
    name: str = Field(min_length=1)
    value: MetricValue
    unit: str | None = None


class Finding(FrozenModel):
    """What a rule returns. The engine adds rule identity and timing (see ``RuleResult``)."""

    status: Status
    message: Message
    recommendation: Message | None = None
    metrics: tuple[Metric, ...] = ()
    evidence: tuple[str, ...] = ()

    @classmethod
    def _with(
        cls,
        status: Status,
        message: Message,
        recommendation: Message | None,
        metrics: Sequence[Metric],
        evidence: Sequence[str],
    ) -> Self:
        return cls(
            status=status,
            message=message,
            recommendation=recommendation,
            metrics=tuple(metrics),
            evidence=tuple(evidence),
        )

    @classmethod
    def passed(
        cls,
        message: Message,
        *,
        recommendation: Message | None = None,
        metrics: Sequence[Metric] = (),
        evidence: Sequence[str] = (),
    ) -> Self:
        return cls._with(Status.PASS, message, recommendation, metrics, evidence)

    @classmethod
    def warn(
        cls,
        message: Message,
        *,
        recommendation: Message | None = None,
        metrics: Sequence[Metric] = (),
        evidence: Sequence[str] = (),
    ) -> Self:
        return cls._with(Status.WARN, message, recommendation, metrics, evidence)

    @classmethod
    def fail(
        cls,
        message: Message,
        *,
        recommendation: Message | None = None,
        metrics: Sequence[Metric] = (),
        evidence: Sequence[str] = (),
    ) -> Self:
        return cls._with(Status.FAIL, message, recommendation, metrics, evidence)

    @classmethod
    def skip(
        cls,
        message: Message,
        *,
        metrics: Sequence[Metric] = (),
        evidence: Sequence[str] = (),
    ) -> Self:
        return cls._with(Status.SKIP, message, None, metrics, evidence)


class RuleResult(FrozenModel):
    """A ``Finding`` enriched with the identity of the rule that produced it."""

    rule_id: str
    title: str
    category: Category
    weight: float = Field(gt=0)
    status: Status
    message: Message
    recommendation: Message | None = None
    metrics: tuple[Metric, ...] = ()
    evidence: tuple[str, ...] = ()
    duration_ms: float = Field(ge=0)


class CategoryScore(FrozenModel):
    category: Category
    score: float | None = Field(default=None, ge=0, le=100)  # None: nothing was scored
    grade: Grade | None = None
    counts: FrozenStatusCounts


class ScoreCard(FrozenModel):
    overall: float | None = Field(default=None, ge=0, le=100)
    grade: Grade | None = None
    categories: tuple[CategoryScore, ...] = ()


class PageInfo(FrozenModel):
    requested_url: str
    final_url: str
    status_code: int
    content_type: str | None = None
    size_bytes: int = Field(ge=0)  # decoded body size
    transfer_bytes: int = Field(ge=0)  # bytes received on the wire (compressed)
    # Client-side timings of the final request, excluding rate-limit waiting. They include
    # DNS/connect/TLS. ``headers_ms`` ends when response headers arrive (an approximation of
    # time-to-first-byte, NOT an exact TTFB); ``total_ms`` ends when the body is fully read.
    headers_ms: float = Field(ge=0)
    total_ms: float = Field(ge=0)
    redirect_chain: tuple[str, ...] = ()


class Report(FrozenModel):
    schema_version: Literal[2] = 2
    tool: str = "webgrade"
    tool_version: str
    generated_at: AwareDatetime
    page: PageInfo
    score: ScoreCard
    results: tuple[RuleResult, ...]
    warnings: tuple[Message, ...] = ()
