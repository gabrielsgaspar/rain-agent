# Rain R backend: sharp regression discontinuity (rdrobust, rddensity).
#
# Usage: Rscript rd.R <spec.json> <data.csv> <results.json>
#
# The kernel calls this; researchers should use `rain estimate`. The contract is
# "specification + data in, results.json out" (ADR 0001, section 2). This script never
# writes ledger entries.
#
# Where each number goes decides who may see it (floor rule 4):
# - estimates$rd and estimates$robustness use the outcome (outcome; hidden from the learner);
# - diagnostics never touch the outcome (process): the density test, covariate balance,
#   counts near the cutoff and the donut. Nothing in diagnostics may depend on the outcome,
#   not even through a bandwidth chosen from it.

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 3) {
  stop("usage: Rscript rd.R <spec.json> <data.csv> <results.json>")
}
needed <- c("jsonlite", "rdrobust", "rddensity")
missing <- needed[!vapply(needed, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing) > 0) {
  cat("RAIN_MISSING_R_PACKAGES:", paste(missing, collapse = ","), "\n", file = stderr())
  quit(status = 3)
}

spec <- jsonlite::read_json(args[[1]], simplifyVector = TRUE)
data <- utils::read.csv(args[[2]], check.names = FALSE, stringsAsFactors = FALSE)

as_terms <- function(x) if (is.null(x) || length(x) == 0) character(0) else as.character(x)
as_num <- function(x) if (is.null(x) || length(x) == 0) NULL else as.numeric(x)
empty_object <- function() setNames(list(), character(0)) # serialises as {} not []

cutoff <- if (is.null(spec$cutoff)) 0 else as.numeric(spec$cutoff)
h_fixed <- as_num(spec$bandwidth)
donut <- as_num(spec$donut)
if (is.null(donut)) donut <- 0
covariates <- as_terms(spec$covariates)
predetermined <- as_terms(spec$predetermined)
cluster <- as_terms(spec$cluster)
placebos <- as_num(unlist(spec$placebo_cutoffs))
running <- spec$running_variable
outcome <- spec$outcome

# --- Rows ---------------------------------------------------------------------------------
n_in <- nrow(data)
used <- c(outcome, running, covariates, cluster)
complete <- stats::complete.cases(data[, used, drop = FALSE])
in_donut <- abs(data[[running]] - cutoff) < donut
keep <- complete & !in_donut
sample <- data[keep, , drop = FALSE]
dropped <- empty_object()
if (sum(!complete) > 0) dropped[["missing_values"]] <- sum(!complete)
if (sum(complete & in_donut) > 0) dropped[["donut"]] <- sum(complete & in_donut)

fit <- function(y, x, c, rows, h = NULL, b = NULL) {
  covs <- if (length(covariates) > 0) as.matrix(data[rows, covariates, drop = FALSE]) else NULL
  cl <- if (length(cluster) > 0) data[rows, cluster] else NULL
  rdrobust::rdrobust(y, x, c = c, p = 1, kernel = "triangular", bwselect = "mserd",
                     h = h, b = b, covs = covs, cluster = cl)
}

# Conventional point estimate; robust bias-corrected SE, interval and p-value (CCT 2014).
term <- function(est, extra = list()) {
  c(list(
    estimate = unname(est$coef[1, 1]),
    se = unname(est$se[3, 1]),
    ci_low = unname(est$ci[3, 1]),
    ci_high = unname(est$ci[3, 2]),
    p_value = unname(est$pv[3, 1]),
    estimate_bias_corrected = unname(est$coef[2, 1]),
    h_left = unname(est$bws[1, 1]),
    h_right = unname(est$bws[1, 2]),
    b_left = unname(est$bws[2, 1]),
    b_right = unname(est$bws[2, 2]),
    n_left = as.integer(est$N_h[1]),
    n_right = as.integer(est$N_h[2])
  ), extra)
}

rows <- which(keep)
main <- fit(data[rows, outcome], data[rows, running], cutoff, rows, h = h_fixed)
h_main <- main$bws[1, ]
b_main <- main$bws[2, ]

