# Generality plan (agent design session, 6 Dec 2026) with approved decisions

Status: APPROVED by the user with the decisions below. The agent's plan follows unchanged after the line "---- AGENT PLAN BEGINS ----". Where the decisions below differ from the plan, the decisions win.

## Approved decisions
1. plan.md: approve (b) and (d) exactly. Approve (a) and (c) with edits: in (a) remove the parentheticals about a default map plus year column and a missing-value policy, and remove the sentence "No dataset fact is hard-coded in load.py, analyse.py, critic.py or report.py". In (c) state that only direction = "negative" is supported and any other value stops with a clear error. Show the user the final text of (a) and (c) before editing plan.md.
2. No single-file mode.
3. No missing_policy; keep enumerated drops.
4. Do not rename years_negative / n_negative; document that they mean "years matching the configured direction".
5. Keep [expect] counts mandatory, but make the UAE-drop expectation optional when no drops are configured. No record mode.
6. report.md byte-identity is not required; try, but any difference must be explained and A3 must pass. Only decomposition.csv and tercile_shares.csv are pinned.

## Scope
Only what a second dataset of two yearly files (one file per year, one column map per year) needs. Skip: single-file mode, missing_policy, name_check "observed", delta_key, the critic RNG key, the critic causal-term vocabulary, and the synthetic single-file fixture test.

## Additions
(a) Read raw CSVs with encoding utf-8-sig (one of the new files starts with a byte-order mark). Raw file hashes must not change.
(b) residual_tolerance and identity tolerance come from the config, not hard-coded; the second dataset will use 0.005.
(c) A config with 2 years, an empty sensitivity list and no drops must work.
(d) The number of bootstrap streams comes from the config.
(e) Add boundary_gap and boundary_tie per year to bootstrap.json as in plan section 5.

## Pinned outputs for configs/whr_gap.toml (byte-identical after every step)
- decomposition.csv SHA-256 5A2303083DA95DDFE5CB3ACBF173222C11B1D98F10E20BBEA1336BCA32776B3E
- tercile_shares.csv SHA-256 4235B83B60A853637719BC3BFDF5D12A14C63598BFD67687375AF66EA07FEA42
- data/derived/panel.csv SHA-256 0016FAB1B616F92959774A4CF1E12CEE0F2AD46675973D960F7F615078CD1640
- bootstrap delta values unchanged.

## Order and stop rules
Follow plan section 6.3, doing steps 1, 2 and 3 first. After every step: run the full pipeline into a temporary results folder (never into existing runs), compare the three hashes and the bootstrap deltas, run the test suite, and report a short table (step, hashes match, tests passing). If a step breaks byte-identity and cannot be fixed in two attempts, restore that step and report instead of continuing. Do not create the second dataset's config yet.

---- AGENT PLAN BEGINS ----

I read every file you listed, plus `README.md` and `mistakes.md`, and checked hashes read-only. Nothing was written or run.

**Pinned outputs.** `results/20261206T103127Z-whr_gap-b894978d` is the last run, and its config hash equals the current `configs/whr_gap.toml` (`B894978D…450F`), so it is a valid baseline:

| file | SHA-256 |
|---|---|
| `decomposition.csv` | `5A2303083DA95DDFE5CB3ACBF173222C11B1D98F10E20BBEA1336BCA32776B3E` |
| `tercile_shares.csv` | `4235B83B60A853637719BC3BFDF5D12A14C63598BFD67687375AF66EA07FEA42` |
| `data/derived/panel.csv` | `0016FAB1B616F92959774A4CF1E12CEE0F2AD46675973D960F7F615078CD1640` |

`decomposition.csv` is pure data (`year,country,tier,score,benchmark_score,gap,g_<six>,g_unexplained`) and `tercile_shares.csv` is pure data (`scope,year,tercile,n_rows,sum_gap,s_*,s_gdp,mr_*,mr_gdp`), so config edits, new JSON keys and new config keys cannot change them **provided** column order, row order, group order, tier labels, tercile variable and sensitivity scopes stay exactly as they are. Those five invariants are the whole risk.

---

# 1. Dataset-specific facts hard-coded in the code

## 1.1 Canonical schema: `NUMERIC_FIELDS` and `PANEL_COLUMNS`

| file:line | value | why it is a dataset fact |
|---|---|---|
| `src/my_analysis/load.py:29-38` | `NUMERIC_FIELDS = ("score","gdp","social","health","freedom","trust","generosity","residual_published")` | The component names are fixed here. A second dataset with components called `income`, `health`, `freedom` cannot be coerced unless they are renamed to these six names. |
| `load.py:41-58` | `PANEL_COLUMNS = [year, country, country_raw, score, gdp, social, health, freedom, trust, generosity, remainder, residual_published, rank, region, source_file, source_row]` | Fixed panel write order and fixed component names. `rank`, `region`, `residual_published` are WHR concepts. |
| `load.py:182-193` | loops `NUMERIC_FIELDS`; separately special-cases `rank` (Int64) and `region` (object) | Only these two optional columns get NA filling; any other optional column does not. |
| `load.py:60`, `615-616`, `618` | `DERIVED_DIR = Path("data/derived")`; writes `panel.csv` and `panel_manifest.json` to that fixed path | Two datasets overwrite each other's panel; the critic then checks dataset A against dataset B's panel. |
| `analyse.py:40` | `PANEL_PATH = Path("data/derived/panel.csv")` | Same fixed path on the analysis side. |
| `configs/whr_gap.toml:184-189` | `[panel] columns = [...]` | The config declares the panel schema, but **no code reads it**. The config's copy is currently dead; the code's list is authoritative. |

## 1.2 Tier names and their order

