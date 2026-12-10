# Test coverage

Line coverage of `src/pricu` in the release tree, measured with pytest-cov (coverage.py 7.15)
on 2026-12-07. The tree was built from trunk `b29db72`. The release build removes callbacks
that no concept of the release dictionary uses.
Tree hash (sha256 over `src/` and `tests/`, 164 files):
`8929bbc3dfff503ebd57af8581af13020bb7e0d3610af010d7fc11d33c43f193`.

| Scope | Tests added | Covered / statements | Coverage |
|---|---|---|---|
| `unit` | unit tests (3,268 passed, 14 skipped) | 5,588 / 6,332 | 88% |
| `unit_integration` | + integration tests on the demo datasets (85 passed) | 5,915 / 6,332 | 93% |
| `ci_demo` | + comparison with ricu on the three demo datasets (run in CI) | 6,007 / 6,332 | 95% |
| `full` | + comparison with ricu on the five full databases | 6,182 / 6,332 | 98% |

Each scope has a text report (`<scope>.txt`) and the coverage.py JSON report (`<scope>.json`),
which lists the covered and missing lines per file. The reports hold code line numbers only, no data.
The comparison scopes use the lanes of the final comparison run.

`run_coverage.sh` produced them. It needs the comparison harness scripts `run_lane.sh` and
`watchdog.sh` next to it, which are not part of this repository, and the layout of its work
directory (`PRICU_WORK`). The full scope needs credentialed data.
