# data/README.md

This file documents dataset 1 (whr_gap) and explains the rules the critic
enforces (R1-R10). The rule logic is generic; every rule's inline facts name
dataset 1. The authoritative copy of every dataset fact is the dataset's
config (currently `configs/whr_gap.toml`); this README explains the facts and
hashes, and the critic checks the data against the config. A second dataset (2020+2021) now has its own config:
`configs/whr_2020_2021.toml`; its section below documents it.

## Dataset 1: whr_gap (2015-2019)

### Provenance and authoritative config

Five annual World Happiness Report (WHR) country-year tables, 2015-2019, in
data/raw/. The exact edition is not recorded here; verify against the official
WHR appendices before citing. Do not edit these files. The authoritative
dataset facts (row counts, hashes, aliases, canonical names, mappings, known
missing values) live in `configs/whr_gap.toml`; this README explains them, and
the critic checks the data against the config.

### Files

| file | rows | cols | outcome | residual | region |
|---|---:|---:|---|---|---|
| 2015.csv | 158 | 12 | Happiness Score | yes | yes |
| 2016.csv | 157 | 13 | Happiness Score | yes | yes |
| 2017.csv | 155 | 12 | Happiness.Score | yes | no |
| 2018.csv | 156 | 9 | Score | no | no |
| 2019.csv | 156 | 9 | Score | no | no |

782 raw country-years. Analysis panel: 781 after the 2018 UAE drop; 681
non-benchmark country-years.

### Things

#### Country-year

A country in a year. Key: (year, country). One row per key. Properties:
score; six components; remainder; published residual (2015-2017 only); rank;
region (2015-2016 only). It is either benchmark or non-benchmark.

#### Component

One of six score-point contributions: GDP, social support, health, freedom,
trust, generosity. Properties: numeric; enters the score with a plus sign;
belongs to exactly one group in the taxonomy below. GDP-only is also reported
as a secondary share.

#### Benchmark group

The 20 highest-Score country-years in a year. Properties: exactly 20 per year;
selected by Score, ties by country name; excluded from terciles; its mean is
the reference for every gap.

#### Income tercile

A within-year tertile of the GDP component among non-benchmark country-years.
Properties: three per year; cut by the half-up positional rule
`k1 = floor(n/3 + 0.5)`, `k2 = floor(2n/3 + 0.5)`, ties split by country
name; each non-benchmark country-year belongs to exactly one; pooled across
years for the primary estimate.

### Relations

- A country-year belongs to exactly one year and one country.
- A country-year has six components and one remainder; score = sum + remainder.
- A country-year is either benchmark or non-benchmark, never both.
- A non-benchmark country-year belongs to exactly one income tercile.
- A benchmark group belongs to one year and has exactly 20 members.
- Within a year, the three terciles partition the non-benchmark country-years.
- A country appears at most once per year, but may appear in several years.

### Rules (one-line checkable; the critic's R1-R10)

R1 schema, years, row counts and hashes match config. Schema is per year,
because the raw files have 12/13/12/9/9 columns; `raw` is the concatenated raw
frame with a `year` column:
`all(set(g.columns) == set(cfg["columns"][str(y)].values()) | set(cfg["unused_columns"][str(y)]) for y, g in raw.groupby("year")) and raw.groupby("year").size().to_dict() == cfg["expected_rows"] and hashes_match(cfg)`

R2 one row per country-year:
`df.duplicated(["year", "country"]).sum() == 0`

R3 every raw name is in aliases or is a configured canonical name:
`all(n in cfg["aliases"] or n in cfg["canonical_names"] for n in df["country_raw"])`

R4 no missing analysis values after the logged UAE drop. `analysis_columns` is
score, the six components and remainder; `residual_published` (absent 2018-19),
`region` (absent 2017-19) and `rank` are excluded:
`df[cfg["analysis_columns"]].isna().sum().sum() == 0`

R5 published residual consistency (2015-2017):
`(df.loc[df.year <= 2017, "score"] - df.loc[df.year <= 2017, cfg["components"]].sum(axis=1) - df.loc[df.year <= 2017, "residual_published"]).abs().max() <= 0.001`

The `score = sum(six) + remainder` identity is true by construction
(`remainder := score - sum(six)`) and is not a check.

R6 benchmark size and disjointness (the panel has no `benchmark` flag; the
critic reconstructs it): top `cfg["analysis"]["benchmark_size"]` rows per
year by score descending, ties by country name ascending; every year has
exactly that many benchmark rows; and no benchmark `(year, country)` key
appears in `decomposition.csv`.

