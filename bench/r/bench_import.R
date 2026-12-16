#!/usr/bin/env Rscript
# Stage "import": ricu::import_src of all tables of <source> from the raw files linked
# into <ricu_dir>/<source>. run_bench.py prepares that directory and counts the fst files
# afterwards, outside this process. Stock ricu, except for the sources that stock ricu
# cannot import (ricu_import_patched in config/bench.json), which run under their harness wrapper.
# See common.R for the arguments.
#
#   Rscript [<wrapper>] bench_import.R <raw_dir> <source> <out_dir> 1 <ricu_dir> <workloads.json> import <threads>

# Finds common.R next to this file: $PRICU_PAPER_BENCH_R_DIR (set by run_bench.py), else the
# path of this file (sourced by a harness wrapper, or run by Rscript).
local({
  d <- Sys.getenv("PRICU_PAPER_BENCH_R_DIR")
  if (!nzchar(d)) {
    f <- tryCatch(sys.frame(1L)$ofile, error = function(e) NULL)
    if (is.null(f)) f <- sub("^--file=", "", grep("^--file=", base::commandArgs(FALSE), value = TRUE))
    d <- dirname(normalizePath(f))
  }
  source(file.path(d, "common.R"))
})

bench_run(function(a) {
  t <- bench_now()
  ricu::import_src(a$source, data_dir = file.path(a$ricu_dir, a$source), force = TRUE,
                   verbose = FALSE)
  list(attach_s = 0, work_s = round(bench_now() - t, 4))
})
