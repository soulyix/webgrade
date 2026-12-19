import pytest

from helpers import FakeFetcher, make_page
from webgrade.api import analyze
from webgrade.config import AnalysisConfig, HttpConfig
from webgrade.models import Category
from webgrade.rules.registry import RuleRegistry

URL = "https://example.com/"


async def test_empty_custom_registry_is_not_replaced_by_the_default() -> None:
    fetcher = FakeFetcher({URL: make_page()})
    report = await analyze(URL, registry=RuleRegistry(), fetcher=fetcher)
    assert report.results == ()
    assert report.score.overall is None
    assert report.score.categories == ()


async def test_default_registry_used_when_none_given() -> None:
    report = await analyze(URL, fetcher=FakeFetcher({URL: make_page()}))
    assert {r.category for r in report.results} == set(Category)


async def test_explicit_default_config_is_respected() -> None:
    config = AnalysisConfig(http=HttpConfig(allow_private_hosts=True))
    url = "http://127.0.0.1:1/"
    report = await analyze(url, config, fetcher=FakeFetcher({url: make_page(url=url)}))
    assert report.page.final_url == url


async def test_empty_registry_with_only_filter_still_works() -> None:
    config = AnalysisConfig(only_categories=frozenset({Category.SEO}))
    report = await analyze(
        URL, config, registry=RuleRegistry(), fetcher=FakeFetcher({URL: make_page()})
    )
    assert report.results == ()


@pytest.mark.parametrize("registry_len", [0])
def test_empty_registry_is_falsy_which_is_why_identity_checks_matter(registry_len: int) -> None:
    assert not RuleRegistry()  # regression guard for the `registry or default` bug
