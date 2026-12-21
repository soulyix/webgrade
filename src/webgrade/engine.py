"""Analysis Engine: orchestrates fetch -> context -> rules -> scoring -> Report.

The whole run is bounded by ``AnalysisConfig.deadline_s``. Network timeouts and the request
budget remain the fetcher's responsibility.

Depends only on contracts (``Fetcher``, ``RuleRegistry``); knows nothing about the CLI,
the concrete HTTP client, or report formats.
"""

import asyncio
import logging
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from urllib.parse import urlsplit

from webgrade import __version__
from webgrade.config import AnalysisConfig
from webgrade.context import AnalysisContext, extract_favicon_url
from webgrade.errors import (
    AnalysisTimeoutError,
    FetchError,
    InvalidUrlError,
    UnsupportedContentError,
)
from webgrade.models import (
    Finding,
    Message,
    PageInfo,
    Report,
    ResourceKind,
    RuleResult,
    Status,
)
from webgrade.rules.base import Rule
from webgrade.rules.registry import RuleRegistry
from webgrade.scoring import ScoringEngine
from webgrade.source import Fetcher, FetchResult
from webgrade.url import normalize_url, origin

logger = logging.getLogger(__name__)


class AnalysisEngine:
    def __init__(
        self,
        registry: RuleRegistry,
        fetcher: Fetcher,
        config: AnalysisConfig | None = None,
        scoring: ScoringEngine | None = None,
    ) -> None:
        self._registry = registry
        self._fetcher = fetcher
        self._config = config if config is not None else AnalysisConfig()
        self._scoring = scoring if scoring is not None else ScoringEngine(self._config.scoring)

    async def analyze(self, url: str) -> Report:
        cfg = self._config
        requested = normalize_url(url, allow_private_hosts=cfg.http.allow_private_hosts)
        rules = self._registry.select(cfg.only_categories)
        logger.debug("selected %d rule(s)", len(rules))

        loop = asyncio.get_running_loop()
        deadline_at = loop.time() + cfg.deadline_s
        try:
            async with asyncio.timeout_at(deadline_at):
                return await self._analyze(requested, rules, deadline_at)
        except TimeoutError as exc:
            if loop.time() < deadline_at:
                raise  # not our deadline
            raise _deadline_error(cfg.deadline_s) from exc

    async def _analyze(self, requested: str, rules: Sequence[Rule], deadline_at: float) -> Report:
        page = await self._fetcher.fetch(requested)
        if not page.is_html:
            raise UnsupportedContentError(
                f"Expected an HTML page, but the server returned '{page.media_type}'"
            )

        warnings: list[Message] = []
        if page.status_code >= 400:
            warnings.append(
                Message.of(
                    "engine.http-status",
                    "Page responded with HTTP {status_code}.",
                    status_code=page.status_code,
                )
            )
        resources = await self._fetch_resources(page, rules, warnings)

        ctx = AnalysisContext(page, resources)
        loop = asyncio.get_running_loop()
        results: list[RuleResult] = []
        for rule in rules:
            if loop.time() >= deadline_at:  # a running rule cannot be interrupted
                raise _deadline_error(self._config.deadline_s)
            results.append(_run_rule(rule, ctx))
        # Check deadline after all rules complete (last rule may have taken long)
        if loop.time() >= deadline_at:
            raise _deadline_error(self._config.deadline_s)
        error_count = sum(1 for result in results if result.status is Status.ERROR)
        if error_count:
            warnings.append(
                Message.of(
                    "engine.incomplete-analysis",
                    "Analysis is incomplete: {errors} check(s) ended with an internal error.",
                    errors=error_count,
                )
            )
        return Report(
            tool_version=__version__,
            generated_at=datetime.now(UTC),
            page=PageInfo(
                requested_url=page.requested_url,
                final_url=page.final_url,
                status_code=page.status_code,
                content_type=page.header("content-type"),
                size_bytes=len(page.body),
                transfer_bytes=page.transfer_bytes,
                headers_ms=page.headers_ms,
                total_ms=page.total_ms,
                redirect_chain=page.redirect_chain,
            ),
            score=self._scoring.score(results),
            results=tuple(results),
            warnings=tuple(warnings),
        )

    async def _fetch_resources(
        self, page: FetchResult, rules: Sequence[Rule], warnings: list[Message]
    ) -> dict[str, FetchResult]:
        """Fetch auxiliary resources declared by rules.

        For FAVICON, we parse the HTML to find the declared href and fetch that
        instead of the fixed /favicon.ico path.
        """
        kinds = sorted({kind for rule in rules for kind in rule.required_resources})
        if not kinds:
            return {}

        base = origin(page.final_url)

        # Determine favicon URL if any rule needs it. Embedded data: icons need no
        # network request; unsupported or malformed URLs become a warning.
        favicon_url: str | None = None
        favicon_error: str | None = None
        favicon_embedded = False
        if ResourceKind.FAVICON in kinds:
            try:
                candidate = extract_favicon_url(page.text, page.final_url)
                scheme = urlsplit(candidate).scheme.lower()
            except ValueError:
                favicon_error = InvalidUrlError.code
            else:
                if scheme == "data":
                    favicon_embedded = True
                elif scheme in ("http", "https"):
                    favicon_url = candidate
                else:
                    favicon_error = InvalidUrlError.code

        async def load(kind: ResourceKind) -> tuple[str, FetchResult | None, Message | None]:
            """Returns (resource_key, result, error)."""
            key = "favicon" if kind is ResourceKind.FAVICON else kind.value
            if kind is ResourceKind.FAVICON:
                if favicon_error is not None:
                    return key, None, _resource_unavailable(kind, favicon_error)
                if favicon_embedded:
                    return key, None, None
            try:
                target = (
                    favicon_url
                    if kind is ResourceKind.FAVICON and favicon_url is not None
                    else base + kind.path
                )
                return key, await self._fetcher.fetch(target), None
            except (FetchError, InvalidUrlError) as exc:  # auxiliary resources are best-effort
                return key, None, _resource_unavailable(kind, exc.code)

        outcomes = await asyncio.gather(*(load(kind) for kind in kinds))
        resources: dict[str, FetchResult] = {}
        for resource_key, result, error in outcomes:
            if result is not None:
                resources[resource_key] = result
            if error is not None:
                warnings.append(error)
        return resources


