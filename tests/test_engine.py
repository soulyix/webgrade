import logging
from typing import ClassVar

import pytest

from helpers import FakeFetcher, make_page
from webgrade.config import AnalysisConfig, HttpConfig
from webgrade.context import AnalysisContext
from webgrade.engine import AnalysisEngine
from webgrade.errors import InvalidUrlError, UnsupportedContentError
from webgrade.models import Category, Finding, Message, ResourceKind, Status
from webgrade.rules.base import Rule
from webgrade.rules.best_practices.favicon import FaviconRule
from webgrade.rules.builtin import build_default_registry
from webgrade.rules.registry import RuleRegistry
from webgrade.source import FetchResult
from webgrade.url import normalize_url

URL = "https://example.com/"


class _Seen(Rule):
    """Records the soup object it was given."""

    id = "seo.seen"
    title = "Seen"
    category = Category.SEO
    seen: ClassVar[list[int]] = []

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        self.seen.append(id(ctx.soup))
        return Finding.passed(Message.of(f"{self.id}.ok", "ok"))


class _Crash(Rule):
    id = "seo.crash"
    title = "Crash"
    category = Category.SEO

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        raise RuntimeError("boom")


class _WrongType(Rule):
    id = "seo.wrong-type"
    title = "Wrong type"
    category = Category.SEO

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        return "not a finding"  # type: ignore[return-value]


class _NeedsRobots(Rule):
    id = "seo.robots"
    title = "Robots"
    category = Category.SEO
    required_resources = frozenset({ResourceKind.ROBOTS_TXT})

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        robots = ctx.resource(ResourceKind.ROBOTS_TXT)
        if robots is None:
            return Finding.skip(Message.of("seo.robots.unavailable", "robots.txt unavailable"))
        return Finding.passed(
            Message.of("seo.robots.ok", "robots.txt: HTTP {status}", status=robots.status_code)
        )


def _engine(rules: list[Rule], fetcher: FakeFetcher, **cfg: object) -> AnalysisEngine:
    return AnalysisEngine(RuleRegistry(rules), fetcher, AnalysisConfig(**cfg))


class _ValidatingFetcher(FakeFetcher):
    """Applies the real HTTP layer's URL validation before serving a fake page."""

    async def fetch(self, url: str) -> FetchResult:
        normalized = normalize_url(url)
        return await super().fetch(normalized)


async def test_full_run_with_default_rules() -> None:
    fetcher = FakeFetcher(
        {
            URL: make_page(),
            "https://example.com/robots.txt": make_page(
                "User-agent: *", url="https://example.com/robots.txt", content_type="text/plain"
            ),
            "https://example.com/sitemap.xml": make_page(
                '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',
                url="https://example.com/sitemap.xml",
                content_type="application/xml",
            ),
            "https://example.com/favicon.ico": make_page(
                "fake", url="https://example.com/favicon.ico", content_type="image/x-icon"
            ),
        }
    )
    report = await AnalysisEngine(build_default_registry(), fetcher).analyze("example.com")
    # Main page + robots.txt + sitemap.xml + favicon.ico
    assert set(fetcher.calls) == {
        URL,
        "https://example.com/robots.txt",
        "https://example.com/sitemap.xml",
        "https://example.com/favicon.ico",
    }
    assert [r.rule_id for r in report.results] == sorted(r.rule_id for r in report.results)
    assert {r.category for r in report.results} == set(Category)
    assert report.score.overall is not None
    assert report.page.status_code == 200
    assert report.generated_at.tzinfo is not None


async def test_context_is_parsed_once_and_shared(monkeypatch: pytest.MonkeyPatch) -> None:
    from bs4 import BeautifulSoup

    import webgrade.context as context_module

    builds: list[int] = []
    original = BeautifulSoup

    def counting(*args: object, **kwargs: object) -> object:
        builds.append(1)
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(context_module, "BeautifulSoup", counting)
    _Seen.seen.clear()
    rules = [type(f"S{i}", (_Seen,), {"id": f"seo.seen-{i}"})() for i in range(4)]
    await _engine(rules, FakeFetcher({URL: make_page()})).analyze(URL)
    assert len(builds) == 1
    assert len(set(_Seen.seen)) == 1


