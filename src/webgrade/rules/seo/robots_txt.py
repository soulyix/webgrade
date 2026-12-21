from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric, ResourceKind
from webgrade.rules.base import Rule


class RobotsTxtRule(Rule):
    """Site has a robots.txt file."""

    id = "seo.robots-txt"
    title = "robots.txt"
    category = Category.SEO
    weight = 1.0
    required_resources = frozenset({ResourceKind.ROBOTS_TXT})

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        robots = ctx.resource(ResourceKind.ROBOTS_TXT)
        metrics = (
            Metric(
                name="robots_txt_status",
                value=robots.status_code if robots else 0,
                unit="status",
            ),
            Metric(
                name="robots_txt_size",
                value=len(robots.body) if robots is not None and robots.status_code < 400 else 0,
                unit="bytes",
            ),
        )

        if robots is None:
            return Finding.warn(
                Message.of(
                    "seo.robots-txt.unavailable",
                    "Could not fetch robots.txt (network error).",
                ),
                recommendation=Message.of(
                    "seo.robots-txt.advice-unavailable",
                    "Ensure robots.txt is accessible at the site root.",
                ),
                metrics=metrics,
            )

        if robots.status_code == 404:
            # Missing robots.txt is a recommendation, not a hard failure
            return Finding.warn(
                Message.of("seo.robots-txt.missing", "The site has no robots.txt (404)."),
                recommendation=Message.of(
                    "seo.robots-txt.advice-missing",
                    "Publish a robots.txt file at the site root to guide crawlers.",
                ),
                metrics=metrics,
            )

        if robots.status_code >= 400:
            return Finding.warn(
                Message.of(
                    "seo.robots-txt.error",
                    "robots.txt returned HTTP {status_code}.",
                    status_code=robots.status_code,
                ),
                recommendation=Message.of(
                    "seo.robots-txt.advice-error",
                    "Ensure robots.txt returns a 2xx status.",
                ),
                metrics=metrics,
            )

        # Check if it's valid (non-empty, reasonable size)
        content = robots.text.strip()
        if not content:
            return Finding.warn(
                Message.of("seo.robots-txt.empty", "robots.txt exists but is empty."),
                recommendation=Message.of(
                    "seo.robots-txt.advice-empty",
                    "Add directives to robots.txt or use 'User-agent: *\nDisallow:' to allow all.",
                ),
                metrics=metrics,
            )

        # Basic sanity check: should have at least a User-agent line
        lines = [
            line.strip()
            for line in content.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        has_user_agent = any(line.lower().startswith("user-agent:") for line in lines)

        if not has_user_agent:
            return Finding.warn(
                Message.of(
                    "seo.robots-txt.no-user-agent",
                    "robots.txt has no User-agent directive.",
                ),
                recommendation=Message.of(
                    "seo.robots-txt.advice-no-user-agent",
                    "Add at least one User-agent directive (e.g., 'User-agent: *').",
                ),
                metrics=metrics,
                evidence=(content[:500],),
            )

        return Finding.passed(
            Message.of(
                "seo.robots-txt.ok",
                "robots.txt is present and has User-agent directives.",
            ),
            metrics=metrics,
            evidence=(content[:500],),
        )