| file:line | value |
|---|---|
| `analyse.py:41` | `TIERS = ("bottom","middle","top")` |
| `analyse.py:205` | `out["tier"] = [TIERS[c] for c in code]` |
| `analyse.py:233` | audit `sizes` keyed by `TIERS` |
| `analyse.py:426` | `_share_rows`: `enumerate(TIERS)` |
| `__main__.py:219` | `for tier in ("bottom","middle","top")` |

`configs/whr_gap.toml:207` has `tercile_labels = ["bottom","middle","top"]`, and the critic (`critic.py:150,181`) and report (`report.py:173`) read it, but **analyse.py ignores it**. A config with different labels would make analyse write `bottom/middle/top` and the critic reject every row at C7.

## 1.3 Group names, membership and order

| file:line | value |
|---|---|
| `analyse.py:42` | `GROUPS = ("material","institutional","generosity","unexplained")` |
| `analyse.py:263-268` | builds `g_<group>` from `cfg["analysis"]["groups"]`, with the member string `"remainder"` mapped to `g_unexplained` (hard-coded target name) |
| `analyse.py:270-272` | identity uses `[f"g_{g}" for g in GROUPS]` |
| `analyse.py:436-441` | `_share_rows` loops `GROUPS`; writes `s_gdp`, `mr_gdp` |
| `analyse.py:449-451`, `483` | `_sum_errors`, `gcols` use `GROUPS` |
| `analyse.py:44-58` | `DECOMPOSITION_COLUMNS` hard-codes `g_gdp … g_generosity, g_unexplained` |
| `analyse.py:60-76` | `SHARE_COLUMNS` hard-codes `s_material … s_unexplained, s_gdp, mr_material … mr_gdp` |
| `__main__.py:220-225` | prints `s_material`, `s_institutional`, `s_generosity`, `s_unexplained`, `s_gdp` |
| `critic.py:917-919` | causal-term mask adds the literal words `unexplained, remainder, material, institutional, generosity` |
| `report.py:226-234`, `316`, `326`, `328-329` | table columns and prose hard-code `s_material`, `s_gdp`, `mr_material` |
| `report.py:331-333` | `"Delta_material = s_material(top tercile) - s_material(bottom tercile)."` |

`configs/whr_gap.toml:209-213` has the `[analysis.groups]` table in the same order, so iterating the config dict would reproduce `GROUPS` **only if it is not sorted and not reordered**.

## 1.4 Tercile variable (`gdp`)

`configs/whr_gap.toml:206` has `tercile_variable = "gdp"`; analyse **never reads it**:

| file:line | value |
|---|---|
| `analyse.py:196` | `sort_values(["year","gdp","country"])` (assignment) |
| `analyse.py:200` | `groupby("year")["gdp"].transform("size")` |
| `analyse.py:217-230` | audit keys/labels `gdp_cut_low`, `gdp_cut_high`, `gdp` variable |
| `analyse.py:440-441` | `s_gdp`, `mr_gdp` |
| `__main__.py:205`, `211` | "within-year GDP"; `entry["gdp_cut_low"]` |

The critic (`critic.py:490,552,593-594`) does read `tercile_variable`, so the two modules can disagree silently: critic would use `income`, analyse would use `gdp`.

## 1.5 Benchmark size and rule text

| file:line | value |
|---|---|
| `configs/whr_gap.toml:194` | `benchmark_size = 20` (read correctly by `analyse.py:477` and `critic.py:421`) |
| `analyse.py:164-169` | top by `score` descending, ties by `country` ascending — the sort columns and direction are hard-coded |
| `analyse.py:659` | `"rule": "top 20 by Score descending, ties by country name ascending"` |
| `analyse.py:737-739` | row-log reason `"top Score, ties by country name"` |
| `analyse.py:518-521` | docstring/`B_t` style text assumes 20 in plan prose only |

## 1.6 Direction and "4 of 5"

`configs/whr_gap.toml:215-218` declares `direction = "negative"`, `min_matching_years = 4`. The critic reads both (`critic.py:655-656,733,747`), analyse **does not**:

| file:line | value |
|---|---|
| `analyse.py:600` | `negative_years = sorted(y for y, v in by_year.items() if v["estimate"] < 0.0)` |
| `analyse.py:601` | `flips = … if v["estimate"] >= 0.0` |
| `analyse.py:603` | `d2_ok = len(negative_years) >= 4` |
| `analyse.py:608-618` | `n_negative`, the key `years_negative`, `"reference_sign": "negative"`, `"criterion": ">=4 of 5 year estimates negative"` |
| `analyse.py:625` | caveat text `"Delta_material is not negative"` |
| `report.py:280-286` | flip prose `"non-negative"`, `"every per-year estimate is negative"` |
| `__main__.py:243-250` | `D1 pooled upper bound < 0`, `D2 >=4 of 5 years negative`, `f"({decision['d2']['n_negative']}/5)"` |
| `critic.py:754-756` | reads the stored key `years_negative` |

## 1.7 Year rules (`2015-2019`, residual cutoff 2017, sensitivity 2015-2017 / no-2018)