R7 three non-empty terciles: non-benchmark rows are those not in R6; within
each year sort by `cfg["analysis"]["tercile_variable"]` ascending then
country name ascending; with `k1 = floor(n/3 + 0.5)` and
`k2 = floor(2n/3 + 0.5)` (half-up), bottom = first `k1`, middle = next
`k2-k1`, top = the rest. Every non-benchmark `(year, country)` appears
exactly once in `decomposition.csv` with that tier; each year has three
non-empty tiers and the sizes match `bootstrap.json`.

R8 shares sum to one:
`abs(shares[["s_material", "s_institutional", "s_generosity", "s_unexplained"]].sum(axis=1) - 1).max() <= 1e-9`
and the same check on the `mr_` columns; `s_gdp` (or
`s_<tercile_variable>`) and its `mr_` counterpart are present and recomputed
from `decomposition.csv`.

R9 bootstrap and decision:
`boot["seed"] == cfg["analysis"]["bootstrap"]["seed"]`,
`boot["reps"] == cfg["analysis"]["bootstrap"]["reps"]`,
`boot["rng"] == cfg["analysis"]["bootstrap"]["rng"]`,
`boot["ci"] == cfg["analysis"]["bootstrap"]["ci"]`, no empty groups, and the
decision is recomputed by the same rule from `decomposition.csv` and
`bootstrap.json`.

R10 traceability: every number in `report.md` appears in a file under
`results/<run>/` other than `report.md` itself; `report.md` names the source
file (and the producing module) for every number; `row_log` has n and reason
for every drop; the causal-term scan is empty.

### Component grouping (taxonomy)

| group | definition | non-example |
|---|---|---|
| material | GDP + social support + health | freedom |
| institutional | freedom + trust | health |
| generosity | the generosity component | social support |
| unexplained | remainder after the six components | GDP |

"Material" is the assignment's grouping, not a standard WHR grouping. Because
terciles are sorted on GDP, a lower GDP share in the top tercile is partly
mechanical; the GDP-only secondary share makes this explicit.

### Known data issues

- 2018 UAE: `Perceptions of corruption` is missing. Drop the row (156 -> 155);
  log n_before, n_after and reason. The 2018 benchmark is the top 20 of the
  remaining rows. Sensitivity: rerun without 2018.
- 2018-2019 have no `Dystopia Residual`; remainder = score - sum(six).
  Mean remainder after the UAE drop: 1.9217 (2018), 1.8799 (2019).
- 2018 renames Family -> Social support, Health (Life Expectancy) -> Healthy
  life expectancy, Trust (Government Corruption) -> Perceptions of corruption.
  Cross-year comparability is an assumption.
- Unbalanced panel: 164 canonical countries; 146 in all five raw years (145 on the analysis panel after the UAE drop). Notable
  absences: Laos (2017), Swaziland (2016-2018), Gambia (2015-2018), Somaliland
  (2017-2019).
- 2015/2016 rank ties: 2015 rank 82; 2016 ranks 34, 57, 145. Use Score for
  the benchmark, not rank.
- 2015-2017 values carry more decimals than 2018-2019; the identity holds to
  0.001, and the 2018-2019 remainder inherits rounding error.

### Canonical names

Exact aliases only; raw strings are retained.

| raw | canonical |
|---|---|
| Hong Kong S.A.R., China | Hong Kong |
| Taiwan Province of China | Taiwan |
| North Cyprus | Northern Cyprus |
| Macedonia | North Macedonia |
| Trinidad & Tobago | Trinidad and Tobago |
| Somaliland region / Somaliland Region | Somaliland |

Rule: map only these aliases; an unmapped name fails the run. No fuzzy
matching.

### Derived data

`data/derived/panel.csv`: year, country, country_raw, score, gdp, social,
health, freedom, trust, generosity, remainder, residual_published, rank,
region, source_file, source_row.

`data/derived/panel_manifest.json`: config hash, input hashes, row counts,
every mapping and drop.

### Raw hashes (SHA256)

| file | hash |
|---|---|
| 2015.csv | D79BE64D11B4E36159242055E028E29EE6B4C3DA6838E62D7A925BDDE26EAB5D |
| 2016.csv | 07DA808A7F9F5A57366D09746F3BE94F9223A8BF6B8B2AF749988C3053F76F49 |
| 2017.csv | 94C0137C411ED8C689F75BEE2DFE62B677A182A797A804D071E9B581FE0F2FA6 |
| 2018.csv | 5BF2466639EC323D16307D0574CA35263E7808898ACA2F8B48056150D401BCD0 |
| 2019.csv | 90CFD6DB5D8527CAFCBE143297D05BDFFD0066F80D6C505C1E44587329C76F23 |

