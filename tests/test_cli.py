"""Tests for the notebook-lint CLI."""

from __future__ import annotations

import json
from pathlib import Path

from notebook_lint.cli import _collect_notebooks, main


def _write_nb(path: Path, cells: list[dict]) -> None:
    path.write_text(
        json.dumps({"cells": cells, "metadata": {}, "nbformat": 4, "nbformat_minor": 5})
    )


def test_collect_notebooks_from_directory(tmp_path):
    (tmp_path / "a.ipynb").write_text("{}")
    (tmp_path / "b.ipynb").write_text("{}")
    (tmp_path / "notes.txt").write_text("not a notebook")
    checkpoints = tmp_path / ".ipynb_checkpoints"
    checkpoints.mkdir()
    (checkpoints / "a-checkpoint.ipynb").write_text("{}")

    found = _collect_notebooks([str(tmp_path)])
    names = sorted(p.name for p in found)
    assert names == ["a.ipynb", "b.ipynb"]


def test_collect_notebooks_from_explicit_file(tmp_path):
    nb = tmp_path / "x.ipynb"
    nb.write_text("{}")
    found = _collect_notebooks([str(nb)])
    assert found == [nb]


def test_main_clean_notebook_exits_zero(tmp_path, capsys):
    nb_path = tmp_path / "clean.ipynb"
    _write_nb(
        nb_path,
        [
            {"cell_type": "markdown", "source": "# Title explaining everything"},
            {"cell_type": "code", "source": "x = 1", "execution_count": 1, "outputs": []},
        ],
    )
    rc = main([str(nb_path)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "OK" in out


def test_main_flags_debug_leftover_and_fails(tmp_path, capsys):
    nb_path = tmp_path / "dirty.ipynb"
    _write_nb(
        nb_path,
        [
            {"cell_type": "markdown", "source": "# Title"},
            {
                "cell_type": "code",
                "source": "breakpoint()",
                "execution_count": 1,
                "outputs": [],
            },
        ],
    )
    rc = main([str(nb_path)])
    out = capsys.readouterr().out
    assert rc == 1
    assert "debug_leftovers" in out


def test_main_fail_on_never_always_exits_zero(tmp_path):
    nb_path = tmp_path / "dirty.ipynb"
    _write_nb(
        nb_path,
        [{"cell_type": "code", "source": "breakpoint()", "execution_count": 1, "outputs": []}],
    )
    rc = main(["--fail-on", "never", str(nb_path)])
    assert rc == 0


def test_main_no_notebooks_found_returns_two(tmp_path, capsys):
    rc = main([str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 2
    assert "no .ipynb files found" in err


def test_main_unparseable_notebook_reported_as_error(tmp_path, capsys):
    bad = tmp_path / "bad.ipynb"
    bad.write_text("{not valid json")
    rc = main([str(bad)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "could not parse" in err
