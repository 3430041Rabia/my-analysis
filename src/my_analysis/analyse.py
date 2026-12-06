"""Benchmark, decomposition, terciles and bootstrap (plan.md sections 3-5).

Reads the load stage's ``data/derived/panel.csv`` and writes three files into
``results/<run_id>/``:

* ``decomposition.csv`` - one row per non-benchmark country-year;
* ``tercile_shares.csv`` - group shares by scope and within-year GDP tercile;
* ``bootstrap.json`` - country-cluster bootstrap, sensitivities, D1/D2.

pandas and numpy only. No critic, no report.

Approved analysis choices (this stage):

* terciles cut by position after sorting (gdp asc, country asc):
  ``k1 = round(n/3)``, ``k2 = round(2n/3)`` (half-up), so a tie at a cut is
  split by country name (C1);
* the benchmark mean is fixed at its full-sample value in every replicate (C4);
* the bootstrap resamples countries, and a drawn country contributes all of its
  non-benchmark rows in the scope (C3);
* independent PCG64 streams spawned from ``SeedSequence(seed)`` in a fixed
  order (C5);
* percentile CI with numpy's linear interpolation (C6);
* point estimates from the full sample, not from the bootstrap mean (C7).
"""

from __future__ import annotations

import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .load import load_config, resolve_panel_path, sha256_file

PANEL_PATH = Path("data/derived/panel.csv")


def tier_labels(cfg: dict[str, Any]) -> list[str]:
    """Tier labels in ascending order, from the config."""
    labels = [str(x) for x in cfg["analysis"]["tercile_labels"]]
    if len(labels) != 3:
        raise AnalyseError(
            f"[analysis] tercile_labels must have exactly 3 labels, got {labels}"
        )
    return labels


def groups(cfg: dict[str, Any]) -> list[str]:
    """Group names in TOML order; never sorted."""
    return [str(group) for group in cfg["analysis"]["groups"]]


def tercile_variable(cfg: dict[str, Any]) -> str:
    return str(cfg["analysis"]["tercile_variable"])


def primary_group(cfg: dict[str, Any]) -> str:
    return str(cfg["analysis"]["primary_group"])


def remainder_group(cfg: dict[str, Any]) -> str:
    return str(cfg["analysis"].get("remainder_group", "unexplained"))


