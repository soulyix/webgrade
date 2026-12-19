from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.best_practices.https import HttpsRule

RULES: Final[tuple[Rule, ...]] = (HttpsRule(),)
