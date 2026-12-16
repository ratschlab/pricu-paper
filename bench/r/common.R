# bench_import.R, bench_load.R and bench_grid.R load common.R from
# $PRICU_PAPER_BENCH_R_DIR set by run_bench.py, or from beside the stage script.
# Harness wrappers check <source> and write provenance under <out_dir>.
#
#   <raw_dir> <source> <out_dir> <interval_h> <ricu_dir> <workloads.json> <workload> <threads>
#
#   raw_dir   parent of <source>/ for the harness wrapper
#   ricu_dir  RICU_DATA_PATH. <ricu_dir>/<source> holds the fst import or raw links for bench_import.R
#   threads   data.table, fst and readr thread caps
#
# The JSON report includes counts, import_pkg_s, attach_s, work_s, thread caps
# before and after work, and active harness patches. Warnings and messages are counted and
# suppressed. Errors report the condition class and function name, never the message, which can
# echo data values.
# Keep functions under bench_ to leave the wrapper's PATCHES, output_dir and target_args intact.

bench_now <- function() proc.time()[["elapsed"]]

bench_args <- function() {
  a <- commandArgs(trailingOnly = TRUE)  # the wrapper's version when wrapped
  if (length(a) != 8L) {
    stop("usage: <raw_dir> <source> <out_dir> <interval_h> <ricu_dir> ",
         "<workloads.json> <workload> <threads>")
  }
  wl <- jsonlite::fromJSON(a[6L], simplifyVector = TRUE)$workloads[[a[7L]]]
  if (is.null(wl)) stop("unknown workload")
  list(source = a[2L], ricu_dir = a[5L], workload = a[7L], wl = wl,
       threads = as.integer(a[8L]))
}

bench_set_threads <- function(n) {
  data.table::setDTthreads(n)
  fst::threads_fst(n)
  options(readr.num_threads = n)
  invisible(NULL)
}

bench_thread_state <- function() {
  list(datatable = data.table::getDTthreads(), fst = fst::threads_fst(),
       readr = getOption("readr.num_threads"))
}

bench_patches <- function() {
  g <- globalenv()
  if (!exists("PATCHES", envir = g, inherits = FALSE)) return(character(0))
  p <- get("PATCHES", envir = g)
  get("pricu_assert_ricu_patches", envir = g)(p)  # stops unless all are live
  p
}

bench_interval <- function(wl) as.difftime(wl$interval_h, units = "hours")

bench_attach <- function(src) {
  ricu::attach_src(src, data_dir = ricu::src_data_dir(src), assign_env = globalenv())
}

bench_where <- function(e) {
  cl <- conditionCall(e)
  if (is.null(cl)) return(NA_character_)
  f <- cl[[1L]]
  substr(if (is.name(f)) as.character(f) else deparse(f, nlines = 1L)[1L], 1L, 60L)
}

bench_emit <- function(x) {
  cat(jsonlite::toJSON(x, auto_unbox = TRUE, digits = NA, null = "null"), "\n", sep = "")
}

# work(args) returns attach_s and work_s, plus rows/cols for load and grid.
bench_run <- function(work) {
  a <- bench_args()
  out <- list(workload = a$workload)
  n_warn <- 0L
  warn_cls <- character(0)
  res <- tryCatch(withCallingHandlers({
    t_pkg <- bench_now()
    # Defer source attachment to the stage.
    Sys.setenv(RICU_DATA_PATH = a$ricu_dir, RICU_SRC_LOAD = "")
    suppressPackageStartupMessages({
      library(data.table)
      library(fst)
    })
    bench_set_threads(a$threads)
    suppressPackageStartupMessages(library(ricu))
    out$patches <- I(bench_patches())
    out$threads_set <- bench_thread_state()
    out$import_pkg_s <- round(bench_now() - t_pkg, 4)
    r <- work(a)
    out$threads_after <- bench_thread_state()
    out[names(r)] <- r
    TRUE
  }, warning = function(w) {
    n_warn <<- n_warn + 1L
    warn_cls <<- union(warn_cls, class(w)[1L])
    invokeRestart("muffleWarning")
  }, message = function(m) invokeRestart("muffleMessage")),
  error = function(e) e)
  out$warnings <- n_warn
  out$warning_classes <- I(warn_cls)
  if (inherits(res, "error")) {
    bench_emit(list(workload = a$workload, error = class(res)[1L], where = bench_where(res),
                    warnings = n_warn))
    quit(save = "no", status = 1L)
  }
  bench_emit(out)
  invisible(NULL)
}
