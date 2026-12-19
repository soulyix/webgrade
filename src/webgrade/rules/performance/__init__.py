from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.performance.compression import CompressionRule

RULES: Final[tuple[Rule, ...]] = (CompressionRule(),)
