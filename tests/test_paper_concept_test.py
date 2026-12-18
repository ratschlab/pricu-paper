"""The add-on harness/paper_concept_test.py and how the comparison runner loads it."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from figures import run_comparison as rc

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("paper_concept_test", ROOT / "harness" / "paper_concept_test.py")
addon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(addon)


def harness_module(grid_tested: set[str]) -> SimpleNamespace:
    """A stand-in for test_extensive_comparison.py with its module-level names."""
    concepts = ["hr", "map", "sofa", "sofa4", "urine24", "pf_ratio", "sep3"]
    mod = SimpleNamespace(__name__="tests.comparison.test_extensive_comparison")
    mod._GRID_TESTED_CONCEPTS = grid_tested
    mod._AVAILABLE = ["mimic", "eicu", "hirid"]
    mod._SKIP_SOURCES = {"hirid"}
    mod._concepts_for_source = lambda source: [c for c in concepts if c not in mod._GRID_TESTED_CONCEPTS]
    mod._PARAMS = [(s, c) for s in mod._AVAILABLE if s not in mod._SKIP_SOURCES
                   for c in mod._concepts_for_source(s)]
    mod._IDS = [f"{s}-{c}" for s, c in mod._PARAMS]
    return mod


def test_add_back_extends_the_lists_the_mark_holds():
    mod = harness_module({"sofa", "sofa4", "urine24", "pf_ratio"})
    params, ids = mod._PARAMS, mod._IDS
    assert addon.add_back(mod) == 8  # four concepts, two sources (hirid is skipped)
    assert mod._PARAMS is params and mod._IDS is ids
    assert mod._GRID_TESTED_CONCEPTS == set()
    assert ("eicu", "sofa") in params and "mimic-pf_ratio" in ids
    assert not any(s == "hirid" for s, _ in params)
    assert len(params) == len(ids) == len(set(params))
    assert addon.add_back(mod) == 0  # nothing twice


def test_add_back_keeps_other_exclusions():
    mod = harness_module({"sofa", "sofa4", "urine24", "pf_ratio", "abx_duration"})
    addon.add_back(mod)
    assert mod._GRID_TESTED_CONCEPTS == {"abx_duration"}


def test_add_back_refuses_another_layout():
    mod = SimpleNamespace(__name__="other", _PARAMS=[], _IDS=[])
    with pytest.raises(pytest.UsageError, match="_GRID_TESTED_CONCEPTS"):
        addon.add_back(mod)


def test_runner_loads_the_add_on_for_the_concept_test_only():
    ext = rc.pytest_command("py", "ext", Path("x.xml"), [])
    grid = rc.pytest_command("py", "grid", Path("x.xml"), [])
    assert ext[ext.index("-p", ext.index("--junitxml=x.xml")) + 1] == "paper_concept_test"
    assert "paper_concept_test" not in grid
    assert (rc.ADDON_DIR / "paper_concept_test.py").is_file()


def test_lanes_find_the_add_on_on_their_path(tmp_path):
    renv = rc.REnv(name="pricu-cran063", path="/usr/bin", prefix=None)
    env = rc.harness_env({"PYTHONPATH": "/x"}, tmp_path, renv)
    parts = env["PYTHONPATH"].split(os.pathsep)
    assert parts == [str(tmp_path / "src"), str(rc.ADDON_DIR), "/x"]
