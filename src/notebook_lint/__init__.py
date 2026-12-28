"""notebook_lint: a quality checker for scientific Jupyter notebooks.

Public API is re-exported here; everything else is an implementation detail.
"""

from notebook_lint.checks import (
    check_debug_leftovers,
    check_execution_order,
    check_large_outputs,
    check_markdown_ratio,
    check_nbdev_export_sync,
    check_nbdev_marker_format,
    check_stale_outputs,
    run_all_checks,
)
from notebook_lint.model import Finding, Notebook, Severity

__all__ = [
    "Finding",
    "Notebook",
    "Severity",
    "check_debug_leftovers",
    "check_execution_order",
    "check_large_outputs",
    "check_markdown_ratio",
    "check_nbdev_export_sync",
    "check_nbdev_marker_format",
    "check_stale_outputs",
    "run_all_checks",
]

__version__ = "0.2.0"
