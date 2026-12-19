"""AnalysisContext: the single read-only view of a page that all rules share.

The HTML is decoded once and parsed once (lazily). Rules must treat ``soup`` as read-only.
Data derived by several rules should be added here as ``cached_property`` so it is computed once.
"""

from collections.abc import Mapping
from functools import cached_property
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from webgrade.models import ResourceKind
from webgrade.source import FetchResult


class AnalysisContext:
    def __init__(
        self,
        page: FetchResult,
        resources: Mapping[ResourceKind, FetchResult] | None = None,
    ) -> None:
        self.page = page
        self._resources = dict(resources or {})

    @property
    def final_url(self) -> str:
        return self.page.final_url

    @property
    def status_code(self) -> int:
        return self.page.status_code

    @property
    def is_https(self) -> bool:
        return urlsplit(self.page.final_url).scheme == "https"

    @cached_property
    def html(self) -> str:
        return self.page.text

    @cached_property
    def soup(self) -> BeautifulSoup:
        return BeautifulSoup(self.html, "html.parser")

    def header(self, name: str) -> str | None:
        return self.page.header(name)

    def header_values(self, name: str) -> tuple[str, ...]:
        return self.page.header_values(name)

    def resource(self, kind: ResourceKind) -> FetchResult | None:
        """Prefetched auxiliary resource (any HTTP status), or None if unavailable.

        Only kinds listed in ``Rule.required_resources`` are prefetched by the engine.
        """
        return self._resources.get(kind)
