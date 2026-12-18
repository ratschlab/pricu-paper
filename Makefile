# make demo                       Download and import open demos. Build aggregates, figures and tables. Run
#                                 checks.
# make bench BENCH_ID=<machine>   Run the full-data benchmark using config/bench.json and
#                                 config/bench_paths.local.json.
#                                 RUN_NAME=<name> resumes. SOURCES=... selects sources. BENCH_ARGS=... passes
#                                 flags.
# make aggregates SET=demo|full   Write results/aggregates/<set>/ from imported data.
# make aggregates SOURCES=mimic   Build aggregates for one source.
# make comparison SET=demo|full   Compare against ricu 0.6.3 and R 4.3.3. Each lane writes JUnit XML in
#                                 <work>/runs/<RUN_NAME>/.
#                                 SOURCES=... selects sources. RUN_NAME=<name> defaults to the set.
#                                 PRICU=<tree> and SUITES=... override defaults.
#                                 PARITY=1 runs make parity. COMPARISON_ARGS=--dry-run checks setup and
#                                 collects tests.
# make parity JUNIT=<dir> TAG=<t> Read JUnit XML and ext lane logs for load_rows. Write
#                                 results/parity/parity_matrix.csv and parity_tests.csv.
#                                 Omit TAG for a validation cycle. ADDED=<concept dict or list> filters the
#                                 main matrix and writes parity_matrix_added.csv for a cycle.
#                                 MERGE=<dir> MERGE_TAG=<t> adds the concept-test lanes
#                                 <lane>_ext_patched_<t>.xml of a second run to a cycle's load cells.
# make provenance JUNIT=<dir> TAG=<t> [EXTRA=<files>] [ADDED=<file>] [RUN_JSON=<run.json>]
#                                 Write results/parity/provenance.json. EXTRA adds lane files. RUN_JSON
#                                 replaces the curated run description. MERGE and MERGE_TAG as for parity.
# make figures                    Write out/pipeline.pdf, distributions_*.pdf, bench_*.pdf and
#                                 parity_matrix*.pdf from results/.
# make coverage PRICU=<tree>      Write results/coverage/ from pricu's dictionary. Check tables/datasets.csv
#                                 against configured URLs.
#                                 Set PRICU_COMMIT=<sha> for a tree outside git.
# make tables                     Write out/bench_*.tex, bench_summary.csv, parity_summary.tex,
#                                 comparison_*.tex and supplement tables from results/ and tables/*.csv.
#                                 RUN=<run dir(s)> selects the main runs. RUN_LINUX=<run dirs> selects Linux
#                                 runs for *_linux outputs. RERUN and RERUN_LINUX name later runs whose
#                                 cells replace those of RUN and RUN_LINUX (default: the SOFA and grid
#                                 reruns without pricu's grid limits, unless RUN or RUN_LINUX is set).
# make supplement                 Write the concept, dataset and residual tables.
# make check                      Run tests, including the small-cell scan of results/.
PYTHON ?= .venv/bin/python
# Default to the paper's benchmark runs when present. Linux output uses the first repeat from each run.
RUN ?= $(wildcard results/bench/m3ultra-256g/final)
RUN_LINUX ?= $(wildcard results/bench/epycmilan-62v-1t/final-r*)
# The SOFA and grid cells come from a rerun without pricu's grid limits (bench/pricu_stages.py).
RERUN ?= $(if $(filter file,$(origin RUN)),$(wildcard results/bench/m3ultra-256g/nolimit))
RERUN_LINUX ?= $(if $(filter file,$(origin RUN_LINUX)),$(wildcard results/bench/epycmilan-62v-1t/nolimit-r*))
SET ?= demo
export POLARS_MAX_THREADS ?= 8

.PHONY: aggregates comparison parity provenance coverage figures tables supplement check demo bench

aggregates:
	$(PYTHON) -m figures.make_aggregates $(if $(SOURCES),--sources $(SOURCES),--set $(SET))

