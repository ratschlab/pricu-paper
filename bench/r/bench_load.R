#!/usr/bin/env Rscript
# Stage "load": attach <source> and load the workload's concepts, merged, at its interval;
# the same call as the harness (generate_grid_reference.R, "merged"). See common.R for the
# arguments. Patched ricu: run under the harness wrapper source_overrides/<source>.R.
#
#   Rscript [<wrapper>] bench_load.R <raw_dir> <source> <out_dir> 1 <ricu_dir> <workloads.json> load_sofa 8

# Finds common.R next to this file: $PRICU_PAPER_BENCH_R_DIR (set by run_campaign.py), else the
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
  bench_attach(a$source)
  t_work <- bench_now()
  x <- ricu::load_concepts(a$wl$concepts, a$source, interval = bench_interval(a$wl),
                           merge_data = TRUE, verbose = FALSE)
  t_end <- bench_now()
  list(attach_s = round(t_work - t, 4), work_s = round(t_end - t_work, 4),
       rows = nrow(x), cols = ncol(x))
})