def sensitivity_scopes(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Configured sensitivity scopes, in TOML order.

    Each entry carries ``label``, ``kind`` and a ``mask`` callable that takes a
    year Series and returns a boolean mask. Supported kinds are ``year_range``
    (inclusive start/end) and ``exclude_year``; an empty list is valid.
    """
    raw = cfg["analysis"].get("sensitivity", [])
    if not isinstance(raw, list):
        raise AnalyseError("[analysis.sensitivity] must be an array of tables")
    reserved = {"pooled", "recomputed_terciles"}
    reserved |= {str(int(y)) for y in cfg["dataset"]["years"]}
    scopes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise AnalyseError(f"[analysis.sensitivity] entry {index} must be a table")
        label = str(entry.get("label", "")).strip()
        if not label:
            raise AnalyseError(
                f"[analysis.sensitivity] entry {index} needs a non-empty label"
            )
        if label in seen:
            raise AnalyseError(f"[analysis.sensitivity] duplicate label {label!r}")
        if label in reserved:
            raise AnalyseError(
                f"[analysis.sensitivity] label {label!r} collides with a reserved "
                f"scope name {sorted(reserved)}"
            )
        seen.add(label)
        kind = str(entry.get("kind", ""))
        if kind == "year_range":
            try:
                start = int(entry["start"])
                end = int(entry["end"])
            except KeyError as exc:
                raise AnalyseError(
                    f"[analysis.sensitivity] {label!r} (year_range) needs start "
                    f"and end ({exc})"
                ) from exc
            if start > end:
                raise AnalyseError(
                    f"[analysis.sensitivity] {label!r}: start {start} > end {end}"
                )

            def mask(year: pd.Series, start: int = start, end: int = end) -> pd.Series:
                return (year >= start) & (year <= end)

            scope: dict[str, Any] = {"label": label, "kind": kind, "start": start, "end": end}
        elif kind == "exclude_year":
            try:
                excluded = int(entry["year"])
            except KeyError as exc:
                raise AnalyseError(
                    f"[analysis.sensitivity] {label!r} (exclude_year) needs year "
                    f"({exc})"
                ) from exc

            def mask(year: pd.Series, excluded: int = excluded) -> pd.Series:
                return year != excluded

            scope = {"label": label, "kind": kind, "year": excluded}
        else:
            raise AnalyseError(
                f"[analysis.sensitivity] {label!r}: kind must be 'year_range' or "
                f"'exclude_year', got {kind!r}"
            )
        scope["mask"] = mask
        scopes.append(scope)
    return scopes


def decomposition_columns(cfg: dict[str, Any]) -> list[str]:
    """Decomposition CSV columns, built from the configured components/groups."""
    components = [str(c) for c in cfg["analysis"]["components"]]
    columns = ["year", "country", "tier", "score", "benchmark_score", "gap"]
    columns += [f"g_{component}" for component in components]
    remainder_column = f"g_{remainder_group(cfg)}"
    if remainder_column not in columns:
        columns.append(remainder_column)
    return columns


def share_columns(cfg: dict[str, Any]) -> list[str]:
    """Share CSV columns, built from the configured groups and tercile variable."""
    group_names = groups(cfg)
    variable = tercile_variable(cfg)
    return (
        ["scope", "year", "tercile", "n_rows", "sum_gap"]
        + [f"s_{group}" for group in group_names]
        + [f"s_{variable}"]
        + [f"mr_{group}" for group in group_names]
        + [f"mr_{variable}"]
    )


class AnalyseError(RuntimeError):
    """Raised when the panel or an analysis invariant is not as expected."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def _round_half_up(x: np.ndarray | float) -> np.ndarray:
    return np.floor(np.asarray(x, dtype=float) + 0.5).astype(np.int64)


def _plain(obj: Any) -> Any:
    """Make a value JSON-safe (numpy scalars, NaN and pd.NA -> null)."""
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        value = float(obj)
        return None if value != value else value
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if obj is pd.NA:
        return None
    if isinstance(obj, float):
        return None if obj != obj else obj
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(_plain(payload), fh, indent=2, ensure_ascii=False)
        fh.write("\n")


# --------------------------------------------------------------------------
# panel and benchmark
# --------------------------------------------------------------------------


def read_panel(
    cfg: dict[str, Any], path: str | Path | None = None
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Read the configured panel CSV and check it is the load-stage panel."""
    path = resolve_panel_path(cfg) if path is None else Path(path)
    if not path.is_file():
        raise AnalyseError(f"panel not found: {path} (run the load stage first)")
    panel = pd.read_csv(path)

    components = [str(c) for c in cfg["analysis"]["components"]]
    required = ["year", "country", "score", *components, "remainder"]
    missing = [c for c in required if c not in panel.columns]
    if missing:
        raise AnalyseError(f"panel is missing columns: {missing}")

    expected_rows = int(cfg["expect"]["panel_rows"])
    if len(panel) != expected_rows:
        raise AnalyseError(f"panel has {len(panel)} rows, config expects {expected_rows}")

    years = [int(y) for y in cfg["dataset"]["years"]]
    got_years = sorted(int(y) for y in panel["year"].unique())
    if got_years != years:
        raise AnalyseError(f"panel years {got_years} != config {years}")

    na = {c: int(panel[c].isna().sum()) for c in required if panel[c].isna().any()}
    if na:
        raise AnalyseError(f"missing analysis values in the panel: {na}")

    meta = {
        "path": path.as_posix(),
        "sha256": sha256_file(path),
        "rows": int(len(panel)),
        "years": years,
    }
    return panel, meta


def split_benchmark(
    panel: pd.DataFrame, size: int
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """Top ``size`` rows per year by Score, ties by country name."""
    ordered = panel.sort_values(
        ["year", "score", "country"], ascending=[True, False, True], kind="stable"
    )
    bench = ordered.groupby("year", sort=True).head(size)
    is_bench = panel.index.isin(bench.index)
    nonbench = panel.loc[~is_bench].copy()

    years = sorted(int(y) for y in panel["year"].unique())
    if len(bench) != size * len(years):
        raise AnalyseError(f"{len(bench)} benchmark rows, expected {size * len(years)}")

    audit: list[dict[str, Any]] = []
    for year in years:
        b = bench.loc[bench["year"] == year]
        n = nonbench.loc[nonbench["year"] == year]
        s20 = float(b["score"].min())
        s21 = float(n["score"].max())
        boundary_gap = s20 - s21
        audit.append(
            {
                "year": year,
                "benchmark_rows": int(len(b)),
                "nonbenchmark_rows": int(len(n)),
                "benchmark_min_score": s20,
                "best_nonbenchmark_score": s21,
                "boundary_gap": float(boundary_gap),
                "boundary_tie": bool(np.isclose(s20, s21, rtol=0.0, atol=1e-12)),
            }
        )
    return bench, nonbench, audit


def assign_terciles(nonbench: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """Within-year terciles on the configured variable, ties by country name."""
    variable = tercile_variable(cfg)
    labels = tier_labels(cfg)
    out = nonbench.sort_values(["year", variable, "country"], kind="stable").reset_index(
        drop=True
    )
    pos = out.groupby("year").cumcount().to_numpy()
    n = out.groupby("year")[variable].transform("size").to_numpy()
    k1 = _round_half_up(n / 3.0)
    k2 = _round_half_up(2.0 * n / 3.0)
    code = np.where(pos < k1, 0, np.where(pos < k2, 1, 2)).astype(np.int64)
    out["tier_code"] = code
    out["tier"] = [labels[c] for c in code]

    for year, group in out.groupby("year", sort=True):
        sizes = [int((group["tier_code"] == i).sum()) for i in range(3)]
        if min(sizes) == 0:
            raise AnalyseError(f"{year}: empty tercile {sizes}")
    return out


def _tercile_audit(nonbench: pd.DataFrame, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    variable = tercile_variable(cfg)
    labels = tier_labels(cfg)
    rows: list[dict[str, Any]] = []
    for year, group in nonbench.groupby("year", sort=True):
        values = group[variable].to_numpy()
        n = int(len(values))
        k1 = int(np.floor(n / 3.0 + 0.5))
        k2 = int(np.floor(2.0 * n / 3.0 + 0.5))
        rows.append(
            {
                "year": int(year),
                "n": n,
                "k1": k1,
                "k2": k2,
                f"{variable}_cut_low": float(values[k1 - 1]),
                f"{variable}_cut_high": float(values[k2 - 1]),
                "q1_linear": float(np.quantile(values, 1.0 / 3.0)),
                "q2_linear": float(np.quantile(values, 2.0 / 3.0)),
                "sizes": {
                    tier: int((group["tier_code"] == i).sum())
                    for i, tier in enumerate(labels)
                },
            }
        )
    return rows


# --------------------------------------------------------------------------
# decomposition
# --------------------------------------------------------------------------


def decompose(
    nonbench: pd.DataFrame,
    bench: pd.DataFrame,
    cfg: dict[str, Any],
    benchmark_audit: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """gap = benchmark mean - row, split into the configured components and remainder."""
    components = [str(c) for c in cfg["analysis"]["components"]]
    means = (
        bench.groupby("year")[["score", *components, "remainder"]]
        .mean()
        .add_prefix("bm_")
    )
    out = nonbench.merge(means, left_on="year", right_index=True, how="left")

    remainder_column = f"g_{remainder_group(cfg)}"
    out["benchmark_score"] = out["bm_score"]
    out["gap"] = out["bm_score"] - out["score"]
    for component in components:
        out[f"g_{component}"] = out[f"bm_{component}"] - out[component]
    out[remainder_column] = out["bm_remainder"] - out["remainder"]

    for group, members in cfg["analysis"]["groups"].items():
        cols = [
            remainder_column if str(member) == "remainder" else f"g_{member}"
            for member in members
        ]
        out[f"g_{group}"] = out[cols].sum(axis=1)

    gcols = [f"g_{group}" for group in groups(cfg)]
    residual = out["gap"] - out[gcols].sum(axis=1)
    out.attrs["identity_max_abs_error"] = float(residual.abs().max())

    if float(out["gap"].min()) <= 0.0:
        bad = out.loc[out["gap"] <= 0.0, ["year", "country", "gap"]]
        message = (
            "non-positive gap(s) break the mean-of-ratios share: "
            f"{bad.to_dict('records')}"
        )
        if benchmark_audit:
            first_year = int(bad["year"].iloc[0])
            audit_row = next(
                (e for e in benchmark_audit if int(e["year"]) == first_year), None
            )
            if audit_row is not None:
                message += (
                    f"; benchmark boundary audit for {first_year}: {audit_row}"
                )
        raise AnalyseError(message)
    return out


# --------------------------------------------------------------------------
# bootstrap
# --------------------------------------------------------------------------


def _country_index(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    countries = np.sort(df["country"].unique())
    codes = pd.Categorical(df["country"], categories=countries).codes
    return countries, codes.astype(np.int64)


def _group_sums(
    df: pd.DataFrame, gcols: list[str], codes: np.ndarray, n_countries: int
) -> tuple[np.ndarray, np.ndarray]:
    """Per country x tier sums of each group gap and of the total gap."""
    tier = df["tier_code"].to_numpy()
    group_sums = np.zeros((n_countries, 3, len(gcols)), dtype=np.float64)
    gap_sums = np.zeros((n_countries, 3), dtype=np.float64)
    for j, col in enumerate(gcols):
        np.add.at(group_sums[:, :, j], (codes, tier), df[col].to_numpy())
    np.add.at(gap_sums, (codes, tier), df["gap"].to_numpy())
    return group_sums, gap_sums


def cluster_bootstrap(
    df: pd.DataFrame,
    gcols: list[str],
    rng: np.random.Generator,
    reps: int,
    ci: float,
    primary_index: int = 0,
) -> dict[str, Any]:
    """Country-cluster bootstrap of the primary group: s_top - s_bottom."""
    countries, codes = _country_index(df)
    n_countries = int(len(countries))
    group_sums, gap_sums = _group_sums(df, gcols, codes, n_countries)

    p = np.full(n_countries, 1.0 / n_countries, dtype=np.float64)
    p /= p.sum()
    counts = rng.multinomial(n_countries, p, size=reps)

    sums = np.einsum("rc,ctg->rtg", counts, group_sums, optimize=True)
    sums_gap = counts @ gap_sums

    empty = int((sums_gap <= 0.0).sum())
    shares = sums / sums_gap[:, :, None]
    delta = shares[:, 2, primary_index] - shares[:, 0, primary_index]

    alpha = (1.0 - ci) / 2.0
    low, high = np.quantile(delta, [alpha, 1.0 - alpha])
    return {
        "reps": int(reps),
        "countries": n_countries,
        "empty_tier_replicates": empty,
        "delta": delta,
        "ci_low": float(low),
        "ci_high": float(high),
    }


def recomputed_terciles_bootstrap(
    nonbench: pd.DataFrame,
    rng: np.random.Generator,
    reps: int,
    ci: float,
    primary_col: str,
) -> dict[str, Any]:
    """Sensitivity: terciles recomputed within year on every resampled panel."""
    countries, codes = _country_index(nonbench)
    n_countries = int(len(countries))
    p = np.full(n_countries, 1.0 / n_countries, dtype=np.float64)
    p /= p.sum()
    counts = rng.multinomial(n_countries, p, size=reps)

    weights = counts[:, codes].astype(np.float64)  # reps x rows
    empty = 0

    gap = nonbench["gap"].to_numpy()
    material = nonbench[primary_col].to_numpy()

    mat_top = np.zeros(reps, dtype=np.float64)
    gap_top = np.zeros(reps, dtype=np.float64)
    mat_bottom = np.zeros(reps, dtype=np.float64)
    gap_bottom = np.zeros(reps, dtype=np.float64)

    for _, idx in nonbench.groupby("year", sort=True).indices.items():
        w = weights[:, idx]
        cum = np.cumsum(w, axis=1)
        total = cum[:, -1]
        k1 = np.floor(total / 3.0 + 0.5)[:, None]
        k2 = np.floor(2.0 * total / 3.0 + 0.5)[:, None]
        prev = cum - w

        w_bottom = np.clip(np.minimum(cum, k1) - prev, 0.0, w)
        w_middle = np.clip(
            np.minimum(cum, k2) - np.maximum(prev, k1), 0.0, w
        )
        w_top = np.clip(cum - np.maximum(prev, k2), 0.0, w)

        year_gap_bottom = w_bottom @ gap[idx]
        year_gap_top = w_top @ gap[idx]
        empty += int((year_gap_bottom <= 0.0).sum()) + int(
            (year_gap_top <= 0.0).sum()
        )

        mat_top += w_top @ material[idx]
        gap_top += year_gap_top
        mat_bottom += w_bottom @ material[idx]
        gap_bottom += year_gap_bottom

    delta = mat_top / gap_top - mat_bottom / gap_bottom

    alpha = (1.0 - ci) / 2.0
    low, high = np.quantile(delta, [alpha, 1.0 - alpha])
    return {
        "reps": int(reps),
        "countries": n_countries,
        "empty_tier_replicates": empty,
        "ci_low": float(low),
        "ci_high": float(high),
    }


def delta_point(df: pd.DataFrame, primary_col: str) -> float:
    """Full-sample primary-group Delta = s_top - s_bottom."""
    tier = df["tier_code"].to_numpy()
    share = {}
    for code in (0, 2):
        mask = tier == code
        share[code] = float(df.loc[mask, primary_col].sum()) / float(
            df.loc[mask, "gap"].sum()
        )
    return share[2] - share[0]


# --------------------------------------------------------------------------
# share tables
# --------------------------------------------------------------------------


def _share_rows(
    df: pd.DataFrame, cfg: dict[str, Any], scope: str, year: int | None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    total_gap = float(df["gap"].sum())
    labels = tier_labels(cfg)
    group_names = groups(cfg)
    variable = tercile_variable(cfg)
    for code, tier in enumerate(labels):
        part = df.loc[df["tier_code"] == code]
        gap_sum = float(part["gap"].sum())
        row: dict[str, Any] = {
            "scope": scope,
            "year": "" if year is None else int(year),
            "tercile": tier,
            "n_rows": int(len(part)),
            "sum_gap": gap_sum,
        }
        for group in group_names:
            col = f"g_{group}"
            row[f"s_{group}"] = float(part[col].sum()) / gap_sum
            row[f"mr_{group}"] = float((part[col] / part["gap"]).mean())
        component_col = f"g_{variable}"
        row[f"s_{variable}"] = float(part[component_col].sum()) / gap_sum
        row[f"mr_{variable}"] = float((part[component_col] / part["gap"]).mean())
        rows.append(row)
    if total_gap <= 0.0:
        raise AnalyseError(f"{scope}/{year}: non-positive total gap")
    return rows


def _sum_errors(shares: pd.DataFrame, cfg: dict[str, Any]) -> tuple[float, float]:
    group_names = groups(cfg)
    primary = shares[[f"s_{group}" for group in group_names]]
    ratio = shares[[f"mr_{group}" for group in group_names]]
    return (
        float((primary.sum(axis=1) - 1.0).abs().max()),
        float((ratio.sum(axis=1) - 1.0).abs().max()),
    )


# --------------------------------------------------------------------------
# orchestration
# --------------------------------------------------------------------------


def run_analyse(
    config_path: str | Path,
    run_dir: str | Path,
) -> dict[str, Any]:
    """Run the analysis stage into an existing ``results/<run_id>/``."""
    started = time.perf_counter()
    cfg = load_config(config_path)
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise AnalyseError(f"run directory not found: {run_dir}")

    components = [str(c) for c in cfg["analysis"]["components"]]
    years = [int(y) for y in cfg["dataset"]["years"]]
    bench_size = int(cfg["analysis"]["benchmark_size"])
    identity_tol = float(cfg["analysis"]["identity_tolerance"])
    boot_cfg = cfg["analysis"]["bootstrap"]
    seed = int(boot_cfg["seed"])
    reps = int(boot_cfg["reps"])
    ci = float(boot_cfg["ci"])
    group_names = groups(cfg)
    gcols = [f"g_{group}" for group in group_names]
    labels = tier_labels(cfg)
    variable = tercile_variable(cfg)
    primary = primary_group(cfg)
    if primary not in group_names:
        raise AnalyseError(
            f"[analysis] primary_group {primary!r} is not one of groups {group_names}"
        )
    primary_index = group_names.index(primary)
    primary_col = f"g_{primary}"
    if variable not in components:
        raise AnalyseError(
            f"[analysis] tercile_variable {variable!r} is not one of components "
            f"{components}; decomposition would lack g_{variable}"
        )

    try:
        decision_cfg = cfg["analysis"]["decision"]
        direction = str(decision_cfg["direction"])
        min_matching = int(decision_cfg["min_matching_years"])
    except KeyError as exc:
        raise AnalyseError(
            f"[analysis.decision] must define direction and min_matching_years ({exc})"
        ) from exc
    if direction != "negative":
        raise AnalyseError(
            f"only direction = 'negative' is supported; config has {direction!r}"
        )
    if not 1 <= min_matching <= len(years):
        raise AnalyseError(
            f"[analysis.decision] min_matching_years={min_matching} must be between "
            f"1 and the number of configured years ({len(years)})"
        )

    scopes = sensitivity_scopes(cfg)

    panel, panel_meta = read_panel(cfg)
    bench, nonbench, benchmark_audit = split_benchmark(panel, bench_size)
    print(
        f"rows: {len(panel)} panel -> {len(nonbench)} non-benchmark "
        f"({len(bench)} benchmark rows excluded, {bench_size}/year)"
    )

    nonbench = assign_terciles(nonbench, cfg)
    tercile_audit = _tercile_audit(nonbench, cfg)
    for entry in tercile_audit:
        sizes = entry["sizes"]
        print(
            f"terciles {entry['year']}: n={entry['n']} "
            f"{sizes[labels[0]]}/{sizes[labels[1]]}/{sizes[labels[2]]} "
            f"cut low={entry[f'{variable}_cut_low']:.4f} "
            f"high={entry[f'{variable}_cut_high']:.4f}"
        )

    nonbench = decompose(nonbench, bench, cfg, benchmark_audit)
    identity_error = float(nonbench.attrs["identity_max_abs_error"])
    if identity_error > identity_tol:
        raise AnalyseError(f"gap identity error {identity_error:.3e} > {identity_tol}")
    print(
        f"identity: max |gap - sum(component gaps)| = {identity_error:.3e} "
        f"(tolerance {identity_tol})"
    )

    if int(len(nonbench)) != int(len(panel) - bench_size * len(years)):
        raise AnalyseError("non-benchmark row count is not panel rows - benchmark rows")

    # ---- shares ---------------------------------------------------------
    scope_frames: list[tuple[str, pd.DataFrame]] = []
    for scope in scopes:
        label = str(scope["label"])
        sub = nonbench.loc[scope["mask"](nonbench["year"])]
        if sub.empty:
            raise AnalyseError(f"sensitivity {label!r} selects no rows")
        scope_frames.append((label, sub))

    share_rows: list[dict[str, Any]] = []
    share_rows += _share_rows(nonbench, cfg, "pooled", None)
    for year in years:
        share_rows += _share_rows(
            nonbench.loc[nonbench["year"] == year], cfg, "year", year
        )
    for label, sub in scope_frames:
        share_rows += _share_rows(sub, cfg, label, None)
    shares = pd.DataFrame(share_rows)[share_columns(cfg)]
    primary_error, ratio_error = _sum_errors(shares, cfg)
    if primary_error > 1e-9 or ratio_error > 1e-9:
        raise AnalyseError(
            f"share sums off: ratio-of-sums {primary_error:.3e}, "
            f"mean-of-ratios {ratio_error:.3e}"
        )

    # ---- bootstrap ------------------------------------------------------
    seed_seq = np.random.SeedSequence(seed)
    order: list[Any] = ["pooled", *years, *(label for label, _ in scope_frames), "recomputed"]
    streams = seed_seq.spawn(len(order))
    stream_index = {str(name): i for i, name in enumerate(order)}

    bit_generator = getattr(np.random, str(boot_cfg["rng"]))

    def make_rng(name: str) -> np.random.Generator:
        return np.random.Generator(bit_generator(streams[stream_index[name]]))

    pooled = cluster_bootstrap(
        nonbench, gcols, make_rng("pooled"), reps, ci, primary_index
    )
    if pooled["empty_tier_replicates"]:
        raise AnalyseError(
            f"{pooled['empty_tier_replicates']} replicates have an empty tercile"
        )

    by_year: dict[int, dict[str, Any]] = {}
    for year in years:
        sub = nonbench.loc[nonbench["year"] == year]
        boot = cluster_bootstrap(
            sub, gcols, make_rng(str(year)), reps, ci, primary_index
        )
        if boot["empty_tier_replicates"]:
            raise AnalyseError(
                f"{year}: {boot['empty_tier_replicates']} replicates have an empty tercile"
            )
        by_year[year] = {
            "estimate": delta_point(sub, primary_col),
            "ci_low": boot["ci_low"],
            "ci_high": boot["ci_high"],
            "countries": boot["countries"],
        }

    sensitivities: dict[str, Any] = {}
    for scope_label, sub in scope_frames:
        boot = cluster_bootstrap(
            sub, gcols, make_rng(scope_label), reps, ci, primary_index
        )
        if boot["empty_tier_replicates"]:
            raise AnalyseError(
                f"{scope_label}: {boot['empty_tier_replicates']} replicates have "
                "an empty tercile"
            )
        sensitivities[scope_label] = {
            "estimate": delta_point(sub, primary_col),
            "ci_low": boot["ci_low"],
            "ci_high": boot["ci_high"],
            "countries": boot["countries"],
            "rows": int(len(sub)),
        }

    recomputed = recomputed_terciles_bootstrap(
        nonbench, make_rng("recomputed"), reps, ci, primary_col
    )
    if recomputed["empty_tier_replicates"]:
        raise AnalyseError(
            f"recomputed terciles: {recomputed['empty_tier_replicates']} "
            "replicates have an empty tercile"
        )
    sensitivities["recomputed_terciles"] = {
        "estimate": None,  # per-replicate only; full-sample value is the primary
        "ci_low": recomputed["ci_low"],
        "ci_high": recomputed["ci_high"],
        "countries": recomputed["countries"],
        "rows": int(len(nonbench)),
    }

    # ---- decision (D1, D2; D3 is the critic) ----------------------------
    # years_negative / n_negative are kept for schema compatibility: they mean
    # the years matching the configured direction, which is negative-only here.
    pooled_estimate = delta_point(nonbench, primary_col)
    negative_years = sorted(y for y, v in by_year.items() if v["estimate"] < 0.0)
    flips = sorted(y for y, v in by_year.items() if v["estimate"] >= 0.0)
    d1_ok = bool(pooled["ci_high"] < 0.0)
    d2_ok = bool(len(negative_years) >= min_matching)
    decision = {
        "d1": {
            "estimate": pooled_estimate,
            "ci_low": pooled["ci_low"],
            "ci_high": pooled["ci_high"],
            "upper_bound": pooled["ci_high"],
            "criterion": "pooled 95% CI upper bound < 0",
            "ok": d1_ok,
        },
        "d2": {
            "reference_sign": direction,
            "years_negative": negative_years,
            "n_negative": int(len(negative_years)),
            "n_years": int(len(years)),
            "criterion": (
                f">={min_matching} of {len(years)} year estimates negative"
            ),
            "ok": d2_ok,
            "flips": flips,
        },
        "d3": "pending_critic",
        "provisional": "supported" if (d1_ok and d2_ok) else "not supported",
        "caveats": [
            f"{year}: Delta_material is not negative ({by_year[year]['estimate']:+.4f})"
            for year in flips
        ],
    }

    # ---- write outputs --------------------------------------------------
    decomposition = nonbench.sort_values(
        ["year", "country"], kind="stable"
    ).reset_index(drop=True)
    decomposition[decomposition_columns(cfg)].to_csv(
        run_dir / "decomposition.csv", index=False, lineterminator="\n"
    )
    shares.to_csv(run_dir / "tercile_shares.csv", index=False, lineterminator="\n")

    elapsed = time.perf_counter() - started
    bootstrap_payload = {
        "stage": "analyse",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "config": {
            "path": cfg["_path"],
            "sha256": cfg["_sha256"],
            "dataset": cfg["dataset"]["name"],
        },
        "panel": panel_meta,
        "rows": {
            "panel": int(len(panel)),
            "benchmark": int(len(bench)),
            "nonbenchmark": int(len(nonbench)),
            "benchmark_per_year": bench_size,
        },
        "benchmark": {
            "rule": (
                f"top {bench_size} by Score descending, "
                "ties by country name ascending"
            ),
            "per_year": benchmark_audit,
        },
        "terciles": {
            "rule": (
                f"within year, sort non-benchmark rows by ({variable} asc, "
                "country asc); bottom = first round(n/3), middle = next to "
                "round(2n/3), top = rest; ties at a cut split by country name"
            ),
            "per_year": tercile_audit,
        },
        "identity": {
            "max_abs_error": identity_error,
            "tolerance": identity_tol,
        },
        "shares": {
            "ratio_of_sums_max_error": primary_error,
            "mean_of_ratios_max_error": ratio_error,
            "tolerance": 1e-9,
        },
        "bootstrap": {
            "seed": seed,
            "reps": reps,
            "rng": str(boot_cfg["rng"]),
            "ci": ci,
            "unit": "country (all non-benchmark rows of a drawn country)",
            "benchmark": "fixed at full-sample values",
            "streams": {
                str(name): [int(k) for k in streams[stream_index[str(name)]].spawn_key]
                for name in order
            },
            "pooled_countries": pooled["countries"],
            "empty_tier_replicates": pooled["empty_tier_replicates"],
        },
        "delta_material": {
            "definition": f"s_{primary}(top) - s_{primary}(bottom)",
            "pooled": {
                "estimate": pooled_estimate,
                "ci_low": pooled["ci_low"],
                "ci_high": pooled["ci_high"],
            },
            "by_year": {str(y): by_year[y] for y in years},
        },
        "sensitivity": sensitivities,
        "decision": decision,
        "checks": {
            "nonbenchmark_rows": int(len(nonbench)),
            "three_nonempty_tiers_per_year": True,
            "identity_ok": bool(identity_error <= identity_tol),
            "shares_sum_ok": bool(primary_error <= 1e-9 and ratio_error <= 1e-9),
            "no_empty_tier_replicates": True,
            "gap_positive": True,
        },
        "outputs": {
            "decomposition_csv": (run_dir / "decomposition.csv").as_posix(),
            "tercile_shares_csv": (run_dir / "tercile_shares.csv").as_posix(),
            "bootstrap_json": (run_dir / "bootstrap.json").as_posix(),
        },
        "seconds": round(elapsed, 3),
    }
    _write_json(run_dir / "bootstrap.json", bootstrap_payload)

    # ---- row log (two analysis rows, approved C16) ----------------------
    log_path = run_dir / "row_log.csv"
    log = pd.read_csv(log_path)
    sizes_text = "; ".join(
        f"{e['year']} " + "/".join(str(e["sizes"][t]) for t in labels)
        for e in tercile_audit
    )
    extra = pd.DataFrame(
        [
            {
                "step": "benchmark",
                "year": None,
                "n_before": int(len(panel)),
                "n_after": int(len(nonbench)),
                "n_removed": int(len(panel) - len(nonbench)),
                "reason": (
                    f"{bench_size} benchmark rows per year (top Score, ties by "
                    "country name) excluded from decomposition and terciles"
                ),
            },
            {
                "step": "tercile",
                "year": None,
                "n_before": int(len(nonbench)),
                "n_after": int(len(nonbench)),
                "n_removed": 0,
                "reason": f"within-year {variable.upper()} terciles, sizes {sizes_text}",
            },
        ]
    )
    pd.concat([log, extra], ignore_index=True).to_csv(
        log_path, index=False, lineterminator="\n"
    )

    share_keys = [c for c in share_columns(cfg) if c.startswith(("s_", "mr_"))]
    pooled_shares = {
        row["tercile"]: {
            "n_rows": row["n_rows"],
            **{key: row[key] for key in share_keys},
        }
        for row in share_rows
        if row["scope"] == "pooled"
    }

    return {
        "run_dir": run_dir.as_posix(),
        "panel_rows": int(len(panel)),
        "benchmark_rows": int(len(bench)),
        "nonbenchmark_rows": int(len(nonbench)),
        "benchmark_audit": benchmark_audit,
        "tercile_audit": tercile_audit,
        "pooled_shares": pooled_shares,
        "delta_material": {
            "estimate": pooled_estimate,
            "ci_low": pooled["ci_low"],
            "ci_high": pooled["ci_high"],
        },
        "by_year": by_year,
        "sensitivity": sensitivities,
        "decision": decision,
        "seconds": round(elapsed, 3),
        "outputs": bootstrap_payload["outputs"],
    }
