# make demo                       open demos: download + import (pricu), demo aggregates, figures,
#                                 tables, checks; no benchmark (benchmarks run on the full datasets only)
# make bench BENCH_ID=<machine>   benchmark campaign (config/bench.json, config/bench_paths.local.json);
#                                 RUN_NAME=<name> resumes a run, SOURCES=... limits it, BENCH_ARGS=... passes more
# make aggregates SET=demo|full   per-stay values -> results/aggregates/<set>/ (needs imported data)
# make aggregates SOURCES=mimic   one source at a time
# make parity JUNIT=<dir> TAG=<t>  validation JUnit XML -> results/parity/parity_matrix.csv; lane logs in the same
#                                 directory -> results/agreement/ (observed agreement under the 5 % budgets)
# make figures                    out/distributions_*.pdf, bench_*.pdf, parity_matrix.pdf from results/ only
# make coverage PRICU=<tree>      pricu concept dictionary -> results/coverage/ (configuration only);
#                                 also checks tables/datasets.csv against the configured download URLs
# make tables                     out/bench_*.tex, bench_summary.csv, parity_summary.tex, and the concept,
#                                 dataset and residual tables, from results/ and tables/*.csv only;
#                                 RUN=results/bench/<id>/<run> picks the benchmark run if there are several
# make supplement                 only the concept, dataset and residual tables
# make check                      tests, including the small-cell scan of results/
PYTHON ?= .venv/bin/python
SET ?= demo
export POLARS_MAX_THREADS ?= 8

.PHONY: aggregates parity coverage figures tables supplement check demo bench

aggregates:
	$(PYTHON) -m figures.make_aggregates $(if $(SOURCES),--sources $(SOURCES),--set $(SET))

parity:
	$(PYTHON) -m figures.make_parity $(JUNIT) --tag $(TAG)
	$(PYTHON) -m figures.make_agreement $(JUNIT) --tag $(TAG)

figures:
	$(PYTHON) -m figures.plot_pipeline
	$(PYTHON) -m figures.plot_distributions
	$(PYTHON) -m figures.plot_bench
	$(PYTHON) -m figures.plot_parity

coverage:
	$(PYTHON) -m tables.make_coverage $(if $(PRICU),--pricu $(PRICU))

tables:
	$(PYTHON) -m tables.make_tables $(if $(RUN),--run $(RUN))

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
