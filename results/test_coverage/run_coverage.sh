#!/usr/bin/env bash
# Line coverage of pricu over the whole test effort (run of 2026-12-07 on the release tree from trunk b29db72).
# Same lanes as the final comparison (full_2026-12-02.sh), each with
# COV_DIR set in run_lane.sh, plus the unit suite and the integration tests on the open demos. Every
# step waits for the global lane lock, so it never overlaps another validation lane.
#
# Memory: the machine is shared, keep the total under ~100 GB. The worker counts below are the ones
# of the final run, whose largest lane stayed well below that; the watchdog caps the total at 95 GB.
#
# Output (code coverage only, no data): logs/coverage_2026-12-07b/ (lane logs, JUnit, per-lane coverage
# files) and logs/coverage_2026-12-07b/analysis/ (combined reports per scope).
set -u
W=${PRICU_WORK:?set PRICU_WORK to the release work directory}
D=$(cd "$(dirname "$0")" && pwd)
V=$W/validation_cache
PY=$W/.venv-release/bin/python
export LOGDIR=$W/release-build/logs/coverage_2026-12-07b
export COV_DIR=$LOGDIR/coverage
mkdir -p "$LOGDIR" "$COV_DIR"
log() { echo "=== $(date '+%F %T') $*" >> "$LOGDIR/lanes.log"; }

pgrep -f "validation/watchdog.sh" >/dev/null || { rm -f $V/STOP_WATCHDOG; CAP_GB=95 nohup $D/watchdog.sh "$LOGDIR" > /dev/null 2>&1 & }

# 1. Unit suite and integration tests on the open demos (the CI scope), under the lane lock.
LOCK=$V/.lane_lock
until mkdir "$LOCK" 2>/dev/null; do sleep 20; done
echo "$$ coverage unit+integration $(date '+%F %T')" > "$LOCK/owner"
(
  cd $W/pricu || exit 1
  export PYTHONPATH=$W/pricu/src:$W/pricu
  log "START unit"
  COVERAGE_FILE=$COV_DIR/unit.coverage $PY -m pytest -p no:cacheprovider -o addopts= -q -rfs \
    -m "not (comparison or integration or extensive)" --cov=pricu --cov-report= > $LOGDIR/unit.log 2>&1
  log "END unit exit=$?"
  log "START integration_demo"
  COVERAGE_FILE=$COV_DIR/integration_demo.coverage PRICU_TEST_DATA=$W/ci_demo_data $PY -m pytest \
    -p no:cacheprovider -o addopts= -q -rfs --assert=plain --tb=short --show-capture=no \
    -m integration --cov=pricu --cov-report= > $LOGDIR/integration_demo.log 2>&1
  log "END integration_demo exit=$?"
)
rm -rf "$LOCK"

# 2. The comparison lanes of the final run, with coverage.
export LANE_TAG=cov1207b POLARS_MAX_THREADS=8 PRICU_GRID_R_TIMEOUT=43200
export GRID_CONCEPTS="$(cat $W/release-build/plans/all_dynamic_concepts.txt)"
for s in "miivdemo ext patched" "miivdemo grid patched" "miivdemo other patched"; do PRICU_N_WORKERS=4 $D/run_lane.sh $s; done
for s in "demo ext patched" "demo grid patched" "demo other patched" "mimic ext patched" "mimic grid patched" "miiv ext patched" "miiv grid patched"; do PRICU_N_WORKERS=4 $D/run_lane.sh $s; done
for s in "hirid ext patched" "hirid grid patched" "aumc ext patched" "aumc grid patched"; do PRICU_N_WORKERS=2 $D/run_lane.sh $s; done
PRICU_N_WORKERS=1 $D/run_lane.sh eicu ext patched
PRICU_N_WORKERS=1 $D/run_lane.sh eicu grid patched
touch $V/STOP_WATCHDOG

# 3. Combine per scope: unit; + integration on the demos; + comparison on the demos (CI-reproducible);
#    + comparison on the full databases (everything).
A=$LOGDIR/analysis; mkdir -p "$A"
cd $W/pricu || exit 1
c=$COV_DIR
scope() {  # scope <name> <coverage files...>
  local name=$1; shift
  $PY -m coverage combine --keep --data-file=$A/$name.coverage "$@" > /dev/null 2>&1
  $PY -m coverage report --data-file=$A/$name.coverage > $A/$name.txt 2>&1
  $PY -m coverage json --data-file=$A/$name.coverage -o $A/$name.json > /dev/null 2>&1
}
scope unit $c/unit.coverage
scope unit_integration $c/unit.coverage $c/integration_demo.coverage
scope ci_demo $c/unit.coverage $c/integration_demo.coverage $c/demo_*_cov1207b.coverage $c/miivdemo_*_cov1207b.coverage
scope full $c/*.coverage
log "COVERAGE DONE"