| file:line | value |
|---|---|
| `load.py:472` | `early = panel.loc[panel["year"] <= 2017]` (R5/L13 published-residual check) |
| `load.py:471`, `489` | comments naming `2015-2017`, `2018-2019` |
| `load.py:707-714` | the same `<= 2017` filter repeated for `validation.json` |
| `analyse.py:520` | sensitivity scope label/value `("2015-2017", year <= 2017)` in the share table |
| `analyse.py:522` | `("no_2018", year != 2018)` |
| `analyse.py:534` | `order = ["pooled", *years, "2015-2017", "no_2018", "recomputed"]` |
| `analyse.py:533` | `streams = seed_seq.spawn(9)` — the literal 9 is the number of scopes; changing scopes changes the RNG stream mapping |
| `analyse.py:565-566` | the two sensitivity masks again for the bootstrap |
| `analyse.py:618` | `">=4 of 5 year estimates negative"` |
| `report.py:257-261` | hard-coded sensitivity keys `"2015-2017"`, `"no_2018"`, `"recomputed_terciles"` and labels |
| `report.py:295` | `"# Happiness-gap decomposition, WHR 2015-2019"` |
| `report.py:306-311` | `"all five raw years"`, `"all five panel years after the 2018 United Arab Emirates drop"` |
| `__main__.py:180-181` | `"in all five panel years; … before the UAE drop"` |
| `__main__.py:246-250` | `">=4 of 5"`, `"/5"` |
| `load.py:362` | `"; all five SHA256 match config"` |
| `load.py:443-457` | `"… in all five raw years … all five panel years after the UAE drop"` |

Note the critic is better here: `critic.py:387-391` derives the residual years from the per-year column map (`"residual_published" in cfg["columns"][str(y)]`) instead of `<= 2017`.

## 1.8 Column names hard-coded across module boundaries

- Panel contract: `year`, `country`, `country_raw`, `score`, `remainder` (`load.py:136,141-144,197,320-325`; `analyse.py:133,164-169,196,251,257-261`; `critic.py:219-224,248-256,284-285,299-301,447-474`).
- Output contract: `tier`, `tier_code`, `benchmark_score`, `gap`, `g_*`, `s_*`, `mr_*`, `scope`, `tercile`, `n_rows`, `sum_gap` (`analyse.py:44-76`, `critic.py:559-594`).
- JSON contract: `delta_material` (`analyse.py:693`, `critic.py:673,684,722`, `report.py:181-190,240-252,267-273`), `years_negative` (`analyse.py:615`, `critic.py:754`), `benchmark.per_year[].gdp_cut_low` (`analyse.py:227`, `__main__.py:211`), `panel.rows`/`panel.canonical_countries`/`panel.countries_all_years_*` (`report.py:192-204`).
- `load.py:188,192` and `load.py:41-58`: `rank`, `region`, `residual_published`.

## 1.9 Country names and aliases

Aliases are already config-driven (`load.py:201-243`; `[aliases]` at `configs/whr_gap.toml:244-251`). The dataset facts in code are:

- `load.py:204` docstring "the six documented raw spellings" (now seven alias keys).
- `load.py:395-403` (L5) requires `set(panel["country"]) == set(cfg["canonical_names"])` — i.e. `canonical_names` must be the **exact post-drop entity set**, not the raw universe.
- `load.py:209-213` / `critic.py:339-350`: exact-string matching only; no fuzzy matching or case folding.
- `tests/test_critic.py:185` hard-codes the 2015 raw SHA256.

## 1.10 Expected row counts and per-file facts

These live in the config (correct place), but they are WHR values and the code compares exactly:

- `configs/whr_gap.toml:81-109` per-file `year`, `file`, `rows` (158/157/155/156/156), `sha256`.
- `configs/whr_gap.toml:254-270`: `total_raw_rows=782`, `panel_rows=781`, `raw_country_names=170`, `canonical_countries=164`, `countries_all_years_raw=146`, `countries_all_years_panel=145`, `remainder_mean` 1.9217/1.8799, tolerance 1e-4.
- `configs/whr_gap.toml:274-281`: `uae_2018`, `expect_before=156`, `expect_after=155`.
- Checks consuming them: `load.py:353-362` (L1), `373-379` (L3), `431-436` (L9), `443-457` (L11), `489-505` (L14), `507-523` (L15); `critic.py:258-265`, `798-801`, `803-855`.
- `configs/whr_gap.toml:191-233` seeds/reps/tolerances (dataset-1 choices, correctly in config).

## 1.11 Structural assumption: one raw file per year

`load.py:104-105` (`year = int(spec["year"])`), `load.py:119` and `critic.py:248` (`cfg["columns"][str(year)]`) require **one file per year with a per-year schema**. A single country-year CSV spanning years cannot be expressed at all: `[[dataset.files]]` needs `year`, and `[columns."<year>"]` must exist for every year. This is the biggest generality gap for the dataset you describe ("a country-year file").

## 1.12 Display/CLI text (no effect on results, but wrong for dataset 2)

`__main__.py:101` (`"WHR happiness-gap pipeline."`), `:3`, `:110`; `load.py:1`; `analyse.py:3-4`, `499` (`cut low=… high=…` labelled gdp at `:211`); `report.py:365-371` names `configs/whr_gap.toml` literally.

---

# 2. Smallest changes that move each fact into the config

## 2.1 New config keys

| new/used key | type | value for `whr_gap.toml` | replaces |
|---|---|---|---|
| `[dataset] panel_path` | string | `"data/derived/panel.csv"` | `load.py:60,615,618`; `analyse.py:40`; `__main__.py:340` |
| `[dataset] year_column` | string, optional | *absent* (per-file `year` mode) | new single-file mode |
| `[dataset] missing_policy` | enum `"fail"`/`"drop"` | `"fail"` | `load.py:246-317` (drops only) |
| `[dataset] name_check` | enum `"strict"`/`"observed"` | `"strict"` | `load.py:395-403` |
| `[columns.default]` | table, optional | *absent* | new fallback for single-schema files |
| `[analysis] remainder_group` | string | `"unexplained"` | `analyse.py:42,261,270,449`; `critic.py:467-468` |
| `[analysis] delta_key` | string | `"delta_material"` | `analyse.py:693`; `critic.py:673,684,722`; `report.py` paths |
| `[[analysis.sensitivity]]` | array of tables | two entries, below | `analyse.py:520,522,534,565-566`; `report.py:257-261` |
| `[analysis.decision] direction` | string (exists) | `"negative"` | `analyse.py:600,608,614` |
| `[analysis.decision] min_matching_years` | int (exists) | `4` | `analyse.py:603,618` |
| `[report] title` | string | `"Happiness-gap decomposition, WHR 2015-2019"` | `report.py:295` |
| `[report] drop_note` | string | `"after the 2018 United Arab Emirates drop"` | `report.py:310-311` |
| `[report] disclaimer` | string | `"This is an accounting decomposition, not a causal analysis."` | `critic.py:915` |
| `[report] entity_plural` | string, optional | `"countries"` | `report.py:306-311` |
| `[analysis.critic] rng` | string, optional | `"PCG64"` | `critic.py:1000,1141` |

