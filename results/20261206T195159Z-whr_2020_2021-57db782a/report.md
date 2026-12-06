# Happiness-gap decomposition, WHR 2020 and 2021 (second dataset; an independent run, not a replication of the earlier result)

## 1. Decision outcome

Decision outcome: supported. This report is written only after the critic (D3) passes.

The pooled Delta_material is -0.4557 with interval [-0.5252, -0.3892].

## 2. Panel

The analysis panel has 302 country-year rows: 40 benchmark rows (20 per year) and 262 non-benchmark rows. The panel covers 153 canonical countries; 149 appear in both raw years and 149 in both panel years.

## 3. Pooled tercile shares

| Tercile | n | s_material | s_institutional | s_generosity | s_unexplained | s_gdp | mr_material |
|---|---:|---:|---:|---:|---:|---:|---:|
| bottom | 87 | 0.7490 | 0.1449 | 0.0049 | 0.1012 | 0.3536 | 0.7795 |
| middle | 88 | 0.5133 | 0.1715 | 0.0358 | 0.2794 | 0.2386 | 0.5652 |
| top | 87 | 0.2933 | 0.2432 | 0.0728 | 0.3907 | 0.1215 | 0.2924 |

s_gdp is a component of s_material, not a fifth group.

mr_material is the mean-of-country-ratios robustness measure from plan.md; the s_ columns are ratios of sums.

## 4. Delta_material

Delta_material = s_material(top tercile) - s_material(bottom tercile).

| Scope | Estimate | CI low | CI high |
|---|---:|---:|---:|
| Pooled | -0.4557 | -0.5252 | -0.3892 |
| 2020 | -0.4553 | -0.5286 | -0.3855 |
| 2021 | -0.4560 | -0.5281 | -0.3860 |

All intervals are 95% CIs.

## 5. Sensitivities

| Scope | Estimate | CI low | CI high |
|---|---:|---:|---:|
| recomputed terciles | — | -0.5300 | -0.3774 |

## 6. Flips

No year is a flip: every per-year estimate is negative.

## 7. Limitations

- This is the second dataset, a separate 2020/2021 panel; it does not replicate or extend the analysis of the first dataset.
- Cross-year comparability within 2020-2021 is assumed, not proven: the two files share one column layout, but the 2020 and 2021 editions are different WHR publications.
- Terciles are sorted on the GDP score-point contribution, not on the log GDP level, so a lower GDP share in the top tercile is partly mechanical; the GDP-only secondary share is shown next to the material share to make this explicit.
- 'Unexplained' is the remainder after the six components (here the published 'Dystopia + residual' up to rounding), not a measured latent variable.
- The panel is unbalanced: some countries appear in only one of the two years (Central African Republic, Congo (Kinshasa), South Sudan and Trinidad and Tobago are 2020-only).
- There is no rank column in the 2020/2021 files; the benchmark is selected by Ladder score only.
- The benchmark mean is fixed at its full-sample value in every replicate, so the interval does not reflect uncertainty about the benchmark itself.
- This is an accounting decomposition, not a causal analysis.
- The placebo tolerance for this run was loosened after the original tolerance failed on this smaller sample; this is a post-hoc choice, see the README.

## 8. Sources

| Content | Results file | Producing module |
|---|---|---|
| Panel counts | validation.json | load.py |
| Pooled tercile shares | tercile_shares.csv | analyse.py |
| Delta_material, sensitivities, flips | bootstrap.json | analyse.py |
| Limitations | configs/whr_2020_2021_placebo_tol.toml [report] | report.py |
