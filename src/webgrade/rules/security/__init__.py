from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.security.hsts import HstsRule

RULES: Final[tuple[Rule, ...]] = (HstsRule(),)
