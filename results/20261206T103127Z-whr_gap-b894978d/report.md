# Happiness-gap decomposition, WHR 2015-2019

## 1. Decision outcome

Decision outcome: supported. This report is written only after the critic (D3) passes.

The pooled Delta_material is -0.4163 with interval [-0.4763, -0.3594].

## 2. Panel

The analysis panel has 781 country-year rows: 100 benchmark rows (20 per year) and 681 non-benchmark rows. The panel covers 164 canonical countries; 146 appear in all five raw years and 145 in all five panel years after the 2018 United Arab Emirates drop.

## 3. Pooled tercile shares

| Tercile | n | s_material | s_institutional | s_generosity | s_unexplained | s_gdp | mr_material |
|---|---:|---:|---:|---:|---:|---:|---:|
| bottom | 227 | 0.7068 | 0.1315 | 0.0242 | 0.1376 | 0.3363 | 0.7239 |
| middle | 227 | 0.5196 | 0.1732 | 0.0573 | 0.2500 | 0.2326 | 0.5650 |
| top | 227 | 0.2905 | 0.2367 | 0.1055 | 0.3674 | 0.0961 | 0.2969 |

s_gdp is a component of s_material, not a fifth group.

mr_material is the mean-of-country-ratios robustness measure from plan.md; the s_ columns are ratios of sums.

## 4. Delta_material

Delta_material = s_material(top tercile) - s_material(bottom tercile).

| Scope | Estimate | CI low | CI high |
|---|---:|---:|---:|
| Pooled | -0.4163 | -0.4763 | -0.3594 |
| 2015 | -0.4390 | -0.4983 | -0.3820 |
| 2016 | -0.3839 | -0.4527 | -0.3170 |
| 2017 | -0.4059 | -0.4745 | -0.3394 |
| 2018 | -0.4083 | -0.4781 | -0.3398 |
| 2019 | -0.4429 | -0.5096 | -0.3800 |

All intervals are 95% CIs.

## 5. Sensitivities

| Scope | Estimate | CI low | CI high |
|---|---:|---:|---:|
| 2015-2017 | -0.4104 | -0.4729 | -0.3520 |
| no 2018 | -0.4185 | -0.4757 | -0.3632 |
| recomputed terciles | — | -0.4859 | -0.3419 |

## 6. Flips

No year is a flip: every per-year estimate is negative.

## 7. Limitations

- Cross-year comparability is assumed, not proven: the 2018 edition renames Family to Social support and Trust to Perceptions of corruption.
- Terciles are sorted on GDP, so a lower GDP share in the top tercile is partly mechanical; the GDP-only secondary share is shown next to the material share to make this explicit.
- 'Unexplained' is the remainder after the six components, not a measured latent variable; it includes the dystopia contribution.
- The panel is unbalanced: not every canonical country appears in all five years (see the country counts above).
- 2015/2016 ranks have ties; use Score for the benchmark, not rank.
- The benchmark mean is fixed at its full-sample value in every replicate, so the interval does not reflect uncertainty about the benchmark itself.
- The 2018 United Arab Emirates row is dropped because its Perceptions of corruption value is missing, so the 2018 benchmark is taken from the remaining rows.
- This is an accounting decomposition, not a causal analysis.

## 8. Sources

| Content | Results file | Producing module |
|---|---|---|
| Panel counts | validation.json | load.py |
| Pooled tercile shares | tercile_shares.csv | analyse.py |
| Delta_material, sensitivities, flips | bootstrap.json | analyse.py |
| Limitations | configs/whr_gap.toml [report] | report.py |