external/pricu:
	$(PYTHON) env/fetch_pricu.py $@

comparison: $(if $(PRICU),,external/pricu)
	$(PYTHON) -m figures.run_comparison $(if $(SOURCES),--sources $(SOURCES),--set $(SET)) \
		$(if $(PRICU),--pricu $(PRICU)) $(if $(RUN_NAME),--run-name '$(RUN_NAME)') \
		$(if $(SUITES),--suites $(SUITES)) $(if $(filter 1,$(PARITY)),--parity) $(COMPARISON_ARGS)

parity:
	$(PYTHON) -m figures.make_parity $(JUNIT) $(if $(TAG),--tag $(TAG)) $(if $(ADDED),--added $(ADDED)) \
		$(if $(MERGE),--merge $(MERGE)) $(if $(MERGE_TAG),--merge-tag $(MERGE_TAG))

provenance:
	$(PYTHON) -m figures.parity_provenance $(JUNIT) $(if $(TAG),--tag $(TAG)) $(if $(EXTRA),--extra $(EXTRA)) \
		$(if $(ADDED),--added $(ADDED)) $(if $(RUN_JSON),--run $(RUN_JSON)) \
		$(if $(MERGE),--merge $(MERGE)) $(if $(MERGE_TAG),--merge-tag $(MERGE_TAG))

figures:
	$(PYTHON) -m figures.plot_pipeline
	$(PYTHON) -m figures.plot_distributions
	$(PYTHON) -m figures.plot_bench $(if $(RUN),--run $(RUN)) $(if $(RERUN),--rerun $(RERUN))
	$(if $(RUN_LINUX),$(PYTHON) -m figures.plot_bench --run $(RUN_LINUX) $(if $(RERUN_LINUX),--rerun $(RERUN_LINUX)) --suffix _linux)
	$(PYTHON) -m figures.plot_bench_compact $(if $(RUN),--mac $(RUN)) $(if $(RERUN),--mac-rerun $(RERUN)) \
		$(if $(RUN_LINUX),--linux $(RUN_LINUX)) $(if $(RERUN_LINUX),--linux-rerun $(RERUN_LINUX))
	$(PYTHON) -m figures.plot_parity
	$(PYTHON) -m figures.plot_parity --csv results/parity/parity_matrix_added.csv --name parity_matrix_added

coverage: $(if $(PRICU),,external/pricu)
	$(PYTHON) -m tables.make_coverage $(if $(PRICU),--pricu $(PRICU)) $(if $(PRICU_COMMIT),--commit $(PRICU_COMMIT))

tables:
	$(PYTHON) -m tables.make_tables $(if $(RUN),--run $(RUN)) $(if $(RERUN),--rerun $(RERUN)) \
		$(if $(RUN_LINUX),--linux $(RUN_LINUX)) $(if $(RERUN_LINUX),--linux-rerun $(RERUN_LINUX))
	$(if $(RUN_LINUX),$(PYTHON) -m tables.make_tables --run $(RUN_LINUX) $(if $(RERUN_LINUX),--rerun $(RERUN_LINUX)) --suffix _linux)
	$(PYTHON) -m tables.make_comparison_tables

supplement:
	$(PYTHON) -m tables.supplement

check:
	$(PYTHON) -m pytest -q

demo:
	$(PYTHON) -m figures.get_demos
	$(MAKE) aggregates SET=demo SOURCES=
	$(MAKE) figures tables check

bench: external/pricu
	@test -n "$(BENCH_ID)" || { echo "make bench: set BENCH_ID=<machine label>, e.g. BENCH_ID=m3ultra-256g"; exit 1; }
	env -u POLARS_MAX_THREADS $(PYTHON) bench/run_bench.py --id $(BENCH_ID) $(if $(RUN_NAME),--run-name '$(RUN_NAME)') \
		$(if $(SOURCES),--sources $(SOURCES)) $(BENCH_ARGS)
