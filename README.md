# Happiness-gap decomposition with a codified critic (World Happiness Report)

Course 20595 Business Analytics, Individual AI Project. Written 6 Dec 2026.

**Where to find the four deliverables:** code in `src/my_analysis/` (tests in `tests/`); this README; the error analysis in `mistakes.md`; the one-page reflection in `REFLECTION.pdf` (same text in `REFLECTION.md`).

## 1. What this repository does

A Python agent that takes a country-year happiness dataset plus a TOML config and produces an analysis, an independent audit of that analysis (the "critic") and a report, with every number in the report traceable to a file in `results/`.

**Question analysed** (World Happiness Report 2015-2019, nateraw/world-happiness): for each year, the benchmark is the mean of the 20 highest-Score country-years (ties broken by country name). For every other country-year (the non-benchmark rows), split its gap to the benchmark into groups of components: material (GDP + social support + health), institutional (freedom + trust), generosity, and an unexplained remainder. Compare the material share of the gap between the bottom, middle and top within-year GDP terciles of the non-benchmark rows. This is an accounting decomposition, not a causal analysis.

**Decision rule** (written in `plan.md` before the analysis): the hypothesis is supported if (D1) the pooled 95% cluster-bootstrap CI upper bound of Delta_material = s_material(top tercile) - s_material(bottom tercile) is below 0, (D2) Delta_material is negative in at least 4 of 5 years, and (D3) the critic passes. It is wrong if D1 or D2 fails, or if the critic fails. Every year that does not match the direction is reported as a flip (a caveat).

**Data source.** The data are third-party copies of the World Happiness Report yearly tables, taken from two different public sources: `nateraw/world-happiness` for 2015-2019 and the Kaggle archive `mathurinache/world-happiness-report` for 2020-2021. The aim was an agent that runs on this kind of data, not a particular source. The columns, units and known issues of each file are in `data/README.md`.

## 2. How to run it