**Existing keys the code must start reading** (no new key, but the code currently ignores them): `[analysis] outcome` (`configs:192`), `tercile_variable` (`:206`), `tercile_labels` (`:207`), `primary_group` (`:205`), `[analysis.groups]` (`:209`), `[decision] direction`/`min_matching_years` (`:215-218`), `[panel] columns` (`:184-189`).

**Sensitivity table for `whr_gap.toml`** (order matters; these are the pinned `tercile_shares.csv` scope labels):

```toml
[[analysis.sensitivity]]
label = "2015-2017"
kind = "year_range"
start = 2015
end = 2017

[[analysis.sensitivity]]
label = "no_2018"
kind = "exclude_year"
year = 2018
```

`recomputed_terciles` stays a fixed method sensitivity appended last. Rows must be emitted in the order pooled → each year → sensitivity entries in file order, and bootstrap streams in the same order (`pooled`, years, sensitivities, `recomputed`), with `spawn(1 + len(years) + len(sensitivities) + 1)` — 9 for this dataset.

## 2.2 The constructors that must reproduce the byte-identical CSVs

Change the fixed lists into these exact constructions:

```
DECOMPOSITION_COLUMNS =
  ["year","country","tier","score","benchmark_score","gap"]
  + [f"g_{c}" for c in cfg["analysis"]["components"]]        # gdp,social,health,freedom,trust,generosity
  + [f"g_{cfg['analysis']['remainder_group']}"]               # g_unexplained  (skip if already present)

SHARE_COLUMNS =
  ["scope","year","tercile","n_rows","sum_gap"]
  + [f"s_{g}"  for g in cfg["analysis"]["groups"]]            # material,institutional,generosity,unexplained
  + [f"s_{cfg['analysis']['tercile_variable']}"]              # s_gdp
  + [f"mr_{g}" for g in cfg["analysis"]["groups"]]
  + [f"mr_{cfg['analysis']['tercile_variable']}"]             # mr_gdp
```

- `TIERS` → `cfg["analysis"]["tercile_labels"]`, positions 0/1/2.
- Sort keys: `cfg["analysis"]["tercile_variable"]` instead of `"gdp"`.
- Audit keys: `f"{tercile_variable}_cut_low"`, `f"{tercile_variable}_cut_high"` (identical strings for this dataset).
- `GROUPS` → `list(cfg["analysis"]["groups"])`, **never sorted**.
- Primary group index: `groups.index(cfg["analysis"]["primary_group"])` instead of the literal `0` at `analyse.py:328,358,410`; `g_<primary_group>` instead of `g_material`.
- `g_unexplained` in `decompose`/`_share_rows`/critic → `g_<remainder_group>`.
- Decision: direction and `min_matching_years` from config; build the criterion strings from the values; rename `years_negative`/`n_negative` to `years_matching`/`n_matching` (or keep the old names and document them as "years matching direction" — see decisions).
- `analyse.py:300,304,328,426`: the literal 3-tier shapes are fine; the tier *labels* are not.

## 2.3 Design choices I am making in this proposal (all reversible)

1. Keep the canonical panel names `year`, `country`, `country_raw`, `score`, `remainder` as a **pipeline contract**; the config maps raw → these. I do *not* recommend making `country`/`year` themselves configurable in every module; that is a large, risky rename for no dataset need.
2. Keep `rank`/`region`/`residual_published` as fixed optional panel columns (all-NA when absent). They are pipeline columns, not dataset facts.
3. Keep the output name `benchmark_score` fixed even if `outcome` changes, to avoid touching the pinned header.
4. Keep `delta_key = "delta_material"` so the JSON schema of the existing run is unchanged; a second dataset sets its own, e.g. `"delta_material"` or `"delta_income"`.
5. Sensitivity scopes are an ordered TOML array, not a free-form label grammar: the kind must be `year_range` or `exclude_year`, so the critic can recompute the mask without guessing.

## 2.4 Why this can be byte-identical (the five invariants)

For `whr_gap.toml`: (a) components order = `gdp,social,health,freedom,trust,generosity`; (b) groups order = `material,institutional,generosity,unexplained`; (c) labels = `bottom,middle,top`; (d) tercile variable = `gdp`; (e) sensitivity labels/order = `2015-2017`, `no_2018`, and stream order unchanged. Floating-point sums are order-sensitive: `df[components].sum(axis=1)` and `groupby(...)[["score", *components, "remainder"]]` must receive the same column order as today.

`bootstrap.json` **will** change (new `boundary_gap`, possibly audit key structure); that is allowed and does not affect the two pinned files. `panel.csv` must keep sha `0016FAB1…`, which also pins `[panel] columns` order.

---

# 3. What would still fail on dataset 2, and what its config must contain

The second dataset is unknown, so the config cannot be written yet. What it must eventually contain:

