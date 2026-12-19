"""HTTP status rule: page should return a 2xx status code."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class HttpStatusRule(Rule):
    """Page returns a successful (2xx) HTTP status code."""

    id = "best-practices.http-status"
    title = "Page returns a successful HTTP status"
    category = Category.BEST_PRACTICES
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        status = ctx.status_code
        is_success = 200 <= status < 300

        metrics = (Metric(name="status_code", value=status),)

        if not is_success:
            if 300 <= status < 400:
                return Finding.warn(
                    Message.of(
                        "best-practices.http-status.redirect",
                        "The page returned a redirect status ({status}).",
                        status=status,
                    ),
                    recommendation=Message.of(
                        "best-practices.http-status.advice-redirect",
                        "Ensure the final URL returns 2xx; avoid redirect chains.",
                    ),
                    metrics=metrics,
                )
            if 400 <= status < 500:
                return Finding.fail(
                    Message.of(
                        "best-practices.http-status.client-error",
                        "The page returned a client error status ({status}).",
                        status=status,
                    ),
                    recommendation=Message.of(
                        "best-practices.http-status.advice-client",
                        "Fix the client error (e.g., 404 Not Found, 403 Forbidden).",
                    ),
                    metrics=metrics,
                )
            # 5xx
            return Finding.fail(
                Message.of(
                    "best-practices.http-status.server-error",
                    "The page returned a server error status ({status}).",
                    status=status,
                ),
                recommendation=Message.of(
                    "best-practices.http-status.advice-server",
                    "Investigate and fix the server error (5xx).",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of(
                "best-practices.http-status.ok",
                "The page returned a successful status code ({status}).",
                status=status,
            ),
            metrics=metrics,
        )
