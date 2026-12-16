#!/usr/bin/env Rscript
# Attach <source> and load merged concepts at the workload's interval.
# Follows the harness call in generate_grid_reference.R ("merged"). Patched ricu uses
# source_overrides/<source>.R. See common.R for arguments.
#
#   Rscript [<wrapper>] bench_load.R <raw_dir> <source> <out_dir> 1 <ricu_dir> <workloads.json> load_sofa 8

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
