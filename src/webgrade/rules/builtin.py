"""Built-in rule set. Every rule is listed explicitly: no import-time magic, no global state."""

from webgrade.rules.accessibility import RULES as ACCESSIBILITY_RULES
from webgrade.rules.best_practices import RULES as BEST_PRACTICES_RULES
from webgrade.rules.performance import RULES as PERFORMANCE_RULES
from webgrade.rules.registry import RuleRegistry
from webgrade.rules.security import RULES as SECURITY_RULES
from webgrade.rules.seo import RULES as SEO_RULES


def build_default_registry() -> RuleRegistry:
    """A fresh registry with all built-in rules."""
    return RuleRegistry(
        [
            *SEO_RULES,
            *ACCESSIBILITY_RULES,
            *PERFORMANCE_RULES,
            *SECURITY_RULES,
            *BEST_PRACTICES_RULES,
        ]
    )
