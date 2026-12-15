# make demo                       open demos: download + import (pricu), demo aggregates, figures,
#                                 tables, checks. No benchmark (benchmarks run on the full datasets only)
# make bench BENCH_ID=<machine>   benchmark campaign (config/bench.json, config/bench_paths.local.json).
#                                 RUN_NAME=<name> resumes a run, SOURCES=... limits it, BENCH_ARGS=... passes more
# make aggregates SET=demo|full   per-stay values -> results/aggregates/<set>/ (needs imported data)
# make aggregates SOURCES=mimic   one source at a time
# make comparison SET=demo|full   pricu's comparison suite against ricu 0.6.3 (R 4.3.3), one lane per source
#                                 and suite -> JUnit XML in <work>/runs/<RUN_NAME>/ (README: How the numbers are made).
#                                 SOURCES=... one source at a time, RUN_NAME=<name> (default: the set),
#                                 PRICU=<tree>, SUITES=..., PARITY=1 runs make parity on the whole run directory,
#                                 COMPARISON_ARGS=--dry-run checks and collects only
# make parity JUNIT=<dir> TAG=<t>  validation JUnit XML (and the ext lane logs next to it, for load_rows)
#                                 -> results/parity/parity_matrix.csv and parity_tests.csv (test counts).
#                                 Without TAG: the layout of a full validation cycle. ADDED=<concept
#                                 dict or list> keeps the added concepts out of the matrix; with the
#                                 cycle layout they go to parity_matrix_added.csv (extension lanes)
# make provenance JUNIT=<dir> TAG=<t> [EXTRA=<files>] [ADDED=<file>] [RUN_JSON=<run.json>]
#                                 results/parity/provenance.json: lanes, test counts, times and hashes
#                                 of that JUnit set (EXTRA: more lane files of the same runs; without
#                                 TAG: the cycle's lanes). The curated run description in the record
#                                 is kept unless RUN_JSON is given
# make figures                    out/pipeline.pdf, distributions_*.pdf, bench_*.pdf, parity_matrix*.pdf
#                                 from results/ only
# make coverage PRICU=<tree>      pricu concept dictionary -> results/coverage/ (configuration only).
#                                 Also checks tables/datasets.csv against the configured download URLs.
#                                 PRICU_COMMIT=<sha>: the tree's commit, if it is not a git checkout
# make tables                     out/bench_*.tex, bench_summary.csv, parity_summary.tex, comparison_*.tex,
#                                 and the concept, dataset and residual tables, from results/ and tables/*.csv only.
#                                 RUN=<run dir(s)> sets the main benchmark run, RUN_LINUX=<run dirs> the Linux
#                                 runs (first repeat of each run, outputs *_linux). Both default to the paper's runs
# make supplement                 only the concept, dataset and residual tables
# make check                      tests, including the small-cell scan of results/
PYTHON ?= .venv/bin/python
# Benchmark runs in the paper: the Mac (main, all three repeats) and the Linux server (three runs,
# the first repeat of each job in each, n = 3, supplement).
# Empty if these run directories are missing.
RUN ?= $(wildcard results/bench/m3ultra-256g/final)
RUN_LINUX ?= $(wildcard results/bench/epycmilan-62v-1t/prerelease-full-r*)
SET ?= demo
export POLARS_MAX_THREADS ?= 8

.PHONY: aggregates comparison parity provenance coverage figures tables supplement check demo bench

aggregates:
	$(PYTHON) -m figures.make_aggregates $(if $(SOURCES),--sources $(SOURCES),--set $(SET))

comparison:
	$(PYTHON) -m figures.run_comparison $(if $(SOURCES),--sources $(SOURCES),--set $(SET)) \
		$(if $(PRICU),--pricu $(PRICU)) $(if $(RUN_NAME),--run-name '$(RUN_NAME)') \
		$(if $(SUITES),--suites $(SUITES)) $(if $(filter 1,$(PARITY)),--parity) $(COMPARISON_ARGS)

parity:
	$(PYTHON) -m figures.make_parity $(JUNIT) $(if $(TAG),--tag $(TAG)) $(if $(ADDED),--added $(ADDED))

provenance:
	$(PYTHON) -m figures.parity_provenance $(JUNIT) $(if $(TAG),--tag $(TAG)) $(if $(EXTRA),--extra $(EXTRA)) \
		$(if $(ADDED),--added $(ADDED)) $(if $(RUN_JSON),--run $(RUN_JSON))

figures:
	$(PYTHON) -m figures.plot_pipeline
	$(PYTHON) -m figures.plot_distributions
	$(PYTHON) -m figures.plot_bench $(if $(RUN),--run $(RUN))
	$(if $(RUN_LINUX),$(PYTHON) -m figures.plot_bench --run $(RUN_LINUX) --suffix _linux)
	$(PYTHON) -m figures.plot_bench_compact $(if $(RUN),--mac $(RUN)) $(if $(RUN_LINUX),--linux $(RUN_LINUX))
	$(PYTHON) -m figures.plot_parity
	$(PYTHON) -m figures.plot_parity --csv results/parity/parity_matrix_added.csv --name parity_matrix_added

coverage:
	$(PYTHON) -m tables.make_coverage $(if $(PRICU),--pricu $(PRICU)) $(if $(PRICU_COMMIT),--commit $(PRICU_COMMIT))

tables:
	$(PYTHON) -m tables.make_tables $(if $(RUN),--run $(RUN)) $(if $(RUN_LINUX),--linux $(RUN_LINUX))
	$(if $(RUN_LINUX),$(PYTHON) -m tables.make_tables --run $(RUN_LINUX) --suffix _linux)
	$(PYTHON) -m tables.make_comparison_tables

supplement:
	$(PYTHON) -m tables.supplement

check:
	$(PYTHON) -m pytest -q

demo:
	$(PYTHON) -m figures.get_demos
	$(MAKE) aggregates SET=demo SOURCES=
	$(MAKE) figures tables check

bench:
	@test -n "$(BENCH_ID)" || { echo "make bench: set BENCH_ID=<machine label>, e.g. BENCH_ID=m3ultra-256g"; exit 1; }
	env -u POLARS_MAX_THREADS $(PYTHON) bench/run_campaign.py --id $(BENCH_ID) $(if $(RUN_NAME),--run-name '$(RUN_NAME)') \
		$(if $(SOURCES),--sources $(SOURCES)) $(BENCH_ARGS)