def _resource_unavailable(kind: ResourceKind, reason: str) -> Message:
    return Message.of(
        "engine.resource-unavailable",
        "Could not fetch {resource}: {reason}",
        resource=kind.value,
        reason=reason,
    )


def _deadline_error(deadline_s: float) -> AnalysisTimeoutError:
    return AnalysisTimeoutError(f"Analysis exceeded the overall deadline of {deadline_s:g}s")


def _check_codes(rule: Rule, finding: Finding) -> None:
    """Message codes are namespaced by rule id so translation catalogs stay unambiguous."""
    prefix = f"{rule.id}."
    for message in (finding.message, finding.recommendation):
        if message is not None and not message.code.startswith(prefix):
            raise ValueError(f"message code '{message.code}' must start with '{prefix}'")


def _run_rule(rule: Rule, ctx: AnalysisContext) -> RuleResult:
    started = time.perf_counter()
    try:
        finding = rule.evaluate(ctx)
        if not isinstance(finding, Finding):
            raise TypeError(f"evaluate() must return Finding, got {type(finding).__name__}")
        _check_codes(rule, finding)
    except Exception as exc:  # a faulty rule must never abort the analysis
        # Never log the traceback (it may hold local variables such as URLs or page
        # data) and never put the exception text into evidence: reports are serialized
        # and may be shared. Only the exception type name is safe to surface.
        logger.debug("rule %s crashed: %s", rule.id, type(exc).__name__)
        finding = Finding(
            status=Status.ERROR,
            message=Message.of(
                "engine.rule-error",
                "Rule crashed: {error_type}.",
                error_type=type(exc).__name__,
            ),
            evidence=(type(exc).__name__,),
        )
    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    logger.debug("rule %s -> %s (%.3f ms)", rule.id, finding.status.value, duration_ms)
    return RuleResult(
        rule_id=rule.id,
        title=rule.title,
        category=rule.category,
        weight=rule.weight,
        status=finding.status,
        message=finding.message,
        recommendation=finding.recommendation,
        metrics=finding.metrics,
        evidence=finding.evidence,
        duration_ms=duration_ms,
    )