- `[dataset] name`, `raw_dir`, `years` (ordered, authoritative).
- Either one `[[dataset.files]]` per year with `file`, `rows`, `sha256` and a `[columns."<year>"]` map, **or** one file with `[dataset] year_column` and `[columns.default]` + `[unused_columns.default]`.
- `[columns.*]`: `country_raw`, `score`, each component → raw header names. `residual_published`, `rank`, `region` only if present.
- `[panel] columns`: canonical panel schema. It must include `year, country, country_raw, score, <components>, remainder, source_file, source_row`; optional `residual_published, rank, region`.
- `[analysis]`: `outcome="score"`, `components`, `analysis_columns`, `benchmark_size`, `identity_tolerance`, `residual_tolerance`, `primary_group`, `tercile_variable`, `tercile_labels`, `remainder_group`, `delta_key`, `[groups]` (every component in exactly one group), `[decision]`, `[[sensitivity]]`, `[bootstrap]`.
- `[aliases]` (exact strings) and `canonical_names`: under `name_check="strict"` this must be exactly the post-drop entity set.
- `[[drops]]` per missing row, or `missing_policy="drop"` with a reason.
- `[expect]`: total raw rows, panel rows, canonical count, all-years counts, remainder means (optional if made optional), per-file rows; `[report]` strings.

Failure modes that remain after the changes above, or that fail **today**:

| situation | what happens / what is needed |
|---|---|
| **one CSV spanning years** | Today: unexpressible (`load.py:105,119`). Needs `year_column` + `[columns.default]` in load **and** the same fallback in the critic's C1 rebuild (`critic.py:275-286`). |
| **different component names or count** | Today: `NUMERIC_FIELDS`/`DECOMPOSITION_COLUMNS`/`SHARE_COLUMNS`/`GROUPS` KeyError or silent omission. After §2.2: works if every component is in exactly one group; otherwise the gap identity fails (residual ≠ 0) and analyse stops. |
| **different year range** | Today: `<=2017` residual check silently checks nothing or the wrong years; sensitivity scopes and labels are wrong; report KeyError on `sensitivity["2015-2017"]`; "4 of 5" text wrong. After §2.1: residual years come from the column map; scopes/labels from config; threshold from config. Still: a year range shorter than 3 years cannot support 3 terciles; `min_matching_years` must be ≤ `len(years)`. |
| **different country count** | `benchmark_size` must be ≤ the smallest per-year row count (`analyse.py:172-173`, `critic.py:425-429`). Each year needs ≥ `benchmark_size + 3` rows for three non-empty tiers, and enough countries that the cluster bootstrap rarely empties a tier (`analyse.py:326,543-555`; A4 `critic.py:1146`). Small panels will fail on empty-tier replicates — this is a genuine limit, not a bug. `L11` counts must be supplied for the new dataset. |
| **missing values** | Today: hard failure at L8/C4 unless every row is an explicit `[[drops]]` entry with exact `expect_before`/`expect_after`, `missing_in` and reason (`load.py:246-317`). For a file with many missing cells this is impractical; `missing_policy="drop"` should drop and log n before/n after/reason per year (AGENTS rule 2) and the critic must mirror it. |
| **country names needing aliases** | Exact aliases only. Any new spelling must be added; no case/whitespace normalisation. Under `name_check="strict"`, `canonical_names` must equal the post-drop set exactly, so a name that appears only in a dropped row makes L5/C3 fail. `name_check="observed"` would accept the mapped names and record the set in `panel_manifest.json` for freezing. |
| **tercile variable not a component** | `critic.py:593-594` needs `g_<tercile_variable>` in `decomposition.csv`; today analyse only writes `g_<component>`. Either require the tercile variable to be a component, or write its gap column too (would change `decomposition.csv` only for new datasets, not for `gdp`). |
| **primary group not first / group names different** | Today: `shares[:,2,0]` assumes index 0 and `GROUPS` is fixed (`analyse.py:328`). After §2.2: works. |
| **direction `"positive"`** | Today: analyse ignores it and computes "negative" support; D2/caveats wrong. After §2.1: works; note the JSON key rename if you approve it. |
| **outcome not called `score`** | `[analysis] outcome` exists but is unused. Either always map the raw outcome to canonical `score`, or use `outcome` throughout (larger change; `benchmark_score` name stays). |
| **two datasets in one repo** | Fixed `data/derived/panel.csv` collides; second run overwrites the first panel and invalidates its critic. Needs `panel_path`. |
| **report** | Title, "five years", UAE sentence, sensitivity keys, `s_gdp`/`mr_material` prose and the config path are all hard-coded. After §2.1 they are config-derived. |
| **critic on archived runs** | Editing `whr_gap.toml` changes its sha; C1 (`critic.py:266-271`) then rejects `20261206T103127Z…` unless the run is redone. That is the intended check, but it means the canonical run becomes "old config" — keep it, don't re-criticise it with the new config. |

---

# 4. What the critic and the report need; which checks hard-code WHR facts

## 4.1 Critic

It must keep importing nothing from `load.py`/`analyse.py` (`critic.py:1-13`), and must keep recomputing benchmark membership (`:217-224`), terciles (`:497-505`), the gap identity (`:564-568`), shares (`:581-595`), Delta (`:672-701`), D1/D2 (`:728-759`) and the two extra bootstraps (`:977-1187`) itself.

Config it must read for dataset 2: file list + per-file `year`/`year_column` + rows + sha + column maps + `unused_columns`; `years`; all `[expect]` counts; aliases + canonical names + `name_check`; drops or `missing_policy`; `outcome`; `components`; `analysis_columns`; `benchmark_size`; `tercile_variable`; `tercile_labels`; `groups`; `primary_group`; `remainder_group`; `delta_key`; `direction`; `min_matching_years`; `bootstrap` seed/reps/rng/ci; `critic` seeds/range; `report.disclaimer`.

