# make aggregates SET=demo|full   per-stay values -> results/aggregates/<set>/ (needs imported data)
# make aggregates SOURCES=mimic   one source at a time
# make figures                    out/distributions_*.pdf from results/ only
# make check                      tests, including the small-cell scan of results/
PYTHON ?= .venv/bin/python
SET ?= demo
export POLARS_MAX_THREADS ?= 8

.PHONY: aggregates figures check demo bench tables

aggregates:
	$(PYTHON) -m figures.make_aggregates $(if $(SOURCES),--sources $(SOURCES),--set $(SET))

figures:
	$(PYTHON) -m figures.plot_distributions

check:
	$(PYTHON) -m pytest -q

demo bench tables:
	@echo "make $@: not implemented yet"; exit 1
