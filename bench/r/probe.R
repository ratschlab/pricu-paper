#!/usr/bin/env Rscript
# Helpers that run outside the measured processes. Each prints one JSON line.
#
#   Rscript probe.R session            R, package versions, BLAS/LAPACK, OpenMP, default threads
#   Rscript probe.R count DIR SOURCE   tables, rows, columns of the fst files in DIR (metadata only)
#
# count mirrors pricu's benchmarks/stages.py parquet_stats: one table per top-level .fst
# file or directory of .fst files, symlinks skipped. Rows are summed, columns come from the first file.

args <- commandArgs(trailingOnly = TRUE)
emit <- function(x) cat(jsonlite::toJSON(x, auto_unbox = TRUE, digits = NA, null = "null"), "\n", sep = "")
ver <- function(p) tryCatch(as.character(utils::packageVersion(p)), error = function(e) NULL)

if (identical(args[1L], "session")) {
  Sys.setenv(RICU_SRC_LOAD = "")
  suppressPackageStartupMessages({
    library(data.table)
    library(fst)
    library(ricu)
  })
  dt_info <- utils::capture.output(dt_n <- getDTthreads(verbose = TRUE))
  emit(list(
    r = paste(R.version$major, R.version$minor, sep = "."),
    platform = R.version$platform,
    packages = lapply(stats::setNames(nm = c("ricu", "data.table", "fst", "fstcore", "readr",
                                             "vroom", "jsonlite", "prt", "backports")), ver),
    blas = basename(extSoftVersion()[["BLAS"]]),
    lapack = basename(La_library()),
    openmp = list(datatable = any(grepl("OpenMP version", dt_info, fixed = TRUE)),
                  fst = tryCatch(isTRUE(fstcore:::hasopenmp()), error = function(e) NA)),
    default_threads = list(datatable = dt_n, fst = threads_fst(),
                           readr = readr::readr_threads()),
    ricu_config_path = nzchar(Sys.getenv("RICU_CONFIG_PATH"))
  ))
} else if (identical(args[1L], "count") && length(args) == 3L) {
  dir <- args[2L]
  src <- args[3L]
  suppressPackageStartupMessages(library(fst))
  tables <- 0L
  rows <- 0
  cols <- 0L
  for (entry in sort(list.files(dir, full.names = TRUE, all.files = FALSE))) {
    if (nzchar(Sys.readlink(entry))) next
    files <- if (dir.exists(entry)) {
      sort(list.files(entry, pattern = "\\.fst$", full.names = TRUE))
    } else if (grepl("\\.fst$", entry)) entry else character(0)
    files <- files[!nzchar(Sys.readlink(files))]
    if (!length(files)) next
    meta <- lapply(files, metadata_fst)
    tables <- tables + 1L
    cols <- cols + length(meta[[1L]]$columnNames)
    rows <- rows + sum(vapply(meta, function(m) as.numeric(m$nrOfRows), numeric(1)))
  }
  Sys.setenv(RICU_SRC_LOAD = "")
  suppressPackageStartupMessages(library(ricu))
  # tables ricu imports: those of the source config with raw files in DIR
  expected <- sum(ricu:::src_file_exist(as_tbl_cfg(load_src_cfg(src)[[1L]]), dir, "raw"))
  emit(list(tables = tables, rows = rows, cols = cols, expected_tables = expected))
} else {
  stop("usage: probe.R session | probe.R count DIR SOURCE")
}
