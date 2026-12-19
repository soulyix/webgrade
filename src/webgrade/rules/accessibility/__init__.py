from typing import Final

from webgrade.rules.accessibility.aria_sanity import AriaSanityRule
from webgrade.rules.accessibility.duplicate_ids import DuplicateIdsRule
from webgrade.rules.accessibility.form_labels import FormLabelsRule
from webgrade.rules.accessibility.heading_order import HeadingOrderRule
from webgrade.rules.accessibility.html_lang import HtmlLangRule
from webgrade.rules.accessibility.img_alt import ImgAltRule
from webgrade.rules.accessibility.landmarks import LandmarksRule
from webgrade.rules.accessibility.link_button_names import LinkButtonNamesRule
from webgrade.rules.accessibility.viewport import ViewportRule
from webgrade.rules.base import Rule

RULES: Final[tuple[Rule, ...]] = (
    ImgAltRule(),
    HtmlLangRule(),
    FormLabelsRule(),
    LinkButtonNamesRule(),
    HeadingOrderRule(),
    LandmarksRule(),
    ViewportRule(),
    DuplicateIdsRule(),
    AriaSanityRule(),
)