async def test_crashing_and_misbehaving_rules_become_error_results() -> None:
    engine = _engine([_Crash(), _WrongType(), _Seen()], FakeFetcher({URL: make_page()}))
    report = await engine.analyze(URL)
    by_id = {r.rule_id: r for r in report.results}
    assert by_id["seo.crash"].status is Status.ERROR
    assert by_id["seo.crash"].message.code == "engine.rule-error"
    assert by_id["seo.crash"].message.text == "Rule crashed: RuntimeError."
    assert by_id["seo.crash"].message.params["error_type"] == "RuntimeError"
    assert by_id["seo.crash"].evidence == ("RuntimeError",)
    from webgrade.locales import render_message

    assert (
        render_message(by_id["seo.crash"].message, "ru")
        == "В правиле произошла ошибка: RuntimeError."  # noqa: RUF001
    )
    assert by_id["seo.wrong-type"].status is Status.ERROR
    assert by_id["seo.seen"].status is Status.PASS
    assert report.score.categories[0].score == 100.0  # ERROR excluded by default
    assert report.score.categories[0].counts[Status.ERROR] == 2


async def test_error_results_add_localized_incomplete_analysis_warning() -> None:
    from webgrade.locales import render_message

    fetcher = FakeFetcher({URL: make_page()})
    report = await _engine([_Crash(), _WrongType(), _Seen()], fetcher).analyze(URL)
    assert [w.code for w in report.warnings] == ["engine.incomplete-analysis"]
    warning = report.warnings[0]
    assert warning.params["errors"] == 2
    assert (
        render_message(warning, "en")
        == "Analysis is incomplete: 2 check(s) ended with an internal error."
    )
    assert (
        render_message(warning, "ru")
        == "Анализ неполный: проверок, завершившихся внутренней ошибкой: 2."
    )
    assert report.score.overall is not None  # errors are excluded, not fatal


async def test_skip_is_not_reported_as_incomplete_analysis() -> None:
    class Skipping(Rule):
        id = "seo.skipping"
        title = "Skipping"
        category = Category.SEO

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            return Finding.skip(Message.of("seo.skipping.skip", "not applicable"))

    report = await _engine([Skipping()], FakeFetcher({URL: make_page()})).analyze(URL)
    assert report.results[0].status is Status.SKIP
    assert report.warnings == ()


async def test_all_error_results_leave_the_overall_score_unavailable() -> None:
    report = await _engine([_Crash()], FakeFetcher({URL: make_page()})).analyze(URL)
    assert report.results[0].status is Status.ERROR
    assert report.score.overall is None
    assert report.score.grade is None
    assert report.score.categories[0].score is None
    assert report.warnings[0].params["errors"] == 1


async def test_only_categories_filter() -> None:
    fetcher = FakeFetcher(
        {
            URL: make_page(),
            "https://example.com/robots.txt": make_page(
                "User-agent: *", url="https://example.com/robots.txt", content_type="text/plain"
            ),
            "https://example.com/sitemap.xml": make_page(
                '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',
                url="https://example.com/sitemap.xml",
                content_type="application/xml",
            ),
        }
    )
    report = await AnalysisEngine(
        build_default_registry(),
        fetcher,
        AnalysisConfig(only_categories=frozenset({Category.SEO})),
    ).analyze(URL)
    seo_rules = [r.rule_id for r in report.results]
    assert all(r.startswith("seo.") for r in seo_rules)
    assert "seo.title" in seo_rules
    assert len(seo_rules) >= 7
    assert [c.category for c in report.score.categories] == [Category.SEO]


async def test_required_resources_are_prefetched_by_engine() -> None:
    robots = make_page(
        "User-agent: *", url="https://example.com/robots.txt", content_type="text/plain"
    )
    fetcher = FakeFetcher({URL: make_page(), "https://example.com/robots.txt": robots})
    report = await _engine([_NeedsRobots()], fetcher).analyze(URL)
    assert fetcher.calls == [URL, "https://example.com/robots.txt"]
    assert report.results[0].status is Status.PASS


