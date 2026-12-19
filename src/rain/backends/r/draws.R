# Rain R backend: run one estimator many times, once per simulated outcome (power checks).
#
# Usage: Rscript draws.R <estimator.R> <spec.json> <data.csv> <results.json>
#
# The data hold the design columns (treatment, controls, fixed effects, clusters) and one
# column per draw, named .rain_draw_1, .rain_draw_2, ... Each draw is put in place of
# spec$outcome and passed to the estimator's own rain_fit(spec, data), so the power check
# uses the real estimator on the real design. Writes the treatment's estimate and standard
# error for every draw. Like every backend script, it never writes ledger entries.

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 4) {
  stop("usage: Rscript draws.R <estimator.R> <spec.json> <data.csv> <results.json>")
}
source(args[[1]])
spec <- jsonlite::read_json(args[[2]], simplifyVector = TRUE)
data <- utils::read.csv(args[[3]], check.names = FALSE, stringsAsFactors = FALSE)

draws <- names(data)[startsWith(names(data), ".rain_draw_")]
if (length(draws) == 0) stop("the data have no .rain_draw_<k> columns")
design <- data[, setdiff(names(data), draws), drop = FALSE]
term <- spec$treatment
se <- numeric(length(draws))
estimate <- numeric(length(draws))
for (k in seq_along(draws)) {
  design[[spec$outcome]] <- data[[draws[[k]]]]
  fit <- rain_fit(spec, design)
  if (is.null(fit$estimates[[term]])) stop(paste("the estimator returned no estimate for", term))
  se[[k]] <- fit$estimates[[term]]$se
  estimate[[k]] <- fit$estimates[[term]]$estimate
}

jsonlite::write_json(
  list(term = term, draws = length(draws), se = I(se), estimate = I(estimate),
       backend_versions = fit$backend_versions, vcov = fit$vcov, n_obs = fit$n_obs),
  args[[4]], auto_unbox = TRUE, digits = NA, pretty = TRUE
)
