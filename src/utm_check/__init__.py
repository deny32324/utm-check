"""utm-check: audit UTM-tagged URLs for analytics hygiene."""

__version__ = "0.1.0"

from .core import audit, check_url, consistency_report, fix_url  # noqa: E402

__all__ = ["audit", "check_url", "consistency_report", "fix_url", "__version__"]
