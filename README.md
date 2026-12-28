# notebook-lint

[![CI](https://github.com/nesar-ai-assistant/notebook-lint/actions/workflows/ci.yml/badge.svg)](https://github.com/nesar-ai-assistant/notebook-lint/actions/workflows/ci.yml)

A small, dependency-free quality checker for scientific Jupyter notebooks.

Scientific repos tend to accumulate notebooks that drift out of a clean,
reviewable state: cells run out of order, debugger breakpoints left in,
multi-megabyte plot outputs committed inline, "notebook says one thing, the
exported library says another." `notebook-lint` catches these mechanically,
as a pre-commit hook or CI step, instead of relying on manual review.

This project exists because of a concrete, observed failure mode: a
notebook-driven repo (`nesar/watercolor`, an nbdev project for painting
galaxy colors from hydro simulations) has had its CI and GitHub Pages deploy
failing since September 2026 with `Notebooks and library are not in sync.
Please run nbdev-export.` — exactly the class of problem
`check_nbdev_export_sync` is built to catch *before* it reaches CI.

## What it checks

| Check | Flags |
|---|---|
| `execution_order` | Cells whose `execution_count` decreases, i.e. outputs that don't reflect one clean top-to-bottom run |
| `debug_leftovers` | `breakpoint()`, `import pdb` / `pdb.set_trace()`, `%debug` left in committed cells |
| `stale_outputs` | Cells with saved outputs but no `execution_count` (hand-edited or copy-pasted outputs) |
| `large_outputs` | Cell outputs over a configurable size threshold (default 200 KB) that should probably be saved as separate artifact files |
| `markdown_ratio` | Notebooks with too little narrative/markdown content to be a readable walkthrough |
| `nbdev_export_sync` | `#\| export`-tagged cells whose defined names are missing from the generated library — the exact failure mode nbdev's CI catches, but earlier and locally |
| `nbdev_marker_format` | Generated modules whose export markers were written by a *different nbdev version* than a current export would use (positional `...ipynb 3` vs cell-id `...ipynb #1774e91a`). nbdev's "not in sync" CI error fires even when the exported code is fully current — this check names the version-skew case explicitly so you regenerate once (and pin nbdev in CI) instead of chasing a phantom stale library. Grown out of a real 3-month CI failure on `nesar/watercolor`. |

Every check is a pure function: `Notebook -> list[Finding]`. No Jupyter
kernel, no `nbformat` dependency, no network access — just the notebook's own
JSON.

## Install

```bash
pip install notebook-lint
```

## Usage

```bash
# Check one or more notebooks
notebook-lint notebooks/*.ipynb

# Check a whole repo, recursively
notebook-lint .

# Also check nbdev export sync against a generated library package
notebook-lint --library-root src/mypkg notebooks/

# Only fail the process on errors (warnings/info are reported but don't fail CI)
notebook-lint --fail-on error notebooks/
```

Example output:

```
notebooks/07_paint.ipynb:
  [ERROR] nbdev_export_sync (cell 12): cell is tagged '#| export' and defines
  'photometry_from_catalog_opencosmo', but that name was not found under
  src/watercolor; library is stale -- run nbdev export
  [WARNING] execution_order (cell 20): execution_count 14 follows 21;
  notebook outputs likely do not reflect a single top-to-bottom run

notebook-lint: checked 12 notebook(s), 2 finding(s)
```

## As a library

```python
from notebook_lint import Notebook, run_all_checks

nb = Notebook.from_path("notebooks/analysis.ipynb")
for finding in run_all_checks(nb, library_root="src/mypkg"):
    print(finding.format())
```

## Development

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
pytest
ruff check .
mypy src
```

## License

MIT, see [LICENSE](LICENSE).