Hard-coded WHR facts in the critic **today**:

- `critic.py:217-224`: benchmark sort by `score`/`country`; `:447-474`: `["score", *components, "remainder"]` and `g_remainder → g_unexplained`.
- `critic.py:673,684,722`: JSON path `delta_material` (also `:936-940` in A1). If `delta_key` changes, these must follow.
- `critic.py:754-756`: stored key `years_negative`, regardless of direction.
- `critic.py:593-594`: assumes `g_<tercile_variable>` exists in `decomposition.csv`.
- `critic.py:915`: exact disclaimer string; `:917-919`: fixed group vocabulary added to the causal mask; `:884-909`: the English causal-term list.
- `critic.py:1000,1141`: `PCG64` literal for A2/A4, ignoring `bootstrap.rng`.
- `critic.py:1078-1079`: `REBOOTSTRAP_REPS=2000`, `REBOOTSTRAP_TOLERANCE=0.02` (documented fixed; not dataset facts).
- `critic.py:108-121` (`_scope_mask`): scope grammar `pooled`, `year`, `YYYY-YYYY`, `no_YYYY`. A config-driven `[[sensitivity]]` with explicit kinds removes the guesswork; keep the grammar as a fallback.
- `critic.py:1310-1329`: check-id and year masking for A3; years already come from config (good).
- `critic.py:1198-1206`: fixed ledger file set (pipeline contract, fine).
- `critic.py:266-271`, `:798-801`, `:829-855`: exact expected counts and row-log chain — these need the new dataset's counts (or the optional-record mode).

C5 (`:385-416`) and C7 (`:490-505`) are already the most generic checks in the codebase; make analyse match them.

## 4.2 Report

It may keep reading only `validation.json`, `bootstrap.json`, `tercile_shares.csv` (`report.py:105-117`) and must keep routing every number through `cite` (`:119-165`).

Config it must read for dataset 2: `title`, `primary_group` (label), `groups` (table columns), `tercile_variable`, `years`, sensitivity labels, `drop_note`, `entity_plural`, `limitations`, `delta_key`, `disclaimer`, and its own path (`cfg["_path"]`).

Hard-coded WHR facts in the report today: `report.py:226-234` (columns), `:239-252` and `:257-276` (JSON paths/labels), `:278-286` (negative prose), `:295` (title), `:301,331-333` (`Delta_material`), `:306-311` ("all five", "2018 United Arab Emirates"), `:316` (header), `:326` and `:328-329` (`s_gdp`, `s_material`, `mr_material`), `:365-371` (`configs/whr_gap.toml`).

Report text can be kept byte-identical for `whr_gap` if `title`, `drop_note`, the number-word "five" and the "fifth group" ordinal are generated from config/`len(years)`/`len(groups)`. That is a stretch goal; only the two CSVs are pinned.

---

# 5. `boundary_gap` in `bootstrap.json`

The values are already computed in `split_benchmark` (`analyse.py:176-191`): `benchmark_min_score` (`s20`), `best_nonbenchmark_score` (`s21`), and `boundary_tie` (`:188`, `np.isclose(s20, s21, rtol=0.0, atol=1e-12)`). There is no explicit gap field yet, although `plan.md:52-54` says "The closest boundary gap in each year is recorded in bootstrap.json."

Proposal, inside the same per-year audit object (`analyse.py:181-190`):

```json
{
  "year": 2015,
  "benchmark_rows": 20,
  "nonbenchmark_rows": 138,
  "benchmark_min_score": 6.901,
  "best_nonbenchmark_score": 6.867,
  "boundary_gap": 0.034,
  "boundary_tie": false
}
```

- `boundary_gap = float(s20 - s21)`, non-negative by construction.
- `boundary_tie = bool(boundary_gap <= 1e-12)`; keep the existing `np.isclose` semantics so the flag does not change meaning.
- For this dataset the audit already gives gaps 0.034 (2015), 0.093 (2016), 0.0000001869 (2017), etc.; 2017 is the near-tie.
- Important: a true tie makes some `gap_i == 0`, so `decompose` stops at `analyse.py:274-279` **before** `bootstrap.json` is written. A `boundary_tie: true` is therefore unreachable in a successful run; the flag is an audit/error-explanation field. I would include the year and the audit row in that error message.
- This touches `bootstrap.json` only. If the report should mention near-ties, it can cite `bootstrap.benchmark.per_year.<i>.boundary_gap` (A3 will resolve it), but that adds a number to the report and changes `report.md`, not the pinned CSVs.

---

# 6. Tests, risks and change order

## 6.1 Tests to add

1. **Generality fixture (the central test)**: a synthetic country-year dataset in a temp dir, one CSV spanning years, raw columns `Country`, `Ladder`, `LogGDP`, `Support`, `Life`, 3 components, a different year range (say 2001-2004), 15 entities, one missing value, one alias, group names `material`/`institutional`/`residual`, labels `low`/`mid`/`high`, `tercile_variable="LogGDP"`-mapped canonical name. Run the full `main(["run", ...])` into temp `--results-dir`/`--run-id` and assert exit 0, all outputs exist, critic passes, and `tercile_shares.csv` contains the configured scope labels. This test is what "no Python edits" means.
2. **Golden-hash test**: run `whr_gap` into a temp results dir and assert `decomposition.csv` and `tercile_shares.csv` equal the two pinned hashes. Skip/mark slow if the 10k bootstrap runtime is a concern (the existing `SingleCommandTests` already runs the full pipeline).
3. **`boundary_gap` test**: on a synthetic panel, assert `split_benchmark` returns `boundary_gap = s20-s21` and `boundary_tie=False`; on a constructed boundary tie, assert `boundary_tie=True` and that `decompose` raises with the year/country in the message.
4. **Single-file / `columns.default` test**: load a two-year single CSV with one schema; assert years and row counts.
5. **Missing policy test**: policy `"drop"` logs one row per year with `n_before`, `n_after`, reason; default `"fail"` raises.
6. **Config-driven analyse test**: a panel where `tercile_variable` is not `gdp`, and a config whose `primary_group` is second in `groups`; assert the correct shares and Delta are produced (this is the regression test for `shares[:,2,0]`).
7. **Critic independence test**: assert `load` and `analyse` are not in `sys.modules` as dependencies of the critic (or inspect the source for imports). This protects the requirement mechanically.
8. **A3/report test updates**: replace the exact WHR strings in `tests/test_report.py:245-256` with assertions derived from config; keep one whr_gap snapshot if you want byte-identical report coverage.

