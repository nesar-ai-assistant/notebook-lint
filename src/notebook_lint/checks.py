"""Quality checks for scientific Jupyter notebooks.

Each ``check_*`` function takes a :class:`~notebook_lint.model.Notebook` and
returns a list of :class:`~notebook_lint.model.Finding`. Checks are pure
functions with no side effects, so they are trivially testable and composable
via :func:`run_all_checks`.
"""

from __future__ import annotations

import re
from pathlib import Path

from notebook_lint.model import Finding, Notebook, Severity

# Patterns that usually indicate debugging leftovers rather than intentional
# narrative code in a notebook meant to be read or re-run by someone else.
_DEBUG_PATTERNS = (
    re.compile(r"^\s*breakpoint\(\)\s*$", re.MULTILINE),
    re.compile(r"^\s*import\s+pdb\b"),
    re.compile(r"\bpdb\.set_trace\(\)"),
    re.compile(r"^\s*%debug\b", re.MULTILINE),
)

_LARGE_OUTPUT_BYTES_DEFAULT = 200_000


def check_execution_order(nb: Notebook) -> list[Finding]:
    """Flag code cells whose ``execution_count`` is out of document order.

    A notebook that was run top-to-bottom before being saved has strictly
    increasing execution counts. Gaps are fine (cells can be skipped on
    re-run), but a *decrease*, or any executed cell preceding an unexecuted
    one that is itself followed by executed cells, means the notebook's
    saved outputs do not reflect a single clean top-to-bottom run -- a
    common source of "works on my machine" notebooks.
    """
    findings: list[Finding] = []
    last_count: int | None = None
    for idx, cell in enumerate(nb.code_cells()):
        count = cell.get("execution_count")
        if count is None:
            continue
        if last_count is not None and count < last_count:
            findings.append(
                Finding(
                    check="execution_order",
                    severity=Severity.WARNING,
                    message=(
                        f"execution_count {count} follows {last_count}; "
                        "notebook outputs likely do not reflect a single "
                        "top-to-bottom run"
                    ),
                    cell_index=idx,
                )
            )
        last_count = count
    return findings


def check_debug_leftovers(nb: Notebook) -> list[Finding]:
    """Flag debugger breakpoints / ``pdb`` imports left in committed cells."""
    findings: list[Finding] = []
    for idx, cell in enumerate(nb.code_cells()):
        text = Notebook.source_text(cell)
        for pattern in _DEBUG_PATTERNS:
            if pattern.search(text):
                findings.append(
                    Finding(
                        check="debug_leftovers",
                        severity=Severity.ERROR,
                        message=(
                            f"debugger artifact matching {pattern.pattern!r} "
                            "found in cell source"
                        ),
                        cell_index=idx,
                    )
                )
                break
    return findings


def check_stale_outputs(nb: Notebook) -> list[Finding]:
    """Flag code cells that carry output but no ``execution_count``.

    This happens when a cell's outputs were hand-edited or copy-pasted from
    elsewhere rather than produced by actually running the cell, or when the
    notebook was saved after ``Cell > All Output > Clear`` was applied
    inconsistently.
    """
    findings: list[Finding] = []
    for idx, cell in enumerate(nb.code_cells()):
        has_output = bool(cell.get("outputs"))
        if has_output and cell.get("execution_count") is None:
            findings.append(
                Finding(
                    check="stale_outputs",
                    severity=Severity.WARNING,
                    message="cell has outputs but execution_count is null (not freshly executed)",
                    cell_index=idx,
                )
            )
    return findings


def check_large_outputs(
    nb: Notebook, max_bytes: int = _LARGE_OUTPUT_BYTES_DEFAULT
) -> list[Finding]:
    """Flag cells whose serialized output exceeds ``max_bytes``.

    Large embedded outputs (giant arrays printed as text, huge base64 images)
    bloat the notebook file and make diffs unreadable; they are usually
    better saved as separate artifact files referenced from the notebook.
    """
    findings: list[Finding] = []
    for idx, cell in enumerate(nb.code_cells()):
        outputs = cell.get("outputs") or []
        size = sum(len(str(o)) for o in outputs)
        if size > max_bytes:
            findings.append(
                Finding(
                    check="large_outputs",
                    severity=Severity.INFO,
                    message=(
                        f"cell output is ~{size} bytes (> {max_bytes}); "
                        "consider saving as an artifact file"
                    ),
                    cell_index=idx,
                )
            )
    return findings