async def test_resource_failure_is_a_warning_not_an_error() -> None:
    report = await _engine([_NeedsRobots()], FakeFetcher({URL: make_page()})).analyze(URL)
    assert report.results[0].status is Status.SKIP
    assert [w.code for w in report.warnings] == ["engine.resource-unavailable"]
    assert report.warnings[0].params["resource"] == "robots.txt"


async def test_resources_not_fetched_when_no_rule_needs_them() -> None:
    fetcher = FakeFetcher({URL: make_page()})
    await _engine([_Seen()], fetcher).analyze(URL)
    assert fetcher.calls == [URL]


async def test_favicon_resource_kind_prefetch() -> None:
    class _NeedsFavicon(Rule):
        id = "seo.favicon"
        title = "Favicon"
        category = Category.SEO
        required_resources = frozenset({ResourceKind.FAVICON})

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            favicon = ctx.resource("favicon")  # string key now
            if favicon is None:
                return Finding.skip(Message.of("seo.favicon.unavailable", "favicon unavailable"))
            return Finding.passed(
                Message.of("seo.favicon.ok", "favicon: HTTP {status}", status=favicon.status_code)
            )

    # Test with default /favicon.ico (no favicon link in HTML)
    favicon = make_page("", url="https://example.com/favicon.ico", content_type="image/x-icon")
    fetcher = FakeFetcher({URL: make_page(), "https://example.com/favicon.ico": favicon})
    report = await _engine([_NeedsFavicon()], fetcher).analyze(URL)
    assert fetcher.calls == [URL, "https://example.com/favicon.ico"]
    assert report.results[0].status is Status.PASS

    # Test with custom favicon href declared in HTML
    class _NeedsCustomFavicon(Rule):
        id = "seo.custom-favicon"
        title = "Custom Favicon"
        category = Category.SEO
        required_resources = frozenset({ResourceKind.FAVICON})

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            favicon = ctx.resource("favicon")
            if favicon is None:
                return Finding.skip(
                    Message.of("seo.custom-favicon.unavailable", "favicon unavailable")
                )
            return Finding.passed(
                Message.of(
                    "seo.custom-favicon.ok", "favicon: HTTP {status}", status=favicon.status_code
                )
            )

    custom_favicon = make_page(
        "", url="https://example.com/custom.ico", content_type="image/x-icon"
    )
    html_with_custom = (
        '<!doctype html><html><head><link rel="icon" href="/custom.ico"><title>T</title></head>'
        "<body></body></html>"
    )
    fetcher = FakeFetcher(
        {URL: make_page(html_with_custom), "https://example.com/custom.ico": custom_favicon}
    )
    report = await _engine([_NeedsCustomFavicon()], fetcher).analyze(URL)
    assert fetcher.calls == [URL, "https://example.com/custom.ico"]
    assert report.results[0].status is Status.PASS


async def test_favicon_data_uri_is_embedded_and_not_fetched() -> None:
    html = (
        '<!doctype html><html><head><link rel="icon" '
        'href="data:image/svg+xml,%3Csvg%3E%3C/svg%3E"><title>T</title></head>'
        "<body></body></html>"
    )
    fetcher = _ValidatingFetcher({URL: make_page(html)})
    report = await _engine([FaviconRule()], fetcher).analyze(URL)
    assert fetcher.calls == [URL]
    assert report.warnings == ()
    result = report.results[0]
    assert result.status is Status.PASS
    assert result.message.code == "best-practices.favicon.ok"
    metrics = {m.name: m.value for m in result.metrics}
    assert metrics["favicon_checked"] is True
    assert metrics["favicon_accessible"] is True


@pytest.mark.parametrize(
    "href",
    [
        "data:image/png;base64,",
        "data:text/plain,hello",
        "data:image/png;base64,!!!",
    ],
)
async def test_invalid_favicon_data_uri_is_not_fetched_or_passing(href: str) -> None:
    html = (
        '<!doctype html><html><head><link rel="icon" '
        f'href="{href}"><title>T</title></head><body></body></html>'
    )
    fetcher = _ValidatingFetcher({URL: make_page(html)})
    report = await _engine([FaviconRule()], fetcher).analyze(URL)
    assert fetcher.calls == [URL]
    assert report.warnings == ()
    result = report.results[0]
    assert result.status is Status.WARN
    assert result.message.code == "best-practices.favicon.invalid-data"


