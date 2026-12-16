#!/usr/bin/env Rscript
# Import <source> with ricu::import_src from raw links in <ricu_dir>/<source>.
# run_bench.py prepares the links and counts fst files outside the measurement.
# ricu_import_patched in config/bench.json selects sources that need a harness wrapper.
# See common.R for arguments.
#
#   Rscript [<wrapper>] bench_import.R <raw_dir> <source> <out_dir> 1 <ricu_dir> <workloads.json> import <threads>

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
