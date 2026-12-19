from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.seo.title import TitleRule

RULES: Final[tuple[Rule, ...]] = (TitleRule(),)
