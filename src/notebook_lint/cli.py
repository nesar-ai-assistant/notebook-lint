"""Command-line interface for notebook_lint.

Usage:
    notebook-lint notebooks/*.ipynb
    notebook-lint --library-root src/mypkg notebooks/
    notebook-lint --fail-on error notebooks/walkthrough.ipynb
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from notebook_lint.checks import run_all_checks
from notebook_lint.model import Notebook, Severity

_SEVERITY_ORDER = {Severity.INFO: 0, Severity.WARNING: 1, Severity.ERROR: 2}


def _collect_notebooks(targets: list[str]) -> list[Path]:
    """Expand a list of file/directory arguments into a sorted list of .ipynb paths."""
    paths: list[Path] = []
    for target in targets:
        p = Path(target)
        if p.is_dir():
            paths.extend(sorted(p.rglob("*.ipynb")))
        elif p.suffix == ".ipynb":
            paths.append(p)
    # De-duplicate while preserving order, and drop checkpoint copies.
    seen: set[Path] = set()
    result: list[Path] = []
    for p in paths:
        if ".ipynb_checkpoints" in p.parts:
            continue
        resolved = p.resolve()
        if resolved not in seen:
            seen.add(resolved)
            result.append(p)
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the ``notebook-lint`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="notebook-lint",
        description="Check scientific Jupyter notebooks for common quality issues.",
    )
    parser.add_argument(
        "targets",
        nargs="+",
        help="Notebook files or directories to check (directories are searched recursively).",
    )
    parser.add_argument(
        "--library-root",
        default=None,
        help="Directory of generated library source, for nbdev export-sync checking.",
    )
    parser.add_argument(
        "--max-output-bytes",
        type=int,
        default=200_000,
        help="Flag cell outputs larger than this many bytes (default: 200000).",
    )
    parser.add_argument(
        "--min-markdown-ratio",
        type=float,
        default=0.1,
        help="Minimum fraction of cells that should be markdown (default: 0.1).",
    )
    parser.add_argument(
        "--fail-on",
        choices=["error", "warning", "info", "never"],
        default="error",
        help="Minimum severity that causes a non-zero exit code (default: error).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    notebooks = _collect_notebooks(args.targets)
    if not notebooks:
        print("notebook-lint: no .ipynb files found in the given targets", file=sys.stderr)
        return 2

    worst_seen = -1
    total_findings = 0
    for path in notebooks:
        try:
            nb = Notebook.from_path(path)
        except Exception as exc:  # noqa: BLE001 - surface any parse error to the user
            print(f"{path}: could not parse notebook ({exc})", file=sys.stderr)
            worst_seen = max(worst_seen, _SEVERITY_ORDER[Severity.ERROR])
            continue

        findings = run_all_checks(
            nb,
            library_root=args.library_root,
            max_output_bytes=args.max_output_bytes,
            min_markdown_ratio=args.min_markdown_ratio,
        )
        if not findings:
            print(f"{path}: OK")
            continue
        print(f"{path}:")
        for finding in findings:
            print(f"  {finding.format()}")
            total_findings += 1
            worst_seen = max(worst_seen, _SEVERITY_ORDER[finding.severity])

    print(f"\nnotebook-lint: checked {len(notebooks)} notebook(s), {total_findings} finding(s)")

    if args.fail_on == "never":
        return 0
    threshold = _SEVERITY_ORDER[Severity(args.fail_on)]
    return 1 if worst_seen >= threshold else 0


if __name__ == "__main__":
    raise SystemExit(main())
