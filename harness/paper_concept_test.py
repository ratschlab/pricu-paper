"""pytest add-on: compare sofa, urine24, sofa4 and pf_ratio in the concept test too.

pricu's comparison suite leaves these four concepts to the per-stay test
(``_GRID_TESTED_CONCEPTS`` in ``tests/comparison/test_extensive_comparison.py``).
Loaded on their own, without a stay window, their rows are a known failure case:
pricu limits the gap filling of the SOFA scores to one year by default, and ricu
fills gaps over the whole time range of a stay's data.

The paper reports the four in the concept test as well, with pricu's default
settings like every other concept there. This add-on adds them to the test's
parameters when pytest collects the suite. pricu and its harness stay unchanged,
and the per-stay test keeps comparing the four as before.

``figures/run_comparison.py`` loads it for the ``ext`` suite (``-p paper_concept_test``).
"""

from __future__ import annotations

from typing import Any

import pytest

#: Concepts that pricu's concept test leaves to the per-stay test.
ADDED_BACK = ("sofa", "urine24", "sofa4", "pf_ratio")
TEST = "test_concept_comparison"
LAYOUT = ("_GRID_TESTED_CONCEPTS", "_PARAMS", "_IDS", "_AVAILABLE", "_SKIP_SOURCES",
          "_concepts_for_source")

_added: dict[str, int] = {}


def add_back(module: Any) -> int:
    """Lift the exclusion of ADDED_BACK in *module* and add their (source, concept) pairs.

    ``_PARAMS`` and ``_IDS`` are the lists the test's ``parametrize`` mark holds, so they are
    extended in place before pytest expands the mark. Returns the number of pairs added.
    """
    missing = [name for name in LAYOUT if not hasattr(module, name)]
    if missing:
        raise pytest.UsageError(
            f"paper_concept_test: {module.__name__} lacks {', '.join(missing)}; "
            "the add-on expects the harness of pricu 0.1.0"
        )
    module._GRID_TESTED_CONCEPTS.difference_update(ADDED_BACK)
    params: list = module._PARAMS
    ids: list = module._IDS
    present = set(params)
    n = 0
    for source in module._AVAILABLE:
        if source in module._SKIP_SOURCES:
            continue
        for concept in module._concepts_for_source(source):
            if concept in ADDED_BACK and (source, concept) not in present:
                params.append((source, concept))
                ids.append(f"{source}-{concept}")
                n += 1
    return n


@pytest.hookimpl(tryfirst=True)
def pytest_pycollect_makeitem(collector: pytest.Collector, name: str, obj: object) -> None:
    """Before pytest expands the concept test's parameters, add the four concepts."""
    if name != TEST or not isinstance(collector, pytest.Module):
        return None
    module = collector.obj
    if module.__name__ not in _added:
        _added[module.__name__] = add_back(module)
    return None


def pytest_report_header(config: pytest.Config) -> str:
    return f"paper_concept_test: concept test also covers {', '.join(ADDED_BACK)}"
