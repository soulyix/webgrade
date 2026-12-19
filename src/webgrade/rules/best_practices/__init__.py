from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.best_practices.charset import CharsetRule
from webgrade.rules.best_practices.deprecated_tags import DeprecatedTagsRule
from webgrade.rules.best_practices.doctype import DoctypeRule
from webgrade.rules.best_practices.favicon import FaviconRule
from webgrade.rules.best_practices.http_status import HttpStatusRule
from webgrade.rules.best_practices.https import HttpsRule
from webgrade.rules.best_practices.noopener import NoopenerRule
from webgrade.rules.best_practices.viewport import ViewportRule

RULES: Final[tuple[Rule, ...]] = (
    HttpsRule(),
    DoctypeRule(),
    CharsetRule(),
    ViewportRule(),
    HttpStatusRule(),
    DeprecatedTagsRule(),
    NoopenerRule(),
    FaviconRule(),
)
