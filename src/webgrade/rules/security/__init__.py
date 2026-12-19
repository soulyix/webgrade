from typing import Final

from webgrade.rules.base import Rule
from webgrade.rules.security.content_type_options import ContentTypeOptionsRule
from webgrade.rules.security.cookie_flags import CookieFlagsRule
from webgrade.rules.security.csp import CspRule
from webgrade.rules.security.frame_options import FrameOptionsRule
from webgrade.rules.security.hsts import HstsRule
from webgrade.rules.security.permissions_policy import PermissionsPolicyRule
from webgrade.rules.security.referrer_policy import ReferrerPolicyRule
from webgrade.rules.security.server_disclosure import ServerDisclosureRule

RULES: Final[tuple[Rule, ...]] = (
    HstsRule(),
    CspRule(),
    ContentTypeOptionsRule(),
    FrameOptionsRule(),
    ReferrerPolicyRule(),
    PermissionsPolicyRule(),
    CookieFlagsRule(),
    ServerDisclosureRule(),
)
