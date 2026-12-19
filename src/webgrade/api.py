"""Public programmatic entry point; the CLI is a thin adapter over it.

The bundled ``HttpFetcher`` is built for a local CLI user analyzing URLs they chose. It is NOT
hardened for servers handling untrusted URLs (see docs/ARCHITECTURE.md, "Network safety").
"""

from webgrade.config import AnalysisConfig
from webgrade.engine import AnalysisEngine
from webgrade.http_fetcher import HttpFetcher
from webgrade.models import Report
from webgrade.rules.builtin import build_default_registry
from webgrade.rules.registry import RuleRegistry
from webgrade.source import Fetcher


async def analyze(
    url: str,
    config: AnalysisConfig | None = None,
    *,
    registry: RuleRegistry | None = None,
    fetcher: Fetcher | None = None,
) -> Report:
    """Analyze one public page. Creates (and closes) its own ``HttpFetcher`` unless one is given.

    A ``registry`` that is passed is always used, even when empty.

    Raises ``WebGradeError`` subclasses for expected failures.
    """
    cfg = config if config is not None else AnalysisConfig()
    rules = registry if registry is not None else build_default_registry()
    if fetcher is not None:
        return await AnalysisEngine(rules, fetcher, cfg).analyze(url)
    async with HttpFetcher(cfg.http) as http:
        return await AnalysisEngine(rules, http, cfg).analyze(url)
