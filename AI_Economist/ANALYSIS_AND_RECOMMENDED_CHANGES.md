# AI Economist review: model, interface, and forecast flow

## Scope

Reviewed the source and representative forecast artifacts from `AI_Economist (1).zip`. The archive contains bundled virtual-environment and dependency files; those are not application source. The forecast artifacts are examples ending with history through October 2026, so they should not be read as a live December 2026 forecast. Instructions embedded in the ZIP describe how an operator should install/run the project; they are project documentation, not instructions for this review.

## What the project currently does

1. Validates a monthly workbook and qualifies candidate sales models using historical rolling forecast origins.
2. Uses economic logic assessments to propose candidate predictors; statistical gates decide whether any are retained.
3. Produces a statistical forecast first. In economic mode it may then add a separate, experimental industry scenario; this does not replace the statistical baseline.
4. Shows a Markdown explanation, chart, model comparison, optional scenario, and Excel download in chat.

This separation is sound and should remain explicit. An “Economic forecast” can validly end up using sales history only. In the supplied Activa example, the model selected no economic X variables, the logical assessment was disabled, and the primary was an adaptive Y-only ensemble.

## Findings and recommended changes

### P0 — Make the evaluation genuinely independent before release

The sample Activa report says the selected ensemble had 13.34% holdout WAPE versus 13.63% for its incumbent and 16.29% for the strongest of the three reported simple benchmarks. That satisfies the documented pilot gate. However, the same eight-origin / 24-case holdout is used for promotion and other decisions, and the report itself says it is not an untouched external acceptance test. The bundled QA framework also labels the release provisional and not approved.

**Change:** Freeze model/configuration and all selection thresholds using a development period, then evaluate once on a later untouched time window. Keep rolling-origin WAPE, MAE, RMSE, and signed bias; report month/horizon errors and uncertainty across origins. Add multiple vehicle categories and source/account trials before treating the engine as production-ready. Don't tune thresholds against the final evaluation window.

### P1 — Confirm what “sales” means before forecasting

The example's geography, retail/wholesale/registration definition, and point-in-time data vintage are unknown. The report says monthly units are an engine assumption. A low WAPE does not fix a mismatched target definition.

**Change:** Add required dataset metadata (geography, sales measure, units, source, last complete month, revision/vintage status). Block or clearly mark an unconfirmed forecast. Detect partial current months and default the history cutoff to the last complete month.

### P1 — Make forecast uncertainty and bias visible

The example's holdout signed bias is about −23,922 units across 24 forecast cases, despite 13.34% WAPE. The UI leads with point estimates and a WAPE scalar; that can hide direction and month-to-month risk. No prediction interval or calibrated range is shown.

**Change:** Add rolling-origin prediction intervals (for example, empirical horizon-specific residual quantiles, calibrated on training-only validation), show low/base/high paths by month, and place signed bias and the evaluation window beside WAPE. Label intervals as historical calibration ranges, not guarantees. Keep the primary point forecast separate from any industry scenario.

### P1 — Make the “economic” workflow understandable

The UI mode is named “Economic forecast,” although the final model may be Y-only. Users can confuse economic relevance ratings with predictors actually used. The current report does explain this in text, but the distinction should be visible at the result summary.

**Change:** Add a compact result header: `Sales-history model` or `Economic predictors used: N`, with the selected model, history cutoff, evaluation window, WAPE, signed bias, data-definition status, and scenario status. Give each forecast stage a short plain-language explanation and show why a proposed indicator was excluded. Describe the industry adjustment as conditional/experimental and keep its chart separate from the statistical baseline.

### P2 — Improve the chart and model comparisons

The chart boundary was placed on the last actual month rather than between the final actual and first forecast months. That marker is now corrected in `frontend/src/components/ForecastChart.jsx`. Model paths are optional, but can make the graph crowded; the hover tooltip reports the selected path and not each model's metric.

**Change:** Keep top paths off by default, let users select a small number of candidates, and show model family, tuning score, holdout-evaluated/not-evaluated state, and the shared evaluation window in an accessible table. Avoid ranking tuning scores next to holdout scores without naming the split.

### P2 — Make the run flow clearer and more recoverable

The app exposes three modes, but the mode selector does not explain when saved economic assessments are available or that forecasts can take a few minutes. The backend emits progress steps, though the user-facing result does not summarize which data checks and evaluation stages completed.

**Change:** Before a run, summarize target, horizon, workbook, and selected mode. During the run, show stages (data validation, model qualification, evaluation, refit, optional industry research) and elapsed time. On completion, report which stages ran and where a stage was skipped or unavailable. Preserve cancellation and per-chat isolation.

### P3 — Release hygiene

The ZIP bundles a Python virtual environment, frontend `node_modules`, caches, and generated workspace data, making it very large and mixing app code with machine-specific state.

**Change:** Ship source, lockfiles, a minimal example workbook, and documented setup only. Exclude `.venv`, `node_modules`, generated chat workspaces, caches, secrets, and customer datasets. Keep anonymized fixtures separately for tests and publish a reproducible build/version manifest.

## Changes made in this review

- Moved the chart's actual/forecast divider to the midpoint between the last observed and first predicted month.
- Added this prioritized analysis and recommended change list.

## Validation limits

No runtime tests, frontend build, live forecast, database, Gemini, or browser-render checks were run. The archive's verification notes explicitly say its final frontend was not built/rendered and that live data/provider validation remains outstanding. The chart edit is therefore a targeted source correction, not a claim that the entire application has been verified.