def check_markdown_ratio(nb: Notebook, min_ratio: float = 0.1) -> list[Finding]:
    """Flag notebooks with too little narrative (markdown) content.

    A "walkthrough" notebook meant for others to read should explain what
    it's doing. This is a coarse heuristic (markdown cells / total cells),
    not a substitute for review, but it catches notebooks that are 100%
    code with zero explanation.
    """
    total = len(nb.cells)
    if total == 0:
        return []
    md = len(nb.markdown_cells())
    ratio = md / total
    if ratio < min_ratio:
        return [
            Finding(
                check="markdown_ratio",
                severity=Severity.INFO,
                message=(
                    f"only {md}/{total} cells ({ratio:.0%}) are markdown; "
                    f"expected at least {min_ratio:.0%} narrative content"
                ),
            )
        ]
    return []


def check_nbdev_export_sync(nb: Notebook, library_root: str | Path | None) -> list[Finding]:
    """Flag ``#| export`` cells whose code is not reflected in the library.

    nbdev-style projects (e.g. watercolor, CosmoHydro-adjacent repos) treat
    notebooks as the source of truth and generate a Python package from
    cells tagged ``#| export``. If a tagged cell defines a function or class
    that cannot be found anywhere under ``library_root``, the library is
    stale relative to the notebook -- the exact failure mode behind
    nbdev's "Notebooks and library are not in sync. Please run
    nbdev-export." CI error.

    This is a best-effort textual check (regex, not an AST/import diff), so
    it is deliberately conservative: it only flags a definition name as
    missing if it does not appear *anywhere* in the library tree.

    Args:
        nb: The notebook to check.
        library_root: Directory containing the generated library source. If
            ``None``, the check is skipped (returns no findings) -- some
            notebooks are not nbdev-exported at all.
    """
    if library_root is None:
        return []
    root = Path(library_root)
    if not root.is_dir():
        return [
            Finding(
                check="nbdev_export_sync",
                severity=Severity.WARNING,
                message=f"library_root {root} does not exist; cannot verify export sync",
            )
        ]

    library_text = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore") for p in root.rglob("*.py")
    )

    def_pattern = re.compile(r"^\s*(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
    export_marker = re.compile(r"#\s*\|\s*export\b")

    findings: list[Finding] = []
    for idx, cell in enumerate(nb.code_cells()):
        text = Notebook.source_text(cell)
        if not export_marker.search(text):
            continue
        for line in text.splitlines():
            m = def_pattern.match(line)
            if m and m.group(1) not in library_text:
                findings.append(
                    Finding(
                        check="nbdev_export_sync",
                        severity=Severity.ERROR,
                        message=(
                            f"cell is tagged '#| export' and defines '{m.group(1)}', "
                            f"but that name was not found under {root}; "
                            "library is stale -- run nbdev export"
                        ),
                        cell_index=idx,
                    )
                )
    return findings


_MARKER_RE = re.compile(r"^#\s*%%\s+(\S+)\s+(.+?)\s*$", re.MULTILINE)
_AUTOGEN_RE = re.compile(r"#\s*AUTOGENERATED!.*File to edit:\s*(\S+)")
_HEX_ID_RE = re.compile(r"^#[0-9a-f]{8,}$")


def _library_files_for(nb: Notebook, root: Path) -> list[Path]:
    """Return library modules generated from this notebook (via their header)."""
    files: list[Path] = []
    for p in root.rglob("*.py"):
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:400]
        except OSError:
            continue
        m = _AUTOGEN_RE.search(head)
        if not m:
            continue
        # Header paths look like "../nbs/03_calculate_csp.ipynb." (trailing dot).
        if Path(m.group(1).rstrip(".")).name == nb.path.name:
            files.append(p)
    return files


