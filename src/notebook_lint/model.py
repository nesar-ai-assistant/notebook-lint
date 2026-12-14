"""Core data model for notebook_lint.

This module has no dependency on the Jupyter / nbformat stack: a notebook is
just the parsed JSON dict, and we read the handful of fields we care about by
hand. That keeps notebook_lint installable with zero third-party dependencies.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Severity(str, Enum):
    """How serious a finding is."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Finding:
    """A single issue reported by a check.

    Attributes:
        check: The name of the check that produced this finding
            (e.g. ``"execution_order"``).
        severity: How serious the finding is.
        message: A human-readable description of the problem.
        cell_index: The zero-based index of the offending cell, if any.
    """

    check: str
    severity: Severity
    message: str
    cell_index: int | None = None

    def format(self) -> str:
        """Render as a single human-readable line."""
        where = f"cell {self.cell_index}" if self.cell_index is not None else "notebook"
        return f"[{self.severity.value.upper()}] {self.check} ({where}): {self.message}"


@dataclass
class Notebook:
    """A minimal, read-only view over a parsed ``.ipynb`` file.

    Attributes:
        path: Filesystem path the notebook was loaded from.
        raw: The parsed JSON document, kept verbatim for checks that need
            fields this wrapper does not expose directly.
        cells: The ``cells`` list from the notebook JSON.
    """

    path: Path
    raw: dict[str, Any]
    cells: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_path(cls, path: str | Path) -> Notebook:
        """Load and parse a notebook from disk.

        Args:
            path: Path to a ``.ipynb`` file.

        Returns:
            The parsed :class:`Notebook`.

        Raises:
            FileNotFoundError: If ``path`` does not exist.
            json.JSONDecodeError: If the file is not valid JSON.
        """
        p = Path(path)
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls(path=p, raw=raw, cells=list(raw.get("cells", [])))

    def code_cells(self) -> list[dict[str, Any]]:
        """Return only the code cells, in document order."""
        return [c for c in self.cells if c.get("cell_type") == "code"]

    def markdown_cells(self) -> list[dict[str, Any]]:
        """Return only the markdown cells, in document order."""
        return [c for c in self.cells if c.get("cell_type") == "markdown"]

    @staticmethod
    def source_text(cell: dict[str, Any]) -> str:
        """Join a cell's ``source`` field (list[str] or str) into one string."""
        src = cell.get("source", "")
        if isinstance(src, list):
            return "".join(src)
        return str(src)
