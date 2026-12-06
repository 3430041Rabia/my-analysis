# plan.md

Status: approved, 2026-12-03.
Question: where does a country's happiness gap to the happiest 20 countries
come from (income, social support, health, freedom, trust, generosity,
unexplained), and does it differ between lower- and higher-income terciles?

## 1. Locked decisions

- Country-year is the unit; Score is the outcome; all six components enter
  with a plus sign as contributions in score points.
- 2018 UAE: drop the row (156 -> 155); log n_before, n_after, reason.
  2018 benchmark = top 20 of the remaining rows. Sensitivity: no 2018.
- Benchmark = per-year mean of the top 20 by Score; benchmark rows are
  excluded from the tercile comparison.
- Terciles = within-year quantiles of the GDP component, non-benchmark rows
  only; pooled primary, per-year always reported.
- Share = ratio of sums (primary); mean of country ratios (robustness).
- All five years primary; 2015-2017 only is a robustness check.
- Grouping: material = GDP + social support + health; institutional = freedom
  + trust; generosity separate; unexplained = remainder. GDP-only secondary.
- Delta_material = s_material(top tercile) - s_material(bottom tercile).
  Supported only if the pooled Delta_material 95% CI upper bound < 0 and the
  sign is the same in >=4 of 5 years. Any-year flips are a caveat.

## 2. Data and config

- Raw data: data/raw/2015.csv ... 2019.csv, read-only; 782 raw rows.
- Analysis panel: 781 rows after the UAE drop; 681 non-benchmark rows.
- Remainder = score - sum(six). For 2015-2017 it matches the published
  Dystopia Residual within 0.001; for 2018-2019 it is the only leftover.
- One TOML config per dataset+question, e.g. configs/whr_gap.toml: outcome,
  components, grouping, benchmark size, years, column map, aliases, canonical
  names, expected rows, hashes, known NaNs/drops, seed, bootstrap reps.
- The config also names the decision inputs (direction, minimum matching
  years), the sensitivity scopes, the remainder group, the primary group, the
  tercile variable, the panel path, the report title, the drop note, and the
  years (the year count in the report comes from the configured years). Two
  fixed labels remain: the bootstrap.json key and the analysis summary use the
  literal name `delta_material` whatever the primary group is called, and the
  console summary printer in __main__.py still hard-codes the bottom/middle/top
  labels, the gdp keys and Delta_material, so a config must use those tier
  labels and tercile variable for the printed summary.
- Dataset facts live in the config, except for the two fixed labels above.

## 3. Estimand

For year t, B_t = the top `benchmark_size` country-years by Score. For non-benchmark i:

    gap_i = mean_{j in B_t}(score_j) - score_i
    g_ik  = mean_{j in B_t}(x_jk)   - x_ik
    g_ir  = mean_{j in B_t}(remainder_j) - remainder_i

Identity: gap_i = sum_k g_ik + g_ir (checked to 1e-9).
Group gaps: material = gdp+social+health; institutional = freedom+trust;
generosity = generosity; unexplained = remainder.
Primary share in a tercile: s_g = sum_i g_ig / sum_i gap_i.
Delta_material = s_material(top tercile) - s_material(bottom tercile).
Secondary: mean of g_ig/gap_i; GDP-only share s_gdp = sum_i g_i,gdp /
sum_i gap_i. Only non-benchmark rows enter, so gap_i >= 0; a Score tie at the
benchmark boundary would give gap_i = 0, so the analysis requires gap_i > 0 at
runtime and stops otherwise. For each year bootstrap.json records
benchmark.per_year[].boundary_gap = lowest benchmark Score minus the best
non-benchmark Score, with a boundary_tie flag.

## 4. Terciles and bootstrap

- Terciles: within each year, sort non-benchmark rows by GDP ascending then
  country name ascending. Let `k1 = floor(n/3 + 0.5)` and
  `k2 = floor(2n/3 + 0.5)` (half-up, not Python’s banker’s round). Bottom =
  the first `k1` rows, middle = rows `k1..k2-1`, top = the rest. This cuts at
  the 1/3 and 2/3 positions and splits any GDP tie at a cut by country name.
  Log the order-statistic cut values, the linear 1/3 and 2/3 quantiles, and
  the sizes.
