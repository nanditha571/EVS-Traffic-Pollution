# Research Methodology

1. Preserve raw uploaded datasets separately from cleaned and merged records.
2. Standardize column names, timestamps, numeric values and location names.
3. Reject negative or missing required traffic values and invalid timestamps.
4. Use verified road-segment and monitoring-station coordinates to establish correspondence; names alone are not sufficient for real-data matches.
5. Convert provider timestamps to the configured local timezone for calendar aggregation while retaining original UTC times.
6. Aggregate observations only by a declared measurement interval and a documented completeness threshold; retain missing values as missing.
7. Calculate Pearson and Spearman coefficients only for paired, non-missing, non-constant values.
8. Interpret coefficients at: |r| < 0.1 no meaningful correlation, 0.1–0.3 weak, 0.3–0.5 moderate, 0.5–0.7 strong, >=0.7 very strong.
9. Report p-values descriptively; repeated time-series observations can invalidate ordinary independence assumptions.
10. Identify relative hotspots where both traffic and PM2.5 exceed configurable 75th-percentile thresholds.
11. Correlation does not establish causation.

OpenAQ hourly measurements and TomTom current-flow estimates are stored in provider-specific tables. They are not eligible for the existing traffic-volume correlation until provider metric semantics, geographic mappings, timestamp compatibility and data completeness are all validated.

The independent dashboard can display pollution summaries for the discovered Bengaluru-area OpenAQ station set without traffic matches, but does not attribute station readings to a study locality without a reviewed geographic mapping. The discovery query is centered on Bengaluru with a 25 km radius, not a claim of exhaustive citywide coverage. Hourly OpenAQ readings are reduced to local sensor-days only when at least 18 distinct hourly observations are present; incomplete sensor-days remain excluded, not imputed. The area mean is a mean of eligible sensor-day means, not a population-weighted exposure estimate.

Congestion Analysis is a separate TomTom Flow metric. For a positive free-flow speed, congestion percentage is `clamp(100 × (1 − current speed / free-flow speed), 0, 100)`; records with invalid or non-positive free-flow speed are excluded. The displayed traffic speed is the arithmetic mean of the same valid snapshots in km/h. Collection timestamps describe when the application sampled current-flow data, not a provider historical observation time. No vehicle count is inferred.
