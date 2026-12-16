# Test coverage

Line coverage of `src/pricu`, measured with pytest-cov (coverage.py 7.15) during the release-day validation run
on 2026-12-14. The measured code is [ratschlab/pricu `ccac893`](https://github.com/ratschlab/pricu/commit/ccac893c50739328dfba16a8c25c5fa18d097974).
It matches v0.1.0 except three statements in `src/pricu/data/download.py`, which moved earlier, and the
description text of one concept.

| Scope | Tests | Covered / statements | Coverage |
|---|---|---|---|
| `unit_integration` | unit tests and integration tests on the demo datasets | 7,332 / 7,800 | 94% |
| `ci_demo` | + comparison with ricu on the demo datasets (run in CI) | 7,430 / 7,800 | 95% |
| `full` | + comparison with ricu on the full databases | 7,606 / 7,800 | 98% |

Each scope has a text report (`<scope>.txt`) and a coverage.py JSON report (`<scope>.json`) with the covered and
missing lines per file. The reports hold code line numbers only, no data.

`make_reports.sh` builds the reports from the coverage data files of a run and a pricu source tree at `ccac893`.
The data files are not part of this repository.
