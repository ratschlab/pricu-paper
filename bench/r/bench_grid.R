#!/usr/bin/env Rscript
# Stage "grid": per-stay grid of the workload's dynamic concepts plus its static concepts.
# It follows the end-to-end block (mv_dyn, mv_sta) of the harness's generate_grid_reference.R:
# stay_windows, then expand to the clipped grid, then left-join
# load_concepts(merge_data = TRUE) onto the grid. Static concepts are loaded once and
# restricted to the stays. pricu's extract_ts(clip=True, static=...) is validated against
# this. See common.R for the arguments.
#
#   Rscript [<wrapper>] bench_grid.R <raw_dir> <source> <out_dir> 1 <ricu_dir> <workloads.json> grid 8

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
  wl <- a$wl
  if (!isTRUE(wl$clip)) stop("bench_grid.R implements clip = TRUE only")
  src <- a$source
  iv <- bench_interval(wl)
  t <- bench_now()
  bench_attach(src)
  t_work <- bench_now()
  sw <- ricu::stay_windows(src, id_type = "icustay", interval = iv)
  grid <- ricu::expand(ricu::as_win_tbl(sw, index_var = "start", dur_var = "end",
                                        interval = iv))
  dyn <- merge(grid, ricu::load_concepts(wl$concepts, src, interval = iv,
                                         merge_data = TRUE, verbose = FALSE),
               all.x = TRUE)
  out <- list(rows = nrow(dyn), cols = ncol(dyn))
  if (length(wl$static)) {
    sta <- ricu::load_concepts(wl$static, src, merge_data = TRUE, verbose = FALSE)
    idv <- ricu::id_vars(sta)
    sta <- sta[sta[[idv]] %in% unique(sw[[idv]]), ]
    out$static_rows <- nrow(sta)
    out$static_cols <- ncol(sta)
  }
  t_end <- bench_now()
  c(list(attach_s = round(t_work - t, 4), work_s = round(t_end - t_work, 4)), out)
})
