import re
from typing import ClassVar, Final

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

_MAX_AGE: Final = re.compile(r"max-age\s*=\s*\"?(\d+)\"?", re.IGNORECASE)
_SECONDS_PER_DAY: Final = 86_400


class HstsRule(Rule):
    """HTTPS pages should send Strict-Transport-Security with a long max-age."""

    id = "security.hsts"
    title = "Strict-Transport-Security header is set"
    category = Category.SECURITY
    weight = 2.0

    _RECOMMENDED_MAX_AGE: ClassVar[int] = 15_552_000  # 180 days

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        if not ctx.is_https:
            return Finding.skip(
                Message.of(
                    "security.hsts.not-https", "HSTS only applies to pages served over HTTPS."
                )
            )
        values = ctx.header_values("strict-transport-security")
        advice = Message.of(
            "security.hsts.advice",
            "Send 'Strict-Transport-Security: max-age=31536000; includeSubDomains'.",
        )
        if not values:
            return Finding.fail(
                Message.of(
                    "security.hsts.missing", "The Strict-Transport-Security header is missing."
                ),
                recommendation=advice,
            )
        value = values[0]
        match = _MAX_AGE.search(value)
        if match is None:
            return Finding.fail(
                Message.of(
                    "security.hsts.invalid", "The HSTS header has no valid max-age directive."
                ),
                recommendation=advice,
                evidence=(value,),
            )
        max_age = int(match.group(1))
        lowered = value.lower()
        metrics = (
            Metric(name="max_age", value=max_age, unit="seconds"),
            Metric(name="include_subdomains", value="includesubdomains" in lowered),
            Metric(name="preload", value="preload" in lowered),
        )
        if max_age == 0:
            return Finding.fail(
                Message.of(
                    "security.hsts.disabled", "HSTS max-age is 0, which disables the policy."
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(value,),
            )
        if max_age < self._RECOMMENDED_MAX_AGE:
            return Finding.warn(
                Message.of(
                    "security.hsts.short",
                    "HSTS max-age is {max_age} seconds, below the recommended "
                    "{recommended_days} days.",
                    max_age=max_age,
                    recommended_days=self._RECOMMENDED_MAX_AGE // _SECONDS_PER_DAY,
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(value,),
            )
        return Finding.passed(
            Message.of(
                "security.hsts.ok", "HSTS is enabled with max-age={max_age}.", max_age=max_age
            ),
            metrics=metrics,
            evidence=(value,),
        )