- A country-year is in exactly one within-year tercile; pooled aggregates
  the 681 rows, per-year estimates are always reported.
- Cluster bootstrap by country (all rows of a resampled country), 10,000
  replicates, seed 20261202, PCG64, 95% percentile CI. The benchmark mean is
  fixed at its full-sample value in every replicate; only non-benchmark rows
  are resampled. The confidence interval therefore does not reflect uncertainty
  about the benchmark itself.
- Fixed terciles primary; recomputing terciles per replicate is a
  sensitivity. No empty tercile in any replicate, else fail.

## 5. Decision rule

Supported if (D1) the pooled 95% CI upper bound for Delta_material =
s_material(top tercile) - s_material(bottom tercile) is below 0, (D2) the
per-year Delta_material matches the configured direction (`direction`, negative
for this dataset) in at least `min_matching_years` of the configured years
(4 of 5 for this dataset; any year whose estimate does not match the direction
is a flip and is reported as a caveat), and (D3) the critic passes. Wrong if D1
or D2 fails, or the critic fails. Only direction = "negative" is supported;
any other value stops with a clear error before the analysis runs. Report
every flip as a caveat; report the configured sensitivity scopes (2015-2017
only and no-2018 for this dataset) alongside.

## 6. Package and pipeline

    uv run python -m my_analysis run --config configs/whr_gap.toml

Four modules in src/my_analysis/ (plus __init__.py and a thin __main__.py):
1. load.py    - config, raw read, harmonise, drop log, panel.
2. analyse.py - benchmark, decomposition, terciles, bootstrap.
3. critic.py  - 10 checks derived from data/README.md rules R1-R10.
4. report.py  - render report.md from results files only.
No scripts/ folder, no LLM parser, no model-call log.

## 7. Critic (10 checks)

C1  R1 schema, years, row counts and hashes match config.
C2  R2 one row per (year, country); no duplicate country in a year.
C3  R3 every raw name is in aliases or is a configured canonical name.
C4  R4 no missing analysis values after the logged UAE drop.
C5  R5 published residual, in every year whose column map has a published
    residual, within the configured tolerance of score - sum(components); the
    remainder identity is by construction, not a check.
C6  R6 exactly the configured benchmark size per year; benchmark and terciles
    disjoint.
C7  R7 three non-empty terciles per year; each non-benchmark row in one.
C8  R8 aggregate group shares sum to 1 (1e-9); GDP-only secondary present.
C9  R9 bootstrap seed/reps/no empty groups; decision recomputed from results.
C10 R10 every report number traces to results; row log complete; no causal
    language.
Any failure: nonzero exit, critic_report.json, no report.md.

## 8. Outputs and verification

results/<run_id>/: validation.json, decomposition.csv, tercile_shares.csv,
bootstrap.json, critic_report.json, report.md, run_manifest.json, row_log.csv.
data/derived/panel.csv is generated; data/raw is never written.

Run the one command on the bundled config; expect C1-C10 to pass. Spot checks:
Finland 2019 (7.769 = 5.055 + 2.714) checks the score identity in the panel;
Finland 2019 is a benchmark row, so it does not appear in decomposition.csv;
2018 UAE row absent; 781 rows; 100 benchmark rows; 681 non-benchmark rows.
Unit tests cover identity, name
mapping, terciles, share sums, bootstrap reproducibility and a failing critic.

## 9. Assumptions and limits

- Cross-year comparability is assumed, not proven (2018 renames Family ->
  Social support and Trust -> Perceptions of corruption).
- Terciles are sorted on GDP, so a lower GDP share in the top tercile is
  partly mechanical; the GDP-only secondary makes this explicit.
- "Unexplained" is the remainder, not a measured latent variable; it includes
  the dystopia contribution.
- The panel is unbalanced (164 canonical countries; 146 in all five raw years
  (145 on the analysis panel after the UAE drop)).
- 2015/2016 ranks have ties; benchmark uses Score, ties by country name. The
  decomposition is accounting, not causal.
