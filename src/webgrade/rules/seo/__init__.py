from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.seo.canonical import CanonicalRule
from webgrade.rules.seo.meta_description import MetaDescriptionRule
from webgrade.rules.seo.meta_robots import MetaRobotsRule
from webgrade.rules.seo.open_graph import OpenGraphRule
from webgrade.rules.seo.robots_txt import RobotsTxtRule
from webgrade.rules.seo.single_h1 import SingleH1Rule
from webgrade.rules.seo.sitemap_xml import SitemapXmlRule
from webgrade.rules.seo.title import TitleRule

RULES: Final[tuple[Rule, ...]] = (
    TitleRule(),
    MetaDescriptionRule(),
    CanonicalRule(),
    SingleH1Rule(),
    MetaRobotsRule(),
    OpenGraphRule(),
    RobotsTxtRule(),
    SitemapXmlRule(),
)
