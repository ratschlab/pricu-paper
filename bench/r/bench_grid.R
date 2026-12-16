#!/usr/bin/env Rscript
# Build the clipped per-stay grid and restrict static concepts to its stays.
# Follows mv_dyn and mv_sta in the harness's generate_grid_reference.R for
# extract_ts(clip=True, static=...). Apply stay_windows and expand, then left-join
# load_concepts(merge_data = TRUE). See common.R for arguments.
#
#   Rscript [<wrapper>] bench_grid.R <raw_dir> <source> <out_dir> 1 <ricu_dir> <workloads.json> grid 8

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
