from typing import Final

from webgrade.rules.accessibility.img_alt import ImgAltRule
from webgrade.rules.base import Rule

RULES: Final[tuple[Rule, ...]] = (ImgAltRule(),)