@pytest.mark.parametrize(
    "href",
    [
        "javascript:alert(1)",
        "ftp://example.com/favicon.ico",
        "http://[",
    ],
)
async def test_unsupported_or_malformed_favicon_url_does_not_abort(href: str) -> None:
    html = (
        '<!doctype html><html><head><link rel="icon" '
        f'href="{href}"><title>T</title></head><body></body></html>'
    )
    fetcher = _ValidatingFetcher({URL: make_page(html)})
    report = await _engine([FaviconRule()], fetcher).analyze(URL)
    assert fetcher.calls == [URL]
    assert [w.code for w in report.warnings] == ["engine.resource-unavailable"]
    assert report.warnings[0].params["resource"] == "favicon.ico"
    result = report.results[0]
    assert result.status is Status.WARN
    assert result.message.code == "best-practices.favicon.unchecked"


async def test_favicon_rejected_by_url_validation_is_a_warning() -> None:
    html = (
        '<!doctype html><html><head><link rel="icon" '
        'href="http://127.0.0.1/favicon.ico"><title>T</title></head>'
        "<body></body></html>"
    )
    fetcher = _ValidatingFetcher({URL: make_page(html)})
    report = await _engine([FaviconRule()], fetcher).analyze(URL)
    assert fetcher.calls == [URL]
    assert [w.code for w in report.warnings] == ["engine.resource-unavailable"]
    assert report.warnings[0].params["reason"] == "invalid_url"
    assert report.results[0].status is Status.WARN
    assert report.results[0].message.code == "best-practices.favicon.unchecked"


async def test_non_html_page_is_rejected() -> None:
    page = make_page("{}", content_type="application/json")
    with pytest.raises(UnsupportedContentError):
        await _engine([_Seen()], FakeFetcher({URL: page})).analyze(URL)


async def test_invalid_url_is_rejected_before_any_request() -> None:
    fetcher = FakeFetcher({})
    with pytest.raises(InvalidUrlError):
        await _engine([_Seen()], fetcher).analyze("ftp://example.com")
    with pytest.raises(InvalidUrlError):
        await _engine([_Seen()], fetcher).analyze("http://127.0.0.1/")
    assert fetcher.calls == []


async def test_http_error_status_is_analyzed_with_warning() -> None:
    report = await _engine([_Seen()], FakeFetcher({URL: make_page(status=404)})).analyze(URL)
    assert report.page.status_code == 404
    assert [w.code for w in report.warnings] == ["engine.http-status"]
    assert report.warnings[0].params["status_code"] == 404


async def test_private_hosts_allowed_through_config() -> None:
    url = "http://127.0.0.1:8000/"
    cfg = AnalysisConfig(http=HttpConfig(allow_private_hosts=True))
    report = await AnalysisEngine(
        RuleRegistry([_Seen()]), FakeFetcher({url: make_page(url=url)}), cfg
    ).analyze(url)
    assert report.page.final_url == url


# ---- overall deadline -----------------------------------------------------------------------
class _SlowFetcher:
    async def fetch(self, url: str):  # type: ignore[no-untyped-def]
        import asyncio

        await asyncio.sleep(5)


async def test_deadline_interrupts_a_slow_fetch() -> None:
    import time

    from webgrade.errors import AnalysisTimeoutError

    engine = AnalysisEngine(RuleRegistry([_Seen()]), _SlowFetcher(), AnalysisConfig(deadline_s=0.1))
    started = time.monotonic()
    with pytest.raises(AnalysisTimeoutError, match="deadline"):
        await engine.analyze(URL)
    assert time.monotonic() - started < 2