# --- Robustness (uses the outcome) -----------------------------------------------------------
robustness <- list()
for (k in c(half = 0.5, double = 2)) {
  name <- if (k == 0.5) "bandwidth_half" else "bandwidth_double"
  est <- fit(data[rows, outcome], data[rows, running], cutoff, rows, h = k * h_main, b = k * b_main)
  robustness[[name]] <- term(est, list(scale = k))
}
for (i in seq_along(placebos)) {
  pc <- placebos[[i]]
  side <- if (pc < cutoff) "left" else "right"
  # One side of the true cutoff only, so the real jump cannot leak into the placebo.
  on_side <- rows[if (side == "left") data[rows, running] < cutoff else data[rows, running] >= cutoff]
  est <- fit(data[on_side, outcome], data[on_side, running], pc, on_side)
  robustness[[paste0("placebo_", i)]] <- term(est, list(cutoff = pc, side = side))
}

estimates <- list(rd = term(main, list(kernel = "triangular", p = 1L,
                                       bwselect = if (is.null(h_fixed)) "mserd" else "fixed")),
                  robustness = robustness)

# --- Diagnostics (never use the outcome) ---------------------------------------------------
x_all <- data[[running]][!is.na(data[[running]])]
dens <- rddensity::rddensity(X = x_all, c = cutoff)
density <- list(
  test = "rddensity (Cattaneo, Jansson and Ma 2020)",
  t = unname(dens$test$t_jk),
  p_value = unname(dens$test$p_jk),
  h_left = unname(dens$h$left),
  h_right = unname(dens$h$right),
  n_left = as.integer(dens$N$eff_left),
  n_right = as.integer(dens$N$eff_right)
)

balance <- empty_object()
for (v in predetermined) {
  ok <- !is.na(data[[v]]) & !is.na(data[[running]]) & !in_donut
  if (length(cluster) > 0) ok <- ok & !is.na(data[[cluster]])
  r <- which(ok)
  cl <- if (length(cluster) > 0) data[r, cluster] else NULL
  est <- rdrobust::rdrobust(data[r, v], data[r, running], c = cutoff, p = 1,
                            kernel = "triangular", bwselect = "mserd", cluster = cl)
  t <- term(est)
  balance[[v]] <- list(estimate = t$estimate, se = t$se, p_value = t$p_value,
                       h = t$h_left, n_left = t$n_left, n_right = t$n_right,
                       flagged = t$p_value < 0.05)
}

# Counts near the cutoff, in a bandwidth that does not come from the outcome: the spec's
# fixed bandwidth if it gives one, else the density test's (it uses the running variable only).
x_kept <- data[[running]][!is.na(data[[running]]) & !in_donut]
near <- if (!is.null(h_fixed)) {
  list(source = "spec", h_left = h_fixed, h_right = h_fixed)
} else {
  list(source = "density test", h_left = density$h_left, h_right = density$h_right)
}
near$n_left <- sum(x_kept < cutoff & x_kept >= cutoff - near$h_left)
near$n_right <- sum(x_kept >= cutoff & x_kept <= cutoff + near$h_right)

n_x <- length(x_all)
diagnostics <- list(
  density = density,
  balance = balance,
  balance_flagged = I(as.character(names(Filter(function(b) isTRUE(b$flagged), balance)))),
  near_cutoff = near,
  donut = list(radius = donut, dropped = sum(!is.na(data[[running]]) & in_donut),
               share_dropped = if (n_x > 0) sum(!is.na(data[[running]]) & in_donut) / n_x else 0)
)

results <- list(
  estimator = "rd",
  backend = "r",
  backend_versions = list(
    R = paste(R.version$major, R.version$minor, sep = "."),
    rdrobust = as.character(utils::packageVersion("rdrobust")),
    rddensity = as.character(utils::packageVersion("rddensity"))
  ),
  formula = sprintf("rdrobust(%s ~ %s, c = %s, p = 1, kernel = triangular, %s%s%s)",
                    outcome, running, format(cutoff),
                    if (is.null(h_fixed)) "bwselect = mserd" else paste("h =", format(h_fixed)),
                    if (length(covariates) > 0) paste(", covs =", paste(covariates, collapse = " + ")) else "",
                    if (donut > 0) paste(", donut =", format(donut)) else ""),
  vcov = if (length(cluster) > 0) paste("cluster:", cluster) else "nearest-neighbour (rdrobust vce = nn)",
  estimates = estimates,
  n_obs = as.integer(sum(keep)),
  rows = list(`in` = as.integer(n_in), out = as.integer(sum(keep)), dropped = dropped),
  diagnostics = diagnostics
)

jsonlite::write_json(results, args[[3]], auto_unbox = TRUE, digits = NA, null = "null", pretty = TRUE)
