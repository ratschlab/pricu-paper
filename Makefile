# make aggregates SET=demo|full   per-stay values -> results/aggregates/<set>/ (needs imported data)
# make aggregates SOURCES=mimic   one source at a time
# make parity JUNIT=<dir> TAG=<t>  validation JUnit XML -> results/parity/parity_matrix.csv
# make figures                    out/distributions_*.pdf, bench_*.pdf, parity_matrix.pdf from results/ only
# make tables                     out/bench_*.tex, bench_summary.csv, parity_summary.tex from results/ only
# make check                      tests, including the small-cell scan of results/
PYTHON ?= .venv/bin/python
SET ?= demo
export POLARS_MAX_THREADS ?= 8

.PHONY: aggregates parity figures tables check demo bench

aggregates:
	$(PYTHON) -m figures.make_aggregates $(if $(SOURCES),--sources $(SOURCES),--set $(SET))

parity:
	$(PYTHON) -m figures.make_parity $(JUNIT) --tag $(TAG)

figures:
	$(PYTHON) -m figures.plot_distributions
	$(PYTHON) -m figures.plot_bench
	$(PYTHON) -m figures.plot_parity

tables:
	$(PYTHON) -m tables.make_tables

check:
	$(PYTHON) -m pytest -q

demo bench:
	@echo "make $@: not implemented yet"; exit 1
