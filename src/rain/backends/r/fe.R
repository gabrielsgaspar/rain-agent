# Rain R backend: linear regression with fixed effects (fixest::feols).
#
# Usage: Rscript fe.R <spec.json> <data.csv> <results.json>
#
# The kernel calls this; researchers should use `rain estimate`. The contract is
# "specification + data in, results.json out" (ADR 0001, section 2). This script never
# writes ledger entries: the kernel records the spec, the read and the run around it.
#
# Every R estimator defines rain_fit(spec, data), which returns the results list, and runs
# itself only when called as a script. draws.R sources it to run power simulations.

needed <- c("jsonlite", "fixest")
missing <- needed[!vapply(needed, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing) > 0) {
  cat("RAIN_MISSING_R_PACKAGES:", paste(missing, collapse = ","), "
", file = stderr())
  quit(status = 3)
}
suppressPackageStartupMessages({
  library(jsonlite)
  library(fixest)
})

rain_fit <- function(spec, data) {
  as_terms <- function(x) if (is.null(x)) character(0) else as.character(x)
  quote_name <- function(x) paste0("`", x, "`")

  rhs <- c(as_terms(spec$treatment), as_terms(spec$controls))
  if (length(rhs) == 0) stop("the specification has no treatment and no controls")
  fe <- as_terms(spec$fixed_effects)
  fml_text <- paste(quote_name(spec$outcome), "~", paste(quote_name(rhs), collapse = " + "))
  if (length(fe) > 0) fml_text <- paste(fml_text, "|", paste(quote_name(fe), collapse = " + "))
  fml <- stats::as.formula(fml_text)

  cluster <- spec$cluster
  has_cluster <- !is.null(cluster) && length(cluster) == 1 && nzchar(cluster)
  model <- if (has_cluster) {
    fixest::feols(fml, data = data, cluster = stats::as.formula(paste("~", quote_name(cluster))),
                  notes = FALSE)
  } else {
    fixest::feols(fml, data = data, vcov = "hetero", notes = FALSE)
  }

  ct <- fixest::coeftable(model)
  ci <- stats::confint(model, level = 0.95)
  estimates <- list()
  for (term in rownames(ct)) {
    clean <- gsub("`", "", term)
    estimates[[clean]] <- list(
      estimate = unname(ct[term, 1]),
      se = unname(ct[term, 2]),
      ci_low = unname(ci[term, 1]),
      ci_high = unname(ci[term, 2]),
      p_value = unname(ct[term, 4])
    )
  }

  n_in <- nrow(data)
  n_out <- stats::nobs(model)
  dropped <- setNames(list(), character(0))  # serialises as {} not []
  if (n_in > n_out) dropped[["removed_by_fixest_na_or_singleton"]] <- n_in - n_out

  n_clusters <- NULL
  if (has_cluster) {
    n_clusters <- length(unique(data[[cluster]][stats::complete.cases(data[, c(spec$outcome, rhs, fe), drop = FALSE])]))
  }

  results <- list(
    estimator = "fe",
    backend = "r",
    backend_versions = list(
      R = paste(R.version$major, R.version$minor, sep = "."),
      fixest = as.character(utils::packageVersion("fixest"))
    ),
    formula = fml_text,
    vcov = if (has_cluster) paste("cluster:", cluster) else "heteroskedasticity-robust",
    estimates = estimates,
    n_obs = as.integer(n_out),
    rows = list(`in` = as.integer(n_in), out = as.integer(n_out), dropped = dropped),
    diagnostics = list(n_clusters = n_clusters)
  )
  results
}

if (sys.nframe() == 0L) {
  args <- commandArgs(trailingOnly = TRUE)
  if (length(args) != 3) {
    stop("usage: Rscript fe.R <spec.json> <data.csv> <results.json>")
  }
  spec <- jsonlite::read_json(args[[1]], simplifyVector = TRUE)
  data <- utils::read.csv(args[[2]], check.names = FALSE, stringsAsFactors = FALSE)
  jsonlite::write_json(rain_fit(spec, data), args[[3]], auto_unbox = TRUE, digits = NA,
                       null = "null", pretty = TRUE)
}
