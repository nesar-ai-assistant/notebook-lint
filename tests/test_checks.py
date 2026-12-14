"""Tests for notebook_lint.checks, exercised as plain Python (no Jupyter needed)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from notebook_lint.checks import (
    check_debug_leftovers,
    check_execution_order,
    check_large_outputs,
    check_markdown_ratio,
    check_nbdev_export_sync,
    check_stale_outputs,
    run_all_checks,
)
from notebook_lint.model import Notebook, Severity


def _nb(cells: list[dict]) -> Notebook:
    raw = {"cells": cells, "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    return Notebook(path=Path("in-memory.ipynb"), raw=raw, cells=cells)


def _code_cell(source: str, execution_count=None, outputs=None) -> dict:
    return {
        "cell_type": "code",
        "source": source,
        "execution_count": execution_count,
        "outputs": outputs or [],
    }


def _md_cell(source: str) -> dict:
    return {"cell_type": "markdown", "source": source}


# --- execution order -------------------------------------------------------


def test_execution_order_clean_run_has_no_findings():
    nb = _nb([_code_cell("a=1", 1), _code_cell("b=2", 2), _code_cell("c=3", 3)])
    assert check_execution_order(nb) == []


def test_execution_order_flags_out_of_order_counts():
    nb = _nb([_code_cell("a=1", 3), _code_cell("b=2", 1)])
    findings = check_execution_order(nb)
    assert len(findings) == 1
    assert findings[0].check == "execution_order"
    assert findings[0].cell_index == 1


def test_execution_order_tolerates_gaps_and_unexecuted_cells():
    nb = _nb([_code_cell("a=1", 1), _code_cell("skip me", None), _code_cell("c=3", 5)])
    assert check_execution_order(nb) == []


# --- debug leftovers ---------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "x = 1\nbreakpoint()\n",
        "import pdb\npdb.set_trace()\n",
        "%debug\n",
    ],
)
def test_debug_leftovers_detected(source):
    nb = _nb([_code_cell(source)])
    findings = check_debug_leftovers(nb)
    assert len(findings) == 1
    assert findings[0].severity == Severity.ERROR


def test_debug_leftovers_clean_cell_has_no_findings():
    nb = _nb([_code_cell("x = compute_debye_length(n_e, t_e)\n")])
    assert check_debug_leftovers(nb) == []


# --- stale outputs -------------------------------------------------------


def test_stale_outputs_flags_output_without_execution_count():
    nb = _nb([_code_cell("x = 1", execution_count=None, outputs=[{"text": "1"}])])
    findings = check_stale_outputs(nb)
    assert len(findings) == 1
    assert findings[0].cell_index == 0


def test_stale_outputs_ok_when_executed():
    nb = _nb([_code_cell("x = 1", execution_count=1, outputs=[{"text": "1"}])])
    assert check_stale_outputs(nb) == []


def test_stale_outputs_ok_when_no_outputs_and_no_count():
    nb = _nb([_code_cell("x = 1", execution_count=None, outputs=[])])
    assert check_stale_outputs(nb) == []


# --- large outputs -------------------------------------------------------


def test_large_outputs_flags_big_output():
    big = [{"text": "x" * 1000}]
    nb = _nb([_code_cell("plot()", 1, outputs=big)])
    findings = check_large_outputs(nb, max_bytes=100)
    assert len(findings) == 1
    assert findings[0].severity == Severity.INFO


def test_large_outputs_ignores_small_output():
    nb = _nb([_code_cell("plot()", 1, outputs=[{"text": "ok"}])])
    assert check_large_outputs(nb, max_bytes=100) == []


# --- markdown ratio ------------------------------------------------------


def test_markdown_ratio_flags_all_code_notebook():
    nb = _nb([_code_cell("a=1"), _code_cell("b=2"), _code_cell("c=3")])
    findings = check_markdown_ratio(nb, min_ratio=0.1)
    assert len(findings) == 1


def test_markdown_ratio_ok_with_enough_narrative():
    nb = _nb([_md_cell("# Title"), _code_cell("a=1"), _md_cell("explains a")])
    assert check_markdown_ratio(nb, min_ratio=0.1) == []


def test_markdown_ratio_empty_notebook_has_no_findings():
    nb = _nb([])
    assert check_markdown_ratio(nb) == []


# --- nbdev export sync ----------------------------------------------------


def test_nbdev_export_sync_skipped_when_no_library_root():
    nb = _nb([_code_cell("#| export\ndef foo(): ...\n")])
    assert check_nbdev_export_sync(nb, library_root=None) == []


def test_nbdev_export_sync_flags_missing_definition(tmp_path):
    lib = tmp_path / "mypkg"
    lib.mkdir()
    (lib / "core.py").write_text("def bar(): ...\n")

    nb = _nb([_code_cell("#| export\ndef foo(): ...\n")])
    findings = check_nbdev_export_sync(nb, library_root=lib)
    assert len(findings) == 1
    assert "foo" in findings[0].message
    assert findings[0].severity == Severity.ERROR


def test_nbdev_export_sync_passes_when_definition_present(tmp_path):
    lib = tmp_path / "mypkg"
    lib.mkdir()
    (lib / "core.py").write_text("def foo(): ...\n")

    nb = _nb([_code_cell("#| export\ndef foo(): ...\n")])
    assert check_nbdev_export_sync(nb, library_root=lib) == []


def test_nbdev_export_sync_ignores_non_export_cells(tmp_path):
    lib = tmp_path / "mypkg"
    lib.mkdir()
    (lib / "core.py").write_text("# nothing here\n")

    nb = _nb([_code_cell("def scratch(): ...\n")])  # no '#| export' marker
    assert check_nbdev_export_sync(nb, library_root=lib) == []


def test_nbdev_export_sync_warns_when_library_root_missing(tmp_path):
    nb = _nb([_code_cell("#| export\ndef foo(): ...\n")])
    findings = check_nbdev_export_sync(nb, library_root=tmp_path / "does-not-exist")
    assert len(findings) == 1
    assert findings[0].severity == Severity.WARNING


# --- run_all_checks / Notebook.from_path ----------------------------------


def test_run_all_checks_aggregates_everything():
    nb = _nb(
        [
            _code_cell("a=1", 2),
            _code_cell("breakpoint()", 1),
        ]
    )
    findings = run_all_checks(nb)
    checks_hit = {f.check for f in findings}
    assert "execution_order" in checks_hit
    assert "debug_leftovers" in checks_hit
    assert "markdown_ratio" in checks_hit


def test_notebook_from_path_round_trips(tmp_path):
    nb_path = tmp_path / "demo.ipynb"
    nb_path.write_text(
        json.dumps(
            {
                "cells": [_md_cell("# Demo"), _code_cell("x = 1", 1)],
                "metadata": {},
                "nbformat": 4,
                "nbformat_minor": 5,
            }
        )
    )
    nb = Notebook.from_path(nb_path)
    assert len(nb.cells) == 2
    assert len(nb.code_cells()) == 1
    assert len(nb.markdown_cells()) == 1


def test_notebook_source_text_handles_list_and_str():
    assert Notebook.source_text({"source": ["a\n", "b"]}) == "a\nb"
    assert Notebook.source_text({"source": "a\nb"}) == "a\nb"
