from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.performance.cache_headers import CacheHeadersRule
from webgrade.rules.performance.compression import CompressionRule
from webgrade.rules.performance.html_size import HtmlSizeRule
from webgrade.rules.performance.inline_size import InlineSizeRule
from webgrade.rules.performance.lazy_loading import LazyLoadingRule
from webgrade.rules.performance.render_blocking import RenderBlockingRule
from webgrade.rules.performance.response_timing import ResponseTimingRule
from webgrade.rules.performance.subresource_count import SubresourceCountRule

RULES: Final[tuple[Rule, ...]] = (
    CompressionRule(),
    ResponseTimingRule(),
    HtmlSizeRule(),
    RenderBlockingRule(),
    LazyLoadingRule(),
    CacheHeadersRule(),
    SubresourceCountRule(),
    InlineSizeRule(),
)