## Dataset 2: whr_2020_2021 (2020 and 2021)

Authoritative config: `configs/whr_2020_2021.toml`. Same contract as dataset 1:
every fact below (row counts, hashes, aliases, canonical names, mappings,
expect counts) lives in that config, and the critic checks the data against
it. One command:

    uv run python -m my_analysis run --config configs/whr_2020_2021.toml

### Provenance

Two World Happiness Report (WHR) country-year tables, 2020 and 2021, in
data/raw/whr_2020_2021/. The exact edition is not recorded here; verify
against the official WHR appendices before citing. Do not edit these files.
Facts and hashes verified 2026-12-06 with read-only commands.

### Files

| file | rows | cols | outcome | residual | region | notes |
|---|---:|---:|---|---|---|---|
| 2020.csv | 153 | 20 | Ladder score | yes ("Dystopia + residual") | yes | no BOM |
| 2021.csv | 149 | 20 | Ladder score | yes ("Dystopia + residual") | yes | UTF-8 BOM (read with utf-8-sig) |

Identical 20-column layout in both files; no year column (the year comes from
the config's file entry, as in dataset 1); no rank column; 302 raw
country-years; no drops, so the analysis panel is also 302 rows.

The six components are the "Explained by:" score-point contributions (as with
2018-2019 in dataset 1); the raw log-level columns (`Logged GDP per capita`,
`Social support`, ...) and `Ladder score in Dystopia` are declared unused, as
are `Standard error of ladder score`, `upperwhisker` and `lowerwhisker`.

### Aliases and canonical names

154 distinct raw names across the two files; 153 canonical countries after the
single documented alias. Only names verified in the files are declared:

| raw | canonical |
|---|---|
| Macedonia (2020.csv) | North Macedonia |

2021.csv writes "North Macedonia" directly; "Hong Kong S.A.R. of China" is
spelled identically in both files and is canonical as-is (no alias). Exact
aliases only; raw strings are retained in `country_raw`. No fuzzy matching.

Unbalanced panel: 149 of the 153 canonical countries appear in both years.
Present only in 2020: Central African Republic, Congo (Kinshasa), South Sudan,
Trinidad and Tobago.

### Known data issues

- The identity `Ladder score = sum(six "Explained by:") + "Dystopia + residual"`
  holds to max 5.0174e-05 (2020) and 2.0e-03 (2021); `residual_tolerance`
  is 0.005, covering both with headroom.
- No missing values in either file, so there are no configured drops and no
  `[[analysis.sensitivity]]` blocks (either year excluded would leave a
  single-year scope).
- No rank column: the benchmark (top 20 by Ladder score per year) cannot fall
  back to rank, and the panel's `rank` column is NA everywhere.
- Region exists in both years (`Regional indicator`), unlike 2017-2019 in
  dataset 1.
- Terciles are cut on the GDP score-point contribution, not on the log GDP
  level; both quantities are in the raw files and only the contribution enters
  the panel.

### Derived data

`data/derived/panel_whr_2020_2021.csv`: the same 16 panel columns as dataset 1
(year, country, country_raw, score, gdp, social, health, freedom, trust,
generosity, remainder, residual_published, rank, region, source_file,
source_row), with `rank` empty and `region` populated. Dataset 1's
`data/derived/panel.csv` is not touched by this dataset.

`data/derived/panel_manifest.json`: config hash, input hashes, row counts,
every mapping; written by the same loader.

### Raw hashes (SHA256)

| file | hash |
|---|---|
| 2020.csv | 0F6DFE3AE40FEB2B91536E26CF7F3FE101E9DDD0B269C648AD4E64A3A40E911D |
| 2021.csv | BA2E8711EC2F393C4901F027204CD8C0E23245C9346C1E83FA748912CFEBD526 |

### Expected counts

| key | value | how verified |
|---|---:|---|
| total_raw_rows | 302 | 153 + 149 row counts |
| panel_rows | 302 | no drops |
| raw_country_names | 154 | distinct `Country name` across both files |
| canonical_countries | 153 | union minus the Macedonia alias |
| countries_all_years_raw | 149 | 2021 names all present in 2020 after the alias |
| countries_all_years_panel | 149 | no drops |
| remainder_mean 2020 | 1.9723 | mean of score - sum(six), 2020 rows |
| remainder_mean 2021 | 2.4303 | mean of score - sum(six), 2021 rows |