Tests to change:
- `tests/test_critic.py:24-26` (fixed config/panel/raw paths) → add a fixture-based variant; keep the existing one for `whr_gap`.
- `tests/test_report.py:29`, `:227` (`format_number(781)`), `:357` (`panel_rows = 781`) → keep as whr_gap-specific, or parametrise.
- `tests/test_critic.py:185` (2015 raw sha) stays as the whr_gap fixture.

## 6.2 Risks to existing outputs

| risk | effect | control |
|---|---|---|
| Changing group order or iterating a sorted dict | `tercile_shares.csv` column order → hash change | use `list(cfg["analysis"]["groups"])`, TOML order, never `sorted` |
| Changing tier labels/order | `tier` values in `decomposition.csv` → hash change | labels exactly `bottom,middle,top` |
| Deriving components in a different order | float sum order → tiny numeric differences | keep the config order, verify panel sha `0016FAB1…` |
| Changing sensitivity rows/labels/order | `tercile_shares.csv` scope rows → hash change | exact labels and order; compare hash |
| Changing `spawn(9)` / order | all bootstrap values shift | compute the count from config (=9); verify `bootstrap.json` deltas unchanged. I believe `SeedSequence.spawn(n)` child *i* does not depend on `n`, but I am not certain — the delta comparison is the check. |
| Using `cfg["panel"]["columns"]` | panel column order must match `PANEL_COLUMNS` | the config list is already identical in order |
| `panel_path` key | `bootstrap.json` path string changes only | keep `data/derived/panel.csv` for whr_gap; only the two CSVs are pinned, but the panel sha check and tests use that path |
| `boundary_gap` | `bootstrap.json` hash changes | expected; no CSV effect |
| Config edit | config sha changes → new run id; C1 rejects the archived run | keep the old run folder; tests already stamp the sha |
| Renaming `years_negative` | `bootstrap.json` schema changes; critic/report/tests must change together | do it in one atomic edit, or skip (see decisions) |
| Missing-policy change | could silently change row sets | default `"fail"`; whr_gap keeps enumerated drop |
| `expect` made optional | weakens L3/L9/L11/C1 | only in `"record"` mode; whr_gap keeps all counts strict |

## 6.3 Order of changes, with a check after each

0. **Baseline record** (no code): note the three hashes above and keep `results/20261206T103127Z…` untouched.
1. **`load.py`: config-driven schema** — `[panel] columns`, `outcome`, components; optional `panel_path`. Check: run the pipeline into a temp results dir; `panel.csv` sha = `0016FAB1…`; both pinned CSVs unchanged; all tests pass.
2. **`analyse.py`: read existing keys** — labels, groups, tercile variable, primary group, remainder group, direction, min years. No output-format change. Check: both pinned CSVs unchanged; bootstrap deltas unchanged.
3. **`analyse.py`: config-driven sensitivity scopes + stream order.** Check: both pinned CSVs unchanged (scope rows!) and bootstrap delta values identical (stream check).
4. **Boundary gap.** Check: CSVs unchanged; `bootstrap.json` has `boundary_gap` per year; critic passes.
5. **Single-file mode** (`year_column`, `columns.default`) in `load.py` **and** the critic's C1 rebuild. Check: whr_gap unchanged; new fixture passes.
6. **Missing policy + optional `[expect]`/`name_check`.** Check: whr_gap unchanged; failure-path test still exits 2 and writes no `report.md`.
7. **Critic**: `remainder_group`, `delta_key`, entity/benchmark sort contract, disclaimer and causal-mask vocabulary from config, critic RNG key. Check: critic passes on a fresh whr_gap run; independence test passes; all negative tests still trip their check.
8. **Report**: config-driven title, labels, table columns, sensitivity rows, flip prose, drop note, config path. Check: `report.md` builds, A3 passes, and ideally `report.md` sha stays `7FCADB46…4CA` if you want the strongest check.
9. **Docs and tests** (item 7 and 6.1). Check: full suite; golden hashes.

---

# 7. WHR-specific parts of `data/README.md` and `plan.md`

## 7.1 `data/README.md`

- **Provenance**: lines 5-10 ("Five annual World Happiness Report (WHR) country-year tables, 2015-2019").
- **Files**: lines 12-23 (per-file rows/cols, `Happiness Score`/`Happiness.Score`/`Score`, 782/781/681).
- **Things**: lines 27-52 (`six` components named; "20 highest-Score"; "income tercile / GDP component").
- **Relations**: line 60 ("exactly 20 members"); the rest of lines 56-62 are generic.
- **Rules**: line 69 (12/13/12/9/9 per-year schemas), lines 82-83 (2015-2017 residual), lines 88-92 (top 20 by score), lines 103-106 (`s_material`, `s_gdp`).
- **Taxonomy**: lines 121-132 (WHR components, materially-school grouping).
- **Known data issues**: lines 134-150 (2018 UAE, Dystopia, 2018 renames, 164/146, rank ties, decimals).
- **Canonical names**: lines 152-166 (the six/seven alias table) — generic *rule*, WHR *content*.
- **Derived data**: lines 170-175 (the six component column names).
- **Hashes**: lines 177-185.

