#!/usr/bin/env bash
# Build the coverage reports of README.md from the coverage data files of a validation run.
#   make_reports.sh <coverage data dir> <pricu source tree at ccac893> [python]
# The data dir holds unit.coverage, integration_demo.coverage and one <lane>.coverage per comparison
# lane (demo_* and miivdemo_* for the demo datasets). The python needs coverage.py 7.15.
set -eu
DATA=$(cd "$1" && pwd)
TREE=$(cd "$2" && pwd)
PY=${3:-python}
OUT=$(cd "$(dirname "$0")" && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/rc" <<'EOF'
[run]
relative_files = True
[paths]
source =
    src/pricu
    */src/pricu
EOF
scope() {  # scope <name> <data files...>
  local name=$1; shift
  mkdir -p "$TMP/$name"
  cp "$@" "$TMP/$name/"
  (cd "$TREE" && "$PY" -m coverage combine -q --rcfile="$TMP/rc" --data-file="$TMP/$name.coverage" "$TMP/$name"/*.coverage > /dev/null)
  (cd "$TREE" && "$PY" -m coverage report --rcfile="$TMP/rc" --data-file="$TMP/$name.coverage" > "$OUT/$name.txt")
  (cd "$TREE" && "$PY" -m coverage json -q --rcfile="$TMP/rc" --data-file="$TMP/$name.coverage" -o "$OUT/$name.json" > /dev/null)
  tail -1 "$OUT/$name.txt"
}
scope unit_integration "$DATA/unit.coverage" "$DATA/integration_demo.coverage"
scope ci_demo "$DATA/unit.coverage" "$DATA/integration_demo.coverage" "$DATA"/demo_*.coverage "$DATA"/miivdemo_*.coverage
scope full "$DATA"/*.coverage