Windows PowerShell, from the repository folder, with [uv](https://docs.astral.sh/uv/) installed (the project needs Python 3.15 or newer; `uv` downloads it automatically on the first run, so an internet connection is needed once):

    uv run python -m my_analysis run --config configs/whr_gap.toml

Tests (48 tests, about 6 seconds; a few ERROR lines in the output come from tests that inject failures on purpose, the verdict is the last line, `OK`):

    uv run python -m unittest discover -s tests

The critic and report tests use the newest `results/` folder whose name contains `-whr_gap-` as their fixture, so a `whr_gap` run must exist there.

Each run writes a new folder `results/<UTC timestamp>-<config name>-<config hash prefix>/` and never overwrites an earlier one. Exit code 0 means the pipeline and the critic passed; 2 means a stage failed (failure artifacts are still written, but no `report.md`).

Second dataset (World Happiness Report 2020 and 2021), same command, its own config:

    uv run python -m my_analysis run --config configs/whr_2020_2021.toml

The post-hoc extra run uses `configs/whr_2020_2021_placebo_tol.toml` (same command, other config). Results of the second dataset are described in section 8.

## 3. Repository layout

| Path | What it is |
|---|---|
| AGENTS.md | Standing instructions for the agent (7 rules, starting from the course's six) |
| plan.md | Question, theory, test and decision rule, written before the analysis (protected: changed only with my approval; see mistakes.md) |
| data/README.md | Every column, unit and known data issue for each dataset; the authoritative data description |
| data/raw/ | The datasets exactly as downloaded (never edited): WHR 2015-2019 yearly files; `data/raw/whr_2020_2021/` for the second dataset |
| data/derived/ | The panel files and `panel_manifest.json` written by the load stage (one panel per config) |
| configs/ | One TOML config per dataset and question: file hashes, row counts, column maps, aliases, analysis settings, expected counts, report strings |
| src/my_analysis/ | `load.py` (loading and validation), `analyse.py` (decomposition and bootstrap), `critic.py` (independent audit), `report.py` (report with traceable numbers), `__main__.py` (single command) |
| tests/ | Unit tests, including seeded-fault tests that must trip the critic and a golden-hash test of the pinned outputs |
| results/ | One folder per run (see section 7) |
| mistakes.md | Where the agent (and my assistant) went wrong and how I found out: the error analysis |
| generality_plan.md | The design plan and approved decisions for making the code config-driven |
| REFLECTION.pdf, REFLECTION.md | One-page reflection (the PDF is the one-page version; the .md has the same text) |

## 4. The pipeline, stage by stage

1. **load:** checks the raw file SHA-256 and row counts against the config, maps columns, applies aliases and documented drops, writes the panel and `row_log.csv`, and runs validation checks L1-L15 into `validation.json`.
2. **analyse:** benchmark, terciles, gap decomposition (`decomposition.csv`), shares by tercile and scope (`tercile_shares.csv`), a cluster bootstrap by country (10,000 replicates, seed 20261202, 95% CI) in `bootstrap.json`, and the decision D1/D2.
3. **critic:** recomputes the key quantities without importing `load.py` or `analyse.py` (checks C1-C10 plus extras A1-A4, see section 5) and writes `critic_report.json`.
4. **report:** writes `report.md`; every number goes through a citation helper and is recorded in a ledger (`report_trace`) in `run_manifest.json`.
5. A second critic pass (A3) checks the report: every number in the text must be traceable to a ledger entry.

Outputs per run: `row_log.csv`, `validation.json`, `decomposition.csv`, `tercile_shares.csv`, `bootstrap.json`, `critic_report.json`, `report.md`, `run_manifest.json`. `report.md` is written only if the critic passes.

## 5. How the analysis was verified

- **The critic** (codified, runs on every run): C1-C10 recompute benchmark membership, terciles, the gap identity, the shares, the pooled and per-year Delta, and the decision D1/D2 independently. Extras, added beyond the ten checks in plan.md: A1 (range), A2 (placebo: shuffled tier labels must give an effect near zero), A3 (traceability of every report number), A4 (independent re-bootstrap, 2,000 replicates, seed 20261206, tolerance 0.02, requires zero empty replicates).
- **Seeded-fault tests:** the unit tests deliberately break an input and require the critic to fail.
- **Golden-hash test:** `tests/test_analyse.py` re-runs the analysis and compares `decomposition.csv`, `tercile_shares.csv` and the panel with pinned SHA-256 values (below).
- **Independent audit by a fresh session** (course idea 9, critic pair): 20 criticisms, sorted by hand; about a third did not hold. See mistakes.md.
- **Hand checks outside the agent** (PowerShell hash comparisons, file diffs, recomputation of selected numbers, raw-data spot checks): recorded in mistakes.md, each labelled as run by me or by my assistant.
- **Byte-identity across the refactor:** before and after making the code config-driven, the whr_gap outputs were compared by SHA-256. After the refactor and a fresh run, the three pinned files are identical to the originals:
  - `decomposition.csv` 5A2303083DA95DDFE5CB3ACBF173222C11B1D98F10E20BBEA1336BCA32776B3E
  - `tercile_shares.csv` 4235B83B60A853637719BC3BFDF5D12A14C63598BFD67687375AF66EA07FEA42
  - `report.md` 7FCADB4626902B64789E190A2B064149E08F199ED48B3510B136A679B1B7C4CA
  - `data/derived/panel.csv` 0016FAB1B616F92959774A4CF1E12CEE0F2AD46675973D960F7F615078CD1640 (re-checked after the second dataset was run, to confirm it was not overwritten)
- **Reproducibility:** seeds are fixed and spawned from a numpy SeedSequence; reproducibility is evidenced by the identical hashes above and by the golden-hash test. The golden-hash test covers the two CSVs and the panel; `report.md` and `bootstrap.json` were compared by hand.
- **Limitation of A3:** it proves a number in the report exists and is cited to a results file; it does not prove the number sits in the right sentence.

## 6. Results (World Happiness Report 2015-2019)

From the final run `results/20261206T170214Z-whr_gap-7094ecfb` (critic PASS: 10/10 core checks, 4/4 extras, A3 58/58). This run was made after the refactor because the config hash changed; its pinned outputs are identical to the last run before the refactor (`20261206T103127Z-whr_gap-b894978d`).

- Pooled Delta_material = -0.4163, 95% CI [-0.4763, -0.3594].
- By year: 2015 -0.4390, 2016 -0.3839, 2017 -0.4059, 2018 -0.4083, 2019 -0.4429 (all five negative).
- Material share of the gap by GDP tercile: bottom 0.7068, middle 0.5196, top 0.2905 (ratio of sums); mean-of-ratios measure mr_material: 0.7239 / 0.5650 / 0.2969.
- Sensitivities: 2015-2017 only -0.4104; without 2018 -0.4185; recomputed terciles in each bootstrap replicate: CI [-0.4859, -0.3419].
- Panel: 781 country-years (100 benchmark, 681 non-benchmark), 164 canonical countries; one row dropped (United Arab Emirates 2018: no corruption value).
- Decision: D1 passes, D2 passes (5 of 5 years), and the critic passes, so the pre-registered rule is satisfied. This is an accounting statement about how the gap to the benchmark is composed, not a causal claim.

mr_material is a second way to measure the same thing: for each country-year, its material gap divided by its total gap, then averaged within the tercile. The main measure adds up the material gaps and the total gaps in the tercile first and divides once. plan.md calls the second one the mean of country ratios.

## 7. Runs kept as evidence

`results/` holds 16 run folders. All are kept on purpose; earlier and failed runs are evidence for mistakes.md, not clutter.

- Main analysis, final run: `20261206T170214Z-whr_gap-7094ecfb`.
- Earlier history of the main analysis: the first load-only run (`20261205T010226Z-whr_gap-f78902de`) failed check L11; `20261205T112607Z` crashed; `20261205T112820Z` produced an impossible confidence interval; later runs are the sequence of fixes, ending with `20261206T103127Z-whr_gap-b894978d`.
- Second dataset: `20261206T175943Z-whr_2020_2021-b8ef8581` (run 1), `20261206T181812Z-whr_2020_2021-fedb884c` (run 2) and `20261206T195159Z-whr_2020_2021-57db782a` (run 3, post-hoc tolerance, the only one of the three with a `report.md`).

## 8. Generality: running the agent on another dataset

**What is config-driven now.** After a design review that found the earlier "config-driven" claim was false for `analyse.py` (see mistakes.md), the following come from the config and not from the code: the tercile labels, the component groups and their order, the tercile variable, the primary and remainder groups, the decision direction and the minimum number of matching years, the benchmark size, the sensitivity scopes, the panel path, the tolerances, the residual years (from the column map), the expected counts, the report title, the drop note and the year count. The critic reads the same config values. Only direction "negative" is supported; any other value stops with a clear error before the analysis runs. A unit test changes the config and checks the result against an independent recomputation.

**Fixed labels (known limits, not fixed):** the key and caveat text `delta_material` in `bootstrap.json` (written by `analyse.py`, read by `critic.py` and `report.py`); the console printer in `__main__.py`, which prints the tiers bottom/middle/top, the gdp keys and "Delta_material", and text such as "of 5 years" and "UAE drop" even for a two-year dataset without drops; the row name `recomputed_terciles` and the flip-prose templates in `report.py`; one line in plan.md section 4 ("sort non-benchmark rows by GDP"). A second dataset must therefore use the same tier labels (bottom, middle, top) and the same tercile variable (gdp) as whr_gap.

**Second dataset:** World Happiness Report 2020 and 2021 (Kaggle mathurinache/world-happiness-report), two yearly files with 153 and 149 countries (148 in both before aliasing; 149 after mapping Macedonia to North Macedonia), a different column layout from 2015-2019 with a published residual, a byte-order mark in `2021.csv`, and different Dystopia constants (1.97 and 2.43). It is run as a separate analysis (own config, own results folder, own panel file), not pooled with 2015-2019. The agent wrote `configs/whr_2020_2021.toml`; I checked its facts with visible read-only commands (hashes, row counts, byte-order mark, missing values, name differences) and hand-checked the mean remainders by a different route (the published "Dystopia + residual" column: 1.97231676 and 2.43032886, against the agent's 1.97231758 and 2.43030201).

**What happened when I ran it** (full story in mistakes.md):

- Run 1 (`20261206T175943Z-whr_2020_2021-b8ef8581`): load checks 15/15 and critic core checks 10/10, but extras A2 and A3 failed. A3 failed because the report text written into the config contained typed numbers (for example "2015-2019", "153", "149"), which the critic correctly refused to accept as untraceable.
- Run 2 (`20261206T181812Z-whr_2020_2021-fedb884c`): after the agent reworded those strings at my request, A3 passed (43 numbers, 43 ledger entries). A2 failed again: placebo Delta -0.0670 against a tolerance of 0.05, with a 95% CI [-0.1421, +0.0084] that includes 0. The status is FAIL, so no `report.md` was written. **This is the validation verdict for the second dataset: loading and the core critic checks pass; the placebo check fails at the pre-set tolerance; the result is not validated.**
- Why A2 fails (my assistant's rough arithmetic from the printed intervals, not proof): the placebo's standard error is about 0.038 on 262 rows against about 0.021 on the 681 rows of the first dataset, so the fixed tolerance of 0.05 is about 1.3 standard errors here against about 2.4 there. The tolerance was set on the first dataset and does not scale with sample size. A comment in both configs forbids tuning it after a run, and I did not change it for run 2.
- Run 3, a post-hoc extra (`20261206T195159Z-whr_2020_2021-57db782a`): a copy of the config, `configs/whr_2020_2021_placebo_tol.toml`, with only the placebo tolerance raised from 0.05 to 0.10 (about the same multiple of the placebo standard error as 0.05 had on the first dataset), a disclosure comment, one extra limitation sentence in the report and its own panel file. All numbers are identical to run 2, including the placebo Delta of -0.067030. The critic passes (core 10/10, extras 4/4, A3 43 numbers against 43 ledger entries) and `report.md` is written. **This tolerance was chosen after seeing run 2 fail, which goes against the comment in the config. I did it only to confirm that the pipeline produces a report, so it is weaker evidence than a pass at the pre-set tolerance, and the validation verdict stays as stated for run 2.** The header comment of the copy still names the original config file; editing it after the run would have broken the link between the run id and the config hash.

The numbers printed by the second dataset (pooled Delta_material -0.4557, 95% CI [-0.5252, -0.3892]; 2020 -0.4553; 2021 -0.4560; 262 non-benchmark rows) are the output of runs 2 and 3 (identical), which is not validated at the pre-set tolerance. They are not a replication of the 2015-2019 finding: there are two years, one run, and the decision rule's "at least 4 of 5 years" becomes "2 of 2".

**Not tested:** datasets in a single multi-year file, other column names for the six components, datasets with missing values that need drops on real data, the 2022 World Happiness Report file (decimal commas, a different layout, a different Dystopia constant), a direction other than "negative", tier labels other than bottom/middle/top.

## 9. How the agent was used

- **Tool:** OpenCode in Plan and Build modes, one session per stage, every permission prompt answered by me (Allow once only; "Allow always" was never used). One prompt was approved without careful reading; this is recorded in mistakes.md.
- **Models:** DeepSeek V4.1 Flash Free was used for the builder, the fresh auditor and the generality design sessions. GLM-5.3-Flash Free was used on 5 Nov (writing the AGENTS.md rules) and for the first data report on 3 Dec; mistakes.md records the model wherever I noted it, and some entries do not name one.
- **Model change on 6 Dec 2026:** at about 16:01 the free daily limit was reached for DeepSeek V4.1 Flash Free (the first limit hit was in the night of 5-6 Dec at 00:27); GLM-5.3-Flash Free was unavailable at 16:03. From about 16:19 the work continued with GLM-5.3-Flash through an OpenCode Go subscription (paid, $10/month), with the account's default privacy settings. This covers the closure of step 8, step 9 and the second-dataset stage. The dataset is public World Happiness Report data with no personal data. The provider's terms for the paid endpoint were not separately reviewed. The brief lists only the free versions as allowed, so this is a deviation from rule 1, made knowingly.
- **No model inside the code:** the pipeline calls no model (no LLM parser), so there is no model-call log; the only models involved are the agent's own, listed above.
- **Protected files** (`load.py`, `analyse.py`, `plan.md`, `data/README.md`) were not modified in the review and fix sessions; they were edited only in the generality stage, after I approved the plan and each edit.
- **A separate Claude chat assistant** (not OpenCode) helped me plan, review the agent's reports and draft documents. The checks it ran itself are labelled "my assistant" in mistakes.md; the checks I ran in PowerShell are labelled as mine. Its own errors are logged there too.

## 10. Choices the agent made without being asked

The brief asks for the choices the agent made that `plan.md` does not specify. I asked the agent in a read-only session (Plan mode, no files changed, pipeline not run) to list them from the code. Below is its list, shortened by me but with all 28 items kept. I have not checked each item against the code line by line; treat it as the agent's own account. It said all of them came from earlier sessions, and that its own choices in the second dataset's config are the list further down.

**`load.py`**
1. Raw CSVs are read with `utf-8-sig`, so a byte-order mark (present in `2021.csv`) is silently removed. `plan.md` has no rule on this.
2. `source_row` is the CSV data-row index + 2 (the header counts as line 1). `plan.md` does not define it.
3. The panel is sorted by (year, country) before it is written.
4. Aliases are applied before drops, and `remainder` is computed after drops.
5. Columns that are absent in a dataset are filled with NA (`rank` as a nullable integer, `region` as an object).
6. The load stage runs its own checks L1-L15, beyond the plan's R1-R10. L11 counts "countries in all years" on canonical names after aliasing and before drops.
7. `run_id` is a UTC timestamp + dataset name + the first 8 hex characters of the config hash.
8. The fields of `panel_manifest.json` are chosen in code.

**`analyse.py`**
9. Benchmark tie-break is a stable sort by year, score (descending), country name (ascending). `plan.md` says "ties by country name" but not the sort.
10. `boundary_tie` is flagged with a tolerance of 1e-12.
11. Besides the per-row gap > 0 requirement, the code raises an error if a scope's total gap is not positive.
12. The bootstrap draws countries with a multinomial draw (equal probabilities), not index resampling.
13. One random stream per scope, spawned in a fixed order (pooled, each year, sensitivity labels, recomputed). `plan.md` fixes only the master seed.
14. The percentile CI uses `np.quantile` with its default linear interpolation.
15. The share-sum tolerance 1e-9 is hard-coded (it matches the value in `plan.md` C8).
16. The "recomputed terciles" sensitivity uses fractional clip weights per replicate, not a re-sort and re-cut.
17. `read_panel` re-checks rows, years and missing values against the config before analysing.

**`critic.py`**
18. The extra checks A1, A2 and A4 are not in `plan.md` (it has only C1-C10). A3 is described in plan.md only as "every number traces to results".
19. A1 takes its acceptance range from the config and adds a check that each estimate lies inside its own CI.
20. A2's structure (shuffle the tier labels within each year, re-bootstrap, pass if sizes are preserved, |placebo Delta| is within the tolerance, the CI contains 0 and no replicate is empty) is code. Its tolerance (0.05 in `whr_gap`) is in the config.
21. A4 uses 2,000 replicates and a 0.02 CI-endpoint tolerance, both hard-coded; only its seed is configurable.
22. A3's mechanism is code: a list of five ledger files, a number pattern that masks the run id, heading numbers, check ids and the configured years, rounding checks, and one-to-one matching.
23. The causal-word list and what the scan masks are code choices.
24. C10 also requires benchmark-removal entries in the row log with `n_before` equal to the panel rows.
25. C1 and C3 rebuild the expected panel independently from raw files, aliases and drops.

**`report.py`**
26. Number formats: four decimals for shares, percentages as ×100 with a % sign, negative zero normalised, counts as integers.
27. Year wording ("both", "the single", "all five") and ordinals are produced by code.
28. The sensitivity table always puts the recomputed-terciles row last and shows "—" when an estimate is absent.

Items 12-14 and 16 decide how the confidence intervals are computed, so a different but equally valid bootstrap implementation would give slightly different interval endpoints.

**Second dataset (`configs/whr_2020_2021.toml`).**

In this config the agent listed these choices, which I had not specified: (1) `raw_dir` pointing to a subfolder; (2) `panel_path` inside `[dataset]`; (3) canonical names keep the raw names except Macedonia, mapped to North Macedonia, and no Hong Kong alias because both files spell it identically; (4) the six "Explained by" columns are the components and ten other columns per year are declared unused, so the tercile cut is on the GDP contribution and not on the log-GDP level; (5) no `rank` column in the files, so none is mapped; (6) `region` mapped to "Regional indicator"; (7) `identity_tolerance` 1e-9; (8) `min_matching_years` 2 of 2; (9) no drops and no drop note; (10) seeds and replicates copied from the first config; (11) a `[report].limitations` list adapted to the second dataset; (12) `remainder_mean_tolerance` 1e-4 with values rounded to four decimals.

## 11. Limitations and known issues

- Accounting decomposition, not causal. GDP is both the tercile variable and part of the material group, so the contrast is partly mechanical (circularity).
- Terciles are within-year on GDP among non-benchmark rows; a different benchmark size or tercile variable would change the result.
- United Arab Emirates 2018 is dropped (no corruption value); its 2018 GDP value is also an outlier in the source.
- The builder and the critic come from the same model family, so an error they share could pass both.
- A3 does not prove a number is in the right sentence.
- A2 uses a fixed placebo tolerance per config; it was calibrated on the first dataset and fails on the smaller second one (section 8).
- The second dataset has two years, with different Dystopia constants, so cross-year comparability is assumed, not proven; the decision rule is weak with two years.
- The fixed labels listed in section 8 (`delta_material`, the console printer, `recomputed_terciles`, the flip-prose templates, one line in plan.md).
- The config key naming `years_negative` / `n_negative` means "years matching the configured direction"; only direction "negative" is supported.

## 12. Requirements and repository hygiene

Python and dependencies are managed by uv (`pyproject.toml`, `uv.lock`). `.venv`, `__pycache__` and `.env` are not in the repository. No API keys or personal data are used or stored.