def check_nbdev_marker_format(nb: Notebook, library_root: str | Path | None) -> list[Finding]:
    """Flag nbdev export-marker *format* skew between notebook and library.

    nbdev writes a separator comment before every exported cell in the
    generated module. Older nbdev versions used positional markers
    (``# %% ../nbs/03_module.ipynb 3``); versions since cell-ids landed use
    the notebook cell's id (``# %% ../nbs/03_module.ipynb #1774e91a``).

    If the notebook carries cell ids but the generated module still has
    positional markers, the module was produced by an *older* nbdev than a
    current one would use. Running ``nbdev_export`` (or CI's unpinned
    ``nbdev3-ci``) then rewrites every separator and reports
    ``Notebooks and library are not in sync`` -- even when the exported
    code itself is fully up to date. This check names that situation
    explicitly so nobody burns an afternoon debugging a "stale library"
    that is not actually stale.

    Args:
        nb: The notebook to check.
        library_root: Directory containing the generated library source. If
            ``None``, the check is skipped.

    Returns:
        Findings of check type ``nbdev_marker_format``.
    """
    if library_root is None:
        return []
    root = Path(library_root)
    if not root.is_dir():
        return []

    cell_ids = {c["id"] for c in nb.cells if isinstance(c.get("id"), str) and c["id"]}
    if not cell_ids:
        # Notebook predates cell ids (nbformat < 4.5): marker comparison in
        # this direction is meaningless.
        return []

    findings: list[Finding] = []
    for lib_file in _library_files_for(nb, root):
        text = lib_file.read_text(encoding="utf-8", errors="ignore")
        positional: list[str] = []
        unknown_ids: list[str] = []
        for m in _MARKER_RE.finditer(text):
            if m.group(1) == "auto":  # nbdev's directive line, not a cell separator
                continue
            marker = m.group(2)
            if _HEX_ID_RE.match(marker):
                if marker[1:] not in cell_ids:
                    unknown_ids.append(marker[1:])
            elif marker.isdigit():
                positional.append(marker)
        if positional:
            findings.append(
                Finding(
                    check="nbdev_marker_format",
                    severity=Severity.WARNING,
                    message=(
                        f"{lib_file.name} uses positional export markers "
                        f"({len(positional)} cells, e.g. '...ipynb {positional[0]}') "
                        "but the notebook has cell ids: the module was exported by "
                        "an older nbdev, so a current nbdev-export will rewrite "
                        "every marker and CI will report 'not in sync' even if "
                        "the code is current -- regenerate with one nbdev "
                        "version (and pin it in CI)"
                    ),
                )
            )
        elif unknown_ids:
            findings.append(
                Finding(
                    check="nbdev_marker_format",
                    severity=Severity.ERROR,
                    message=(
                        f"{lib_file.name} references cell id(s) "
                        f"{', '.join(unknown_ids[:3])} that do not exist in "
                        f"{nb.path.name}; the notebook was edited or squashed "
                        "after the last export -- run nbdev export"
                    ),
                )
            )
    return findings


def run_all_checks(
    nb: Notebook,
    *,
    library_root: str | Path | None = None,
    max_output_bytes: int = _LARGE_OUTPUT_BYTES_DEFAULT,
    min_markdown_ratio: float = 0.1,
) -> list[Finding]:
    """Run every check against ``nb`` and return the combined findings.

    Args:
        nb: The notebook to check.
        library_root: Passed through to :func:`check_nbdev_export_sync`.
        max_output_bytes: Passed through to :func:`check_large_outputs`.
        min_markdown_ratio: Passed through to :func:`check_markdown_ratio`.

    Returns:
        All findings from all checks, in the order the checks were run.
    """
    findings: list[Finding] = []
    findings += check_execution_order(nb)
    findings += check_debug_leftovers(nb)
    findings += check_stale_outputs(nb)
    findings += check_large_outputs(nb, max_bytes=max_output_bytes)
    findings += check_markdown_ratio(nb, min_ratio=min_markdown_ratio)
    findings += check_nbdev_export_sync(nb, library_root=library_root)
    findings += check_nbdev_marker_format(nb, library_root=library_root)
    return findings