For generality: R1-R10 and the "Exact aliases only" rule are pipeline rules; everything above that names a WHR column, year, count or component is dataset-1 content. The clean split is a short "Config contract" section (the keys in §2.1) plus a clear label on the rest: "Dataset 1 (whr_gap) facts; the authoritative copy is the config." I would not delete the WHR facts, because they document dataset 1 and the hashes.

## 7.2 `plan.md` — exact new wording, for your approval

`plan.md` is dataset 1's approved record, so many WHR facts should stay. Four places state a dataset-1 value as if it were the universal rule. Proposed replacements, nothing else:

**(a) §2, lines 32-35** — replace:

```
- One TOML config per dataset+question, e.g. configs/whr_gap.toml: outcome,
  components, grouping, benchmark size, years, column map, aliases, canonical
  names, expected rows, hashes, known NaNs/drops, seed, bootstrap reps.
- Dataset facts live only in the config; code and critic read them.
```

with:

```
- One TOML config per dataset+question, e.g. configs/whr_gap.toml: outcome,
  components, grouping, benchmark size, years, column map (per year, or one
  default map plus a year column), aliases, canonical names, expected rows,
  hashes, known NaNs/drops (or a declared missing-value policy), seed,
  bootstrap reps.
- The config also names the decision inputs (direction, minimum matching
  years), the sensitivity scopes, the remainder group, the primary group, the
  tercile variable, the panel path and every report string that mentions a
  dataset fact. No dataset fact is hard-coded in load.py, analyse.py,
  critic.py or report.py.
- Dataset facts live only in the config; code and critic read them.
```

**(b) §3, lines 39 and 51-54** — replace:

```
For year t, B_t = 20 highest-Score country-years. For non-benchmark i:
```

with:

```
For year t, B_t = the top `benchmark_size` country-years by Score. For non-benchmark i:
```

and replace:

```
sum_i gap_i. Only non-benchmark rows enter, so gap_i >= 0; a Score tie at the
20th/21st boundary would give gap_i = 0, so the analysis requires gap_i > 0 at
runtime and stops otherwise. The closest boundary gap in each year is recorded
in bootstrap.json.
```

with:

```
sum_i gap_i. Only non-benchmark rows enter, so gap_i >= 0; a Score tie at the
benchmark boundary would give gap_i = 0, so the analysis requires gap_i > 0 at
runtime and stops otherwise. For each year bootstrap.json records
benchmark.per_year[].boundary_gap = lowest benchmark Score minus the best
non-benchmark Score, with a boundary_tie flag.
```

**(c) §5, lines 77-83** — replace:

```
Supported if (D1) the pooled 95% CI upper bound for Delta_material =
s_material(top tercile) - s_material(bottom tercile) is < 0, (D2) the per-year
Delta_material is negative in >=4 of 5 years, matching the hypothesised
negative direction (any year whose estimate is non-negative is a flip and is
reported as a caveat), and (D3) the critic passes. Wrong if D1 or D2
fails, or the critic fails. Report every any-year flip as a caveat; report the
2015-2017-only and no-2018 sensitivities alongside.
```

with:

```
Supported if (D1) the pooled 95% CI upper bound for Delta_material =
s_material(top tercile) - s_material(bottom tercile) is below 0, (D2) the
per-year Delta_material matches the configured direction (`direction`, negative
for this dataset) in at least `min_matching_years` of the configured years
(4 of 5 for this dataset; any year whose estimate does not match the direction
is a flip and is reported as a caveat), and (D3) the critic passes. Wrong if D1
or D2 fails, or the critic fails. Report every flip as a caveat; report the
configured sensitivity scopes (2015-2017 only and no-2018 for this dataset)
alongside.
```

**(d) §7, C5 and C6, lines 102-104** — replace:

```
C5  R5 2015-17 published residual within 0.001 of score - sum(six); the
    remainder identity is by construction, not a check.
C6  R6 exactly 20 benchmark rows per year; benchmark and terciles disjoint.
```

with:

```
C5  R5 published residual, in every year whose column map has a published
    residual, within the configured tolerance of score - sum(components); the
    remainder identity is by construction, not a check.
C6  R6 exactly the configured benchmark size per year; benchmark and terciles
    disjoint.
```

Optional (cosmetic, not required): §4 line 58 "sort non-benchmark rows by GDP" → "by the configured tercile variable (GDP for this dataset)". I would leave it, since §2 will now say the variable is configured.

---

# Decisions I need from you

1. **plan.md wording** — approve (a)-(d) or reject any; I will not touch `plan.md` until you say so.
2. **Single-file datasets** — add `year_column` + `[columns.default]` (needed if dataset 2 is one CSV), or require one file per year?
3. **Missing values** — keep enumerated `[[drops]]` only (zero new code), or add `missing_policy="drop"` (my recommendation)?
4. **JSON key rename** — rename `years_negative`/`n_negative` to `years_matching`/`n_matching` (honest for a positive direction), or keep the old names and only make direction/threshold config-driven?
5. **Expectation counts** — keep every `[expect]` count mandatory, or allow a first "record" run that writes the observed counts to `panel_manifest.json` for you to paste into the config?
6. **Report byte-identity** — is keeping `report.md` at `7FCADB46…4CA` for `whr_gap` a requirement (I can generate the exact current sentences from config), or may the report text change slightly while the two CSVs stay pinned?

Once approved, I will need to switch out of Plan mode to edit `load.py`, `analyse.py`, `critic.py`, `report.py`, `__main__.py`, `whr_gap.toml` and the tests.