async def test_deadline_is_checked_between_rules() -> None:
    import time

    from webgrade.errors import AnalysisTimeoutError

    class Slow(_Seen):
        id = "seo.a-slow"

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            time.sleep(0.2)  # CPU-bound rule: cannot be interrupted, only followed by a check
            return Finding.passed(Message.of("seo.a-slow.ok", "ok"))

    ran: list[str] = []

    class After(_Seen):
        id = "seo.b-after"

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            ran.append(self.id)
            return Finding.passed(Message.of("seo.b-after.ok", "ok"))

    engine = AnalysisEngine(
        RuleRegistry([Slow(), After()]),
        FakeFetcher({URL: make_page()}),
        AnalysisConfig(deadline_s=0.1),
    )
    with pytest.raises(AnalysisTimeoutError):
        await engine.analyze(URL)
    assert ran == []


async def test_deadline_checked_after_last_rule() -> None:
    """Deadline should be enforced even after the last rule completes."""
    import time

    from webgrade.errors import AnalysisTimeoutError

    class VerySlow(_Seen):
        id = "seo.very-slow"

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            time.sleep(0.2)  # Only rule, takes longer than deadline
            return Finding.passed(Message.of("seo.very-slow.ok", "ok"))

    engine = AnalysisEngine(
        RuleRegistry([VerySlow()]),
        FakeFetcher({URL: make_page()}),
        AnalysisConfig(deadline_s=0.1),
    )
    with pytest.raises(AnalysisTimeoutError):
        await engine.analyze(URL)


async def test_generous_deadline_does_not_interfere() -> None:
    report = await _engine([_Seen()], FakeFetcher({URL: make_page()}), deadline_s=60).analyze(URL)
    assert report.results[0].status is Status.PASS


async def test_fetcher_timeout_is_not_mistaken_for_the_deadline() -> None:
    from webgrade.errors import AnalysisTimeoutError, FetchTimeoutError

    class Timeouts:
        async def fetch(self, url: str):  # type: ignore[no-untyped-def]
            raise FetchTimeoutError("socket timed out")

    engine = AnalysisEngine(RuleRegistry([_Seen()]), Timeouts(), AnalysisConfig(deadline_s=30))
    with pytest.raises(FetchTimeoutError) as info:
        await engine.analyze(URL)
    assert not isinstance(info.value, AnalysisTimeoutError)


# ---- message-code enforcement ---------------------------------------------------------------
async def test_rule_with_foreign_message_code_becomes_error_result() -> None:
    class Wrong(_Seen):
        id = "seo.wrong-code"

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            return Finding.passed(Message.of("seo.other.ok", "ok"))

    report = await _engine([Wrong()], FakeFetcher({URL: make_page()})).analyze(URL)
    assert report.results[0].status is Status.ERROR
    assert report.results[0].message.text == "Rule crashed: ValueError."
    assert report.results[0].evidence == ("ValueError",)


async def test_recommendation_code_is_also_namespaced() -> None:
    class Wrong(_Seen):
        id = "seo.wrong-rec"

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            return Finding.warn(
                Message.of("seo.wrong-rec.warn", "w"),
                recommendation=Message.of("elsewhere.advice", "r"),
            )

    report = await _engine([Wrong()], FakeFetcher({URL: make_page()})).analyze(URL)
    assert report.results[0].status is Status.ERROR


async def test_page_info_has_split_timings() -> None:
    report = await _engine([_Seen()], FakeFetcher({URL: make_page()})).analyze(URL)
    assert report.page.headers_ms == 1.0
    assert report.page.total_ms == 2.0
    assert "elapsed_ms" not in report.page.model_dump()


async def test_rule_crash_keeps_secrets_out_of_evidence_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A crashing rule must not leak exception text (URLs, tokens, page data) into
    the report evidence or into debug logs."""
    secret = "secret=token-abc-def-ghi"

    class _Boom(Rule):
        id = "security.boom"
        title = "Boom"
        category = Category.SECURITY

        def evaluate(self, ctx: AnalysisContext) -> Finding:
            raise RuntimeError(secret)

    engine = _engine([_Boom()], FakeFetcher({URL: make_page()}))
    with caplog.at_level(logging.DEBUG, logger="webgrade.engine"):
        report = await engine.analyze(URL)

    result = report.results[0]
    assert result.status is Status.ERROR
    assert result.evidence == ("RuntimeError",)
    assert secret not in str(result.evidence)
    for record in caplog.records:
        assert secret not in record.getMessage()
        assert record.exc_info is None
