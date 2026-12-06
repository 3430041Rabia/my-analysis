"""Independent critic for the happiness-gap pipeline (plan.md section 7).

The critic deliberately does **not** import anything from ``load.py`` or
``analyse.py``.  It reads the config, the raw files, ``data/derived/panel.csv``
and the analysis outputs itself, and recomputes the quantities it checks:
raw hashes and schemas, panel provenance, benchmark membership, terciles,
decomposition identity, shares, ``Delta_material``, the decision and a placebo
distribution.

C1-C10 map to rules R1-R10 in ``data/README.md``.  A1 (range) and A2 (placebo)
are extra sanity checks.  Any failed check makes ``run_critic`` write
``critic_report.json`` and return a report with ``passed == False``; the caller
must then exit nonzero and must not write a report.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import re
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


class CriticError(RuntimeError):
    """Raised when the critic cannot even assemble its inputs."""


# --------------------------------------------------------------------------
# generic helpers
# --------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _load_config(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise CriticError(f"config not found: {path}")
    with path.open("rb") as fh:
        cfg = tomllib.load(fh)
    cfg["_path"] = path.as_posix()
    cfg["_sha256"] = _sha256_file(path)
    return cfg


def _read_json(path: Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _plain(obj: Any) -> Any:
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
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        try:
            return _plain(obj.item())
        except (TypeError, ValueError):
            return str(obj)
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(_plain(payload), fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def _close(left: float, right: float, tol: float = 1e-9) -> bool:
    return abs(float(left) - float(right)) <= tol


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _scope_mask(
    df: pd.DataFrame, scope: str, year: Any, cfg: dict[str, Any] | None = None
) -> pd.Series:
    """Resolve a scope label in ``tercile_shares.csv`` without hard-coding WHR.

    Configured ``[[analysis.sensitivity]]`` labels are matched first (by label),
    so labels that are not a year grammar work. The label grammar is kept as a
    fallback for archived runs.
    """
    scope = str(scope)
    if scope == "pooled":
        return pd.Series(True, index=df.index)
    if scope == "year":
        return df["year"].eq(int(float(year)))
    if cfg is not None:
        for entry in cfg["analysis"].get("sensitivity", []) or []:
            if str(entry.get("label", "")) != scope:
                continue
            kind = str(entry.get("kind", ""))
            if kind == "year_range":
                return df["year"].between(int(entry["start"]), int(entry["end"]))
            if kind == "exclude_year":
                return df["year"].ne(int(entry["year"]))
            raise ValueError(f"sensitivity {scope!r} has unknown kind {kind!r}")
    match = re.fullmatch(r"(\d{4})-(\d{4})", scope)
    if match:
        return df["year"].between(int(match.group(1)), int(match.group(2)))
    match = re.fullmatch(r"no_(\d{4})", scope)
    if match:
        return df["year"].ne(int(match.group(1)))
    raise ValueError(f"unknown scope label: {scope!r}")


def _sensitivity_labels(cfg: dict[str, Any]) -> list[str]:
    """Configured sensitivity labels in TOML order (may be empty)."""
    return [
        str(entry.get("label", ""))
        for entry in cfg["analysis"].get("sensitivity", []) or []
    ]


def _remainder_group(cfg: dict[str, Any]) -> str:
    """Configured remainder group (its decomposition column is ``g_<name>``)."""
    return str(cfg["analysis"].get("remainder_group", "unexplained"))


def _group_cols(cfg: dict[str, Any]) -> list[str]:
    return [f"g_{g}" for g in cfg["analysis"]["groups"]]


def _ensure_group_cols(df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """Add group gap columns from the config taxonomy when a file omits them.

    ``decomposition.csv`` carries the component gaps (and the remainder gap),
    not the material/institutional sums; the critic derives those itself.
    """
    out = df.copy()
    remainder_col = f"g_{_remainder_group(cfg)}"
    for group, members in cfg["analysis"].get("groups", {}).items():
        col = f"g_{group}"
        if col in out.columns:
            continue
        cols = [
            remainder_col if str(member) == "remainder" else f"g_{member}"
            for member in members
        ]
        out[col] = out[cols].sum(axis=1)
    return out


def _delta_material(
    df: pd.DataFrame, cfg: dict[str, Any], group: str | None = None
) -> float:
    labels = [str(x) for x in cfg["analysis"]["tercile_labels"]]
    group = group or str(cfg["analysis"]["primary_group"])
    col = f"g_{group}"
    top = df.loc[df["tier"].eq(labels[-1])]
    bottom = df.loc[df["tier"].eq(labels[0])]
    top_gap = float(top["gap"].sum())
    bottom_gap = float(bottom["gap"].sum())
    if not (top_gap > 0.0 and bottom_gap > 0.0):
        raise CriticError("non-positive gap sum in a tercile")
    return float(top[col].sum()) / top_gap - float(bottom[col].sum()) / bottom_gap


# --------------------------------------------------------------------------
# context
# --------------------------------------------------------------------------


class _Context:
    def __init__(
        self,
        cfg: dict[str, Any],
        run_dir: Path,
        panel_path: Path,
        raw_dir: Path,
    ) -> None:
        self.cfg = cfg
        self.run_dir = run_dir
        self.panel_path = panel_path
        self.raw_dir = raw_dir
        self.years = [int(y) for y in cfg["dataset"]["years"]]
        self.components = [str(c) for c in cfg["analysis"]["components"]]
        self.labels = [str(x) for x in cfg["analysis"]["tercile_labels"]]
        self.primary_group = str(cfg["analysis"]["primary_group"])

        self.validation = _read_json(run_dir / "validation.json")
        self.boot = _read_json(run_dir / "bootstrap.json")
        self.decomp = _ensure_group_cols(
            pd.read_csv(run_dir / "decomposition.csv"), cfg
        )
        self.shares = pd.read_csv(run_dir / "tercile_shares.csv")
        self.row_log = pd.read_csv(run_dir / "row_log.csv", keep_default_na=False)
        self.panel = pd.read_csv(panel_path)

        self.config_sha = str(cfg["_sha256"])
        self.panel_sha = _sha256_file(panel_path)

        self.raw_frames: dict[int, pd.DataFrame] = {}
        self.raw_inputs: list[dict[str, Any]] = []
        for spec in cfg["dataset"]["files"]:
            year = int(spec["year"])
            path = raw_dir / str(spec["file"])
            digest = _sha256_file(path)
            frame = pd.read_csv(path, encoding="utf-8-sig")
            self.raw_frames[year] = frame
            self.raw_inputs.append(
                {
                    "year": year,
                    "file": path.as_posix(),
                    "rows": int(len(frame)),
                    "sha256": digest,
                    "expected_sha256": str(spec["sha256"]).upper(),
                    "expected_rows": int(spec["rows"]),
                    "columns": list(frame.columns),
                }
            )

        # Benchmark membership is recomputed here, independently of analyse.py.
        size = int(cfg["analysis"]["benchmark_size"])
        ordered = self.panel.sort_values(
            ["year", "score", "country"],
            ascending=[True, False, True],
            kind="stable",
        )
        self.bench = ordered.groupby("year", sort=True).head(size)
        self.nonbench = self.panel.loc[~self.panel.index.isin(self.bench.index)].copy()


# --------------------------------------------------------------------------
# checks C1-C10
# --------------------------------------------------------------------------


def _check_c1(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    errors: list[str] = []
    for item in ctx.raw_inputs:
        if item["sha256"] != item["expected_sha256"]:
            errors.append(
                f"{Path(item['file']).name}: hash {item['sha256']} != "
                f"config {item['expected_sha256']}"
            )
        if item["rows"] != item["expected_rows"]:
            errors.append(
                f"{Path(item['file']).name}: {item['rows']} rows != "
                f"config {item['expected_rows']}"
            )

    for year in ctx.years:
        mapping = {str(k): str(v) for k, v in cfg["columns"][str(year)].items()}
        unused = [str(c) for c in cfg["unused_columns"].get(str(year), [])]
        expected_cols = set(mapping.values()) | set(unused)
        got_cols = set(ctx.raw_frames[year].columns)
        if got_cols != expected_cols:
            errors.append(
                f"{year}: columns differ; missing={sorted(expected_cols - got_cols)} "
                f"extra={sorted(got_cols - expected_cols)}"
            )

    total_raw = int(sum(item["rows"] for item in ctx.raw_inputs))
    if total_raw != int(cfg["expect"]["total_raw_rows"]):
        errors.append(f"{total_raw} raw rows != config {cfg['expect']['total_raw_rows']}")
    got_years = sorted(int(y) for y in ctx.panel["year"].unique())
    if got_years != ctx.years:
        errors.append(f"panel years {got_years} != config {ctx.years}")
    if len(ctx.panel) != int(cfg["expect"]["panel_rows"]):
        errors.append(f"panel has {len(ctx.panel)} rows != config {cfg['expect']['panel_rows']}")

    # Results files must carry the same config hash.
    for name, payload in (("validation.json", ctx.validation), ("bootstrap.json", ctx.boot)):
        got = str(payload.get("config", {}).get("sha256", ""))
        if got != ctx.config_sha:
            errors.append(f"{name}: config sha256 {got} != {ctx.config_sha}")

    # Rebuild the expected panel from raw, aliases and drops.
    expected_rows: list[pd.DataFrame] = []
    for year in ctx.years:
        mapping = {str(k): str(v) for k, v in cfg["columns"][str(year)].items()}
        raw = ctx.raw_frames[year]
        frame = pd.DataFrame(
            {
                "year": year,
                "country_raw": raw[mapping["country_raw"]].astype(str),
            }
        )
        for field in ["score", *ctx.components]:
            frame[field] = pd.to_numeric(raw[mapping[field]], errors="coerce")
        expected_rows.append(frame)
    expected = pd.concat(expected_rows, ignore_index=True)
    for spec in cfg.get("drops", []):
        mask = (
            expected["year"].eq(int(spec["year"]))
            & expected["country_raw"].eq(str(spec["country_raw"]))
        )
        hits = int(mask.sum())
        if hits != 1:
            errors.append(f"drop {spec.get('id', '?')}: {hits} raw rows, expected 1")
        expected = expected.loc[~mask].copy()
    expected["remainder"] = expected["score"] - expected[ctx.components].sum(axis=1)

    expected_keys = set(zip(expected["year"].astype(int), expected["country_raw"].astype(str)))
    panel_keys = set(zip(ctx.panel["year"].astype(int), ctx.panel["country_raw"].astype(str)))
    if expected_keys != panel_keys:
        missing = sorted(expected_keys - panel_keys)[:5]
        extra = sorted(panel_keys - expected_keys)[:5]
        errors.append(
            f"panel keys differ from expected raw keys; "
            f"missing={missing} extra={extra}"
        )

    merged = ctx.panel.merge(
        expected[["year", "country_raw", "score", *ctx.components, "remainder"]],
        on=["year", "country_raw"],
        how="inner",
        suffixes=("", "_expected"),
    )
    for field in ["score", *ctx.components, "remainder"]:
        left = pd.to_numeric(merged[field], errors="coerce")
        right = pd.to_numeric(merged[f"{field}_expected"], errors="coerce")
        mask = left.notna() & right.notna()
        if mask.any():
            worst = float((left[mask] - right[mask]).abs().max())
            if worst > 1e-12:
                errors.append(f"panel {field}: max |panel - raw| = {worst:.3e}")

    detail = (
        "raw hashes/schema/rows match config; panel rebuilt from raw, aliases "
        f"and drops; {len(ctx.panel)} panel rows"
    )
    if errors:
        detail = "; ".join(errors)
    return not errors, detail, {"errors": errors}


def _check_c2(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    dups = int(ctx.panel.duplicated(["year", "country"]).sum())
    detail = f"duplicate (year, country) keys: {dups}"
    return dups == 0, detail, {"duplicates": dups}


def _check_c3(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    aliases = {str(k): str(v) for k, v in cfg["aliases"].items()}
    canonical = {str(n) for n in cfg["canonical_names"]}
    errors: list[str] = []

    for year in ctx.years:
        mapping = {str(k): str(v) for k, v in cfg["columns"][str(year)].items()}
        names = set(ctx.raw_frames[year][mapping["country_raw"]].astype(str))
        unknown = sorted(names - set(aliases) - canonical)
        if unknown:
            errors.append(f"{year}: unknown raw names {unknown[:5]}")

    bad_panel = []
    for _, row in ctx.panel.iterrows():
        raw_name = str(row["country_raw"])
        expected = aliases.get(raw_name, raw_name)
        if str(row["country"]) != expected:
            bad_panel.append((raw_name, str(row["country"]), expected))
        if str(row["country"]) not in canonical:
            bad_panel.append((raw_name, str(row["country"]), "not canonical"))
    if bad_panel:
        errors.append(f"panel country mapping errors: {bad_panel[:5]}")

    detail = (
        f"{len(set(ctx.panel['country']))} canonical names; "
        "every raw name is aliased or canonical"
    )
    if errors:
        detail = "; ".join(errors)
    return not errors, detail, {"errors": errors}


def _check_c4(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cols = [str(c) for c in ctx.cfg["analysis"]["analysis_columns"]]
    missing = {c: int(ctx.panel[c].isna().sum()) for c in cols}
    total = int(sum(missing.values()))
    detail = (
        "no missing analysis values"
        if total == 0
        else "missing analysis values: "
        + ", ".join(f"{c}={n}" for c, n in missing.items() if n)
    )
    return total == 0, detail, {"missing": missing}


def _check_c5(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    years = [
        y
        for y in ctx.years
        if "residual_published" in cfg["columns"][str(y)]
    ]
    if not years:
        return True, "published residual is not configured; not applicable", {"years": []}

    sub = ctx.panel.loc[ctx.panel["year"].isin(years)].copy()
    if sub["residual_published"].isna().any():
        bad = int(sub["residual_published"].isna().sum())
        return False, f"{bad} missing published-residual values", {"years": years}

    diff = (
        sub["score"]
        - sub[ctx.components].sum(axis=1)
        - sub["residual_published"]
    ).abs()
    by_year = {
        int(year): float(value)
        for year, value in diff.groupby(sub["year"]).max().items()
    }
    tol = float(cfg["analysis"]["residual_tolerance"])
    ok = all(value <= tol for value in by_year.values())
    detail = (
        "max |score - sum(six) - residual_published|: "
        + ", ".join(f"{y} {v:.5f}" for y, v in by_year.items())
        + f" (tolerance {tol})"
    )
    return ok, detail, {"by_year": by_year, "tolerance": tol}


def _check_c6(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    size = int(cfg["analysis"]["benchmark_size"])
    n_years = len(ctx.years)
    errors: list[str] = []

    if len(ctx.bench) != size * n_years:
        errors.append(f"{len(ctx.bench)} benchmark rows, expected {size * n_years}")
    counts = ctx.bench.groupby("year").size().to_dict()
    if any(int(counts.get(y, 0)) != size for y in ctx.years):
        errors.append(f"benchmark rows per year: {counts}")

    bench_keys = set(zip(ctx.bench["year"].astype(int), ctx.bench["country"].astype(str)))
    panel_keys = set(zip(ctx.panel["year"].astype(int), ctx.panel["country"].astype(str)))
    decomp_keys = set(
        zip(ctx.decomp["year"].astype(int), ctx.decomp["country"].astype(str))
    )
    nonbench_keys = panel_keys - bench_keys

    if bench_keys & decomp_keys:
        errors.append(
            f"{len(bench_keys & decomp_keys)} benchmark row(s) in decomposition"
        )
    if decomp_keys != nonbench_keys:
        missing = sorted(nonbench_keys - decomp_keys)[:5]
        extra = sorted(decomp_keys - nonbench_keys)[:5]
        errors.append(f"decomposition keys differ; missing={missing} extra={extra}")

    means = ctx.bench.groupby("year")[["score", *ctx.components, "remainder"]].mean()
    merged = ctx.decomp.merge(
        ctx.panel[["year", "country", "score", *ctx.components, "remainder"]],
        on=["year", "country"],
        how="left",
        suffixes=("", "_panel"),
    )
    if merged["score_panel"].isna().any():
        errors.append("decomposition contains keys absent from the panel")

    for year, group in merged.groupby("year"):
        expected_score = float(means.loc[int(year), "score"])
        worst = float((group["benchmark_score"] - expected_score).abs().max())
        if worst > 1e-9:
            errors.append(f"{year}: benchmark score mean off by {worst:.3e}")

    for field in ["score", *ctx.components, "remainder"]:
        expected = means.loc[merged["year"].astype(int), field].to_numpy()
        actual = pd.to_numeric(merged[field], errors="coerce").to_numpy()
        gap_col = "gap" if field == "score" else f"g_{field}"
        if gap_col == "g_remainder":
            gap_col = f"g_{_remainder_group(cfg)}"
        calc = expected - actual
        mask = np.isfinite(calc) & pd.to_numeric(merged[gap_col], errors="coerce").notna().to_numpy()
        if mask.any():
            worst = float(np.max(np.abs(calc[mask] - merged[gap_col].to_numpy()[mask])))
            if worst > 1e-9:
                errors.append(f"{gap_col}: max |recomputed - file| = {worst:.3e}")

    if pd.to_numeric(merged["gap"], errors="coerce").le(0).any():
        errors.append("non-positive gap in decomposition")

    detail = (
        f"{len(ctx.bench)} benchmark rows ({size}/year); benchmark and "
        f"decomposition disjoint; {len(ctx.decomp)} non-benchmark rows"
    )
    if errors:
        detail = "; ".join(errors)
    return not errors, detail, {"errors": errors}


def _check_c7(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    tercile_col = str(cfg["analysis"]["tercile_variable"])
    labels = ctx.labels
    errors: list[str] = []

    if tercile_col not in ctx.nonbench.columns:
        return False, f"tier variable {tercile_col!r} missing from panel", {}

    ordered = ctx.nonbench.sort_values(
        ["year", tercile_col, "country"], kind="stable"
    ).reset_index(drop=True)
    pos = ordered.groupby("year").cumcount().to_numpy()
    n = ordered.groupby("year")[tercile_col].transform("size").to_numpy()
    k1 = np.floor(n / 3.0 + 0.5).astype(np.int64)
    k2 = np.floor(2.0 * n / 3.0 + 0.5).astype(np.int64)
    code = np.where(pos < k1, 0, np.where(pos < k2, 1, 2))
    ordered["tier_expected"] = [labels[int(c)] for c in code]

    merged = ctx.decomp.merge(
        ordered[["year", "country", "tier_expected"]],
        on=["year", "country"],
        how="left",
    )
    if merged["tier_expected"].isna().any():
        errors.append("decomposition contains rows with no recomputed tier")
    wrong = merged.loc[
        merged["tier_expected"].notna() & merged["tier"].ne(merged["tier_expected"])
    ]
    if len(wrong):
        sample = wrong[["year", "country", "tier", "tier_expected"]].head(5).to_dict("records")
        errors.append(f"{len(wrong)} tier label(s) differ from recomputation: {sample}")

    counts_by_year: dict[int, dict[str, int]] = {}
    for year, group in ordered.groupby("year", sort=True):
        counts = {label: int((group["tier_expected"] == label).sum()) for label in labels}
        counts_by_year[int(year)] = counts
        if len(counts) != 3 or min(counts.values()) <= 0:
            errors.append(f"{year}: tercile sizes {counts}")
        if int(group["tier_expected"].nunique()) != 3:
            errors.append(f"{year}: {group['tier_expected'].nunique()} unique terciles")

    boot_sizes = {
        int(entry["year"]): entry["sizes"]
        for entry in ctx.boot.get("terciles", {}).get("per_year", [])
    }
    for year, counts in counts_by_year.items():
        got = boot_sizes.get(year)
        if got is None:
            errors.append(f"{year}: bootstrap.json has no tercile sizes")
        elif any(int(got.get(label, -1)) != counts[label] for label in labels):
            errors.append(f"{year}: bootstrap sizes {got} != recomputed {counts}")

    detail = (
        f"three non-empty terciles per year; {len(ctx.decomp)} rows assigned "
        "exactly once by the half-up positional rule"
    )
    if errors:
        detail = "; ".join(errors)
    return not errors, detail, {"sizes": counts_by_year, "errors": errors}


def _check_c8(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    tercile_col = str(cfg["analysis"]["tercile_variable"])
    groups = [str(g) for g in cfg["analysis"]["groups"]]
    identity_tol = float(cfg["analysis"]["identity_tolerance"])
    errors: list[str] = []
    decomp = ctx.decomp
    shares = ctx.shares

    required = ["year", "country", "tier", "gap", *[f"g_{g}" for g in groups]]
    missing = [c for c in required if c not in decomp.columns]
    if missing:
        return False, f"decomposition missing columns: {missing}", {}

    identity = float(
        (decomp["gap"] - decomp[[f"g_{g}" for g in groups]].sum(axis=1)).abs().max()
    )
    if identity > identity_tol:
        errors.append(f"gap identity max error {identity:.3e} > {identity_tol}")
    if decomp["gap"].le(0).any():
        errors.append("non-positive gap in decomposition")

    share_cols = [f"s_{g}" for g in groups] + [f"mr_{g}" for g in groups]
    tier_share_cols = [f"s_{tercile_col}", f"mr_{tercile_col}"]
    missing_share = [
        c for c in ["scope", "year", "tercile", "n_rows", "sum_gap", *share_cols, *tier_share_cols]
        if c not in shares.columns
    ]
    if missing_share:
        return False, f"tercile_shares missing columns: {missing_share}", {}

    def recompute(sub: pd.DataFrame, tier: str) -> dict[str, Any]:
        part = sub.loc[sub["tier"].eq(tier)]
        gap_sum = float(part["gap"].sum())
        if gap_sum <= 0.0:
            raise CriticError(f"non-positive gap sum for tier {tier!r}")
        row: dict[str, Any] = {
            "n_rows": int(len(part)),
            "sum_gap": gap_sum,
        }
        for group in groups:
            row[f"s_{group}"] = float(part[f"g_{group}"].sum()) / gap_sum
            row[f"mr_{group}"] = float((part[f"g_{group}"] / part["gap"]).mean())
        row[f"s_{tercile_col}"] = float(part[f"g_{tercile_col}"].sum()) / gap_sum
        row[f"mr_{tercile_col}"] = float((part[f"g_{tercile_col}"] / part["gap"]).mean())
        return row

    for _, row in shares.iterrows():
        try:
            mask = _scope_mask(decomp, str(row["scope"]), row["year"], cfg)
        except Exception as exc:
            errors.append(f"scope {row['scope']!r}: {exc}")
            continue
        sub = decomp.loc[mask]
        try:
            expected = recompute(sub, str(row["tercile"]))
        except Exception as exc:
            errors.append(f"{row['scope']}/{row['tercile']}: {exc}")
            continue
        if int(row["n_rows"]) != expected["n_rows"]:
            errors.append(
                f"{row['scope']}/{row['tercile']}: n_rows {row['n_rows']} != "
                f"{expected['n_rows']}"
            )
        for key, value in expected.items():
            if key == "n_rows":
                continue
            if not _close(float(row[key]), float(value), 1e-9):
                errors.append(
                    f"{row['scope']}/{row['tercile']}: {key} {row[key]} != {value}"
                )

    for _, row in shares.iterrows():
        p_sum = sum(float(row[f"s_{g}"]) for g in groups)
        r_sum = sum(float(row[f"mr_{g}"]) for g in groups)
        if abs(p_sum - 1.0) > 1e-9:
            errors.append(f"{row['scope']}/{row['tercile']}: s_* sum {p_sum}")
        if abs(r_sum - 1.0) > 1e-9:
            errors.append(f"{row['scope']}/{row['tercile']}: mr_* sum {r_sum}")

    scopes = set(str(s) for s in shares["scope"])
    if "pooled" not in scopes:
        errors.append("tercile_shares has no pooled rows")
    if "year" not in scopes:
        errors.append("tercile_shares has no per-year rows")
    for year in ctx.years:
        if not ((shares["scope"].eq("year")) & (shares["year"].astype(float).eq(year))).any():
            errors.append(f"tercile_shares has no rows for {year}")
    for label in _sensitivity_labels(cfg):
        if label not in scopes:
            errors.append(f"tercile_shares has no {label!r} sensitivity rows")

    detail = (
        f"{len(shares)} share rows recomputed from decomposition; group shares "
        f"sum to 1; gap identity {identity:.2e}"
    )
    if errors:
        detail = "; ".join(errors[:12])
    return not errors, detail, {"errors": errors}


def _check_c9(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    boot = ctx.boot
    bcfg = cfg["analysis"]["bootstrap"]
    errors: list[str] = []
    labels = ctx.labels
    primary = ctx.primary_group
    direction = str(cfg["analysis"]["decision"]["direction"]).lower()
    min_years = int(cfg["analysis"]["decision"]["min_matching_years"])

    if int(boot.get("bootstrap", {}).get("seed", -1)) != int(bcfg["seed"]):
        errors.append(f"bootstrap seed {boot.get('bootstrap', {}).get('seed')} != {bcfg['seed']}")
    if int(boot.get("bootstrap", {}).get("reps", -1)) != int(bcfg["reps"]):
        errors.append(f"bootstrap reps {boot.get('bootstrap', {}).get('reps')} != {bcfg['reps']}")
    if str(boot.get("bootstrap", {}).get("rng", "")) != str(bcfg["rng"]):
        errors.append(f"bootstrap rng {boot.get('bootstrap', {}).get('rng')} != {bcfg['rng']}")
    if not _close(boot.get("bootstrap", {}).get("ci", -1), float(bcfg["ci"]), 1e-12):
        errors.append(f"bootstrap ci {boot.get('bootstrap', {}).get('ci')} != {bcfg['ci']}")
    if int(boot.get("bootstrap", {}).get("empty_tier_replicates", -1)) != 0:
        errors.append("pooled bootstrap has empty-tier replicates")
    if not bool(boot.get("checks", {}).get("no_empty_tier_replicates", False)):
        errors.append("bootstrap checks.no_empty_tier_replicates is not true")

    try:
        pooled = _delta_material(ctx.decomp, cfg, primary)
        got = float(boot["delta_material"]["pooled"]["estimate"])
        if not _close(pooled, got, 1e-9):
            errors.append(f"pooled Delta {got} != recomputed {pooled}")
    except Exception as exc:
        errors.append(f"pooled Delta: {exc}")
        pooled = float("nan")

    by_year: dict[int, float] = {}
    for year in ctx.years:
        try:
            value = _delta_material(ctx.decomp.loc[ctx.decomp["year"].eq(year)], cfg, primary)
            got = float(boot["delta_material"]["by_year"][str(year)]["estimate"])
            if not _close(value, got, 1e-9):
                errors.append(f"{year} Delta {got} != recomputed {value}")
            by_year[year] = value
        except Exception as exc:
            errors.append(f"{year} Delta: {exc}")

    for scope, block in boot.get("sensitivity", {}).items():
        got = block.get("estimate")
        if got is None:  # e.g. recomputed-terciles interval has no point estimate
            continue
        try:
            mask = _scope_mask(ctx.decomp, scope, None, cfg)
            value = _delta_material(ctx.decomp.loc[mask], cfg, primary)
            if not _close(value, float(got), 1e-9):
                errors.append(f"{scope} Delta {got} != recomputed {value}")
        except Exception as exc:
            errors.append(f"{scope} Delta: {exc}")

    stored_scopes = set(str(key) for key in boot.get("sensitivity", {}))
    expected_scopes = set(_sensitivity_labels(cfg)) | {"recomputed_terciles"}
    if stored_scopes != expected_scopes:
        errors.append(
            f"bootstrap sensitivity keys {sorted(stored_scopes)} != "
            f"configured {sorted(expected_scopes)}"
        )

    # CI ordering and finiteness for every stored interval.
    def check_interval(name: str, block: dict[str, Any]) -> None:
        if not isinstance(block, dict):
            errors.append(f"{name}: missing interval")
            return
        low = block.get("ci_low")
        high = block.get("ci_high")
        if not (_finite(low) and _finite(high)):
            errors.append(f"{name}: non-finite CI")
            return
        if float(low) > float(high):
            errors.append(f"{name}: ci_low {low} > ci_high {high}")
        estimate = block.get("estimate")
        if estimate is not None:
            if not _finite(estimate):
                errors.append(f"{name}: non-finite estimate")
            elif not (float(low) <= float(estimate) <= float(high)):
                errors.append(f"{name}: estimate {estimate} outside CI [{low}, {high}]")

    check_interval("pooled", boot.get("delta_material", {}).get("pooled", {}))
    for year in ctx.years:
        check_interval(f"{year}", boot.get("delta_material", {}).get("by_year", {}).get(str(year), {}))
    for scope, block in boot.get("sensitivity", {}).items():
        check_interval(f"sensitivity/{scope}", block)

    # Recompute D1 and D2 from the results, never trusting the stored flags.
    d1 = boot.get("decision", {}).get("d1", {})
    d2 = boot.get("decision", {}).get("d2", {})
    try:
        pooled_ci_high = float(boot["delta_material"]["pooled"]["ci_high"])
        d1_ok = pooled_ci_high < 0.0 if direction == "negative" else pooled_ci_high > 0.0
        if bool(d1.get("ok")) != bool(d1_ok):
            errors.append(f"D1 stored {d1.get('ok')} != recomputed {d1_ok}")
        if "upper_bound" in d1 and not _close(d1["upper_bound"], pooled_ci_high, 1e-12):
            errors.append("D1 upper_bound differs from pooled ci_high")
        if "estimate" in d1 and not _close(d1["estimate"], pooled, 1e-9):
            errors.append("D1 estimate differs from pooled estimate")
    except Exception as exc:
        errors.append(f"D1 recomputation: {exc}")
        d1_ok = False

    matching = [
        year
        for year, value in by_year.items()
        if (value < 0.0 if direction == "negative" else value > 0.0)
    ]
    d2_ok = len(matching) >= min_years
    if bool(d2.get("ok")) != bool(d2_ok):
        errors.append(f"D2 stored {d2.get('ok')} != recomputed {d2_ok}")
    if int(d2.get("n_years", -1)) != len(ctx.years):
        errors.append(f"D2 n_years {d2.get('n_years')} != {len(ctx.years)}")
    stored_matching = set(int(y) for y in d2.get("years_negative", []))
    # The stored key is still ``years_negative`` (schema compatibility); it
    # means the years whose estimate matches the configured direction.
    if stored_matching != set(matching):
        errors.append(f"D2 matching years {sorted(stored_matching)} != {sorted(matching)}")
    flipped = set(ctx.years) - set(matching)
    if set(int(y) for y in d2.get("flips", [])) != flipped:
        errors.append(f"D2 flips {sorted(d2.get('flips', []))} != {sorted(flipped)}")

    try:
        if int(boot["rows"]["panel"]) != len(ctx.panel):
            errors.append("bootstrap rows.panel differs from panel")
        if int(boot["rows"]["benchmark"]) != len(ctx.bench):
            errors.append("bootstrap rows.benchmark differs from recomputed benchmark")
        if int(boot["rows"]["nonbenchmark"]) != len(ctx.decomp):
            errors.append("bootstrap rows.nonbenchmark differs from decomposition")
        if str(boot["panel"]["sha256"]) != ctx.panel_sha:
            errors.append("bootstrap panel sha256 differs from panel.csv")
    except Exception as exc:
        errors.append(f"bootstrap row/hash cross-check: {exc}")

    detail = (
        f"seed {bcfg['seed']}, {bcfg['reps']} reps, {bcfg['rng']}, "
        f"no empty-tier replicates; D1={d1_ok}, D2={d2_ok} "
        f"({len(matching)}/{len(ctx.years)} matching {direction})"
    )
    if errors:
        detail = "; ".join(errors[:12])
    return not errors, detail, {"d1": d1_ok, "d2": d2_ok, "matching_years": matching, "errors": errors}


def _check_c10_rowlog(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    """Phase-1 part of C10: the row log only (causal scan is phase 2)."""
    cfg = ctx.cfg
    log = ctx.row_log
    errors: list[str] = []

    def number(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    reads = log.loc[log["step"].astype(str).eq("read")]
    read_total = sum(int(number(v) or 0) for v in reads["n_after"])
    read_years = set(int(float(v)) for v in reads["year"] if str(v).strip() != "")
    if read_total != int(cfg["expect"]["total_raw_rows"]):
        errors.append(f"row log reads {read_total} != {cfg['expect']['total_raw_rows']}")
    if read_years != set(ctx.years):
        errors.append(f"row log read years {sorted(read_years)} != {ctx.years}")

    drops = log.loc[log["step"].astype(str).eq("drop")]
    if len(drops) != len(cfg.get("drops", [])):
        errors.append(f"row log has {len(drops)} drop rows, config has {len(cfg.get('drops', []))}")
    for spec in cfg.get("drops", []):
        year = int(spec["year"])
        candidates = drops.loc[drops["year"].map(lambda v: number(v) == year)]
        if len(candidates) != 1:
            errors.append(f"drop {spec.get('id', '?')}: {len(candidates)} row-log rows")
            continue
        row = candidates.iloc[0]
        before = number(row["n_before"])
        after = number(row["n_after"])
        removed = number(row["n_removed"])
        if before != int(spec["expect_before"]) or after != int(spec["expect_after"]):
            errors.append(f"drop {spec.get('id', '?')}: {before}->{after} unexpected")
        if removed != 1:
            errors.append(f"drop {spec.get('id', '?')}: n_removed {removed} != 1")
        if not str(row["reason"]).strip():
            errors.append(f"drop {spec.get('id', '?')}: empty reason")

    bench = log.loc[log["step"].astype(str).eq("benchmark")]
    bench_removed = int(cfg["analysis"]["benchmark_size"]) * len(ctx.years)
    if len(bench) != 1:
        errors.append(f"row log has {len(bench)} benchmark rows")
    else:
        row = bench.iloc[0]
        if number(row["n_before"]) != int(cfg["expect"]["panel_rows"]):
            errors.append("benchmark row n_before differs from panel_rows")
        if number(row["n_after"]) != int(cfg["expect"]["panel_rows"]) - bench_removed:
            errors.append("benchmark row n_after unexpected")
        if number(row["n_removed"]) != bench_removed:
            errors.append("benchmark row n_removed unexpected")
        if not str(row["reason"]).strip():
            errors.append("benchmark row has empty reason")

    tercile = log.loc[log["step"].astype(str).eq("tercile")]
    nonbench_rows = len(ctx.decomp)
    if len(tercile) != 1:
        errors.append(f"row log has {len(tercile)} tercile rows")
    else:
        row = tercile.iloc[0]
        if number(row["n_before"]) != nonbench_rows or number(row["n_after"]) != nonbench_rows:
            errors.append("tercile row counts differ from decomposition")
        if number(row["n_removed"]) != 0:
            errors.append("tercile row n_removed != 0")
        if not str(row["reason"]).strip():
            errors.append("tercile row has empty reason")

    drop_removed = sum(int(number(v) or 0) for v in drops["n_removed"])
    if read_total - drop_removed != int(cfg["expect"]["panel_rows"]):
        errors.append("row log chain: read - drops != panel_rows")
    if int(cfg["expect"]["panel_rows"]) - bench_removed != nonbench_rows:
        errors.append("row log chain: panel - benchmark != decomposition rows")

    detail = (
        f"row log complete ({read_total} read -> {drop_removed} dropped -> "
        f"{nonbench_rows} non-benchmark); causal scan deferred to phase 2"
    )
    if errors:
        detail = "; ".join(errors)
    return not errors, detail, {"errors": errors, "causal_status": "deferred"}


def _check_c10(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    """Backward-compatible C10: row log plus any on-disk report.md scan."""
    ok, detail, evidence = _check_c10_rowlog(ctx)
    hits: list[str] = []
    report_path = ctx.run_dir / "report.md"
    if report_path.is_file():
        hits = _causal_hits(report_path.read_text(encoding="utf-8"), ctx.cfg)
        detail = detail.replace("; causal scan deferred to phase 2", "")
        detail += "; causal scan clean" if not hits else f"; causal wording: {hits}"
        evidence = {**evidence, "causal_hits": hits, "causal_status": "scanned"}
        ok = bool(ok and not hits)
    return ok, detail, evidence


# --------------------------------------------------------------------------
# extra checks A1-A2
# --------------------------------------------------------------------------

CAUSAL_TERMS = (
    "cause",
    "causes",
    "caused",
    "causing",
    "causal",
    "effect of",
    "affects",
    "impact of",
    "impacts",
    "drives",
    "driven by",
    "leads to",
    "lead to",
    "because of",
    "due to",
    "determines",
    "determined by",
    "explains",
    "mechanism",
    "increases",
    "decreases",
    "reduces",
    "improves",
    "worsens",
)


def _causal_hits(text: str, cfg: dict[str, Any]) -> list[str]:
    """Return causal-claim terms, allowing the accounting disclaimer and names."""
    lowered = text.lower()
    disclaimer = "this is an accounting decomposition, not a causal analysis."
    lowered = lowered.replace(disclaimer, " ")
    names = set(str(g).lower() for g in cfg["analysis"]["groups"])
    names |= set(str(c).lower() for c in cfg["analysis"]["components"])
    names |= {"remainder", _remainder_group(cfg).lower()}
    for name in sorted(names, key=len, reverse=True):
        lowered = lowered.replace(name, " ")
    hits = []
    for term in CAUSAL_TERMS:
        if re.search(r"\b" + re.escape(term) + r"\b", lowered):
            hits.append(term)
    return hits


def _check_a1(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    cfg = ctx.cfg
    low_bound = float(cfg["analysis"]["critic"]["range_min"])
    high_bound = float(cfg["analysis"]["critic"]["range_max"])
    errors: list[str] = []
    blocks: list[tuple[str, dict[str, Any]]] = []

    pooled = ctx.boot.get("delta_material", {}).get("pooled", {})
    blocks.append(("pooled", pooled))
    for year in ctx.years:
        blocks.append(
            (str(year), ctx.boot.get("delta_material", {}).get("by_year", {}).get(str(year), {}))
        )
    for scope, block in ctx.boot.get("sensitivity", {}).items():
        blocks.append((f"sensitivity/{scope}", block))

    for name, block in blocks:
        if not isinstance(block, dict):
            errors.append(f"{name}: missing block")
            continue
        values = []
        for key in ("estimate", "ci_low", "ci_high"):
            value = block.get(key)
            if value is None:
                continue
            if not _finite(value):
                errors.append(f"{name}.{key}: non-finite")
            else:
                values.append((key, float(value)))
        for key, value in values:
            if not (low_bound <= value <= high_bound):
                errors.append(
                    f"{name}.{key}={value} outside [{low_bound}, {high_bound}]"
                )
        if "ci_low" in block and "ci_high" in block and _finite(block["ci_low"]) and _finite(block["ci_high"]):
            if float(block["ci_low"]) > float(block["ci_high"]):
                errors.append(f"{name}: ci_low > ci_high")
            estimate = block.get("estimate")
            if estimate is not None and _finite(estimate):
                if not (float(block["ci_low"]) <= float(estimate) <= float(block["ci_high"])):
                    errors.append(f"{name}: estimate outside CI")

    detail = f"all Delta estimates and CI ends in [{low_bound}, {high_bound}]"
    if errors:
        detail = "; ".join(errors[:12])
    return not errors, detail, {"errors": errors}


def placebo_check(
    decomp: pd.DataFrame,
    cfg: dict[str, Any],
    *,
    seed: int | None = None,
    reps: int | None = None,
    tolerance: float | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Shuffle tier labels within year and check the placebo Delta is null.

    Exposed for tests.  The real A2 check calls this with the config values.
    """
    labels = [str(x) for x in cfg["analysis"]["tercile_labels"]]
    primary = str(cfg["analysis"]["primary_group"])
    critic_cfg = cfg["analysis"].get("critic", {})
    seed = int(seed if seed is not None else critic_cfg["placebo_seed"])
    reps = int(reps if reps is not None else critic_cfg["placebo_reps"])
    tolerance = float(
        tolerance if tolerance is not None else critic_cfg["placebo_tolerance"]
    )
    ci = float(cfg["analysis"]["bootstrap"]["ci"])

    work = _ensure_group_cols(decomp, cfg)
    rng = np.random.Generator(np.random.PCG64(seed))
    shuffled = pd.Series(index=work.index, dtype=object)
    sizes_ok = True
    for year, idx in work.groupby("year").groups.items():
        original = work.loc[idx, "tier"].astype(str).to_numpy()
        permuted = rng.permutation(original)
        shuffled.loc[idx] = permuted
        if sorted(original.tolist()) != sorted(permuted.tolist()):
            sizes_ok = False
    work["placebo_tier"] = shuffled

    if set(work["placebo_tier"].dropna()) - set(labels):
        return False, "placebo shuffle produced an unknown label", {"sizes_ok": sizes_ok}

    def point(df: pd.DataFrame) -> float:
        top = df.loc[df["placebo_tier"].eq(labels[-1])]
        bottom = df.loc[df["placebo_tier"].eq(labels[0])]
        top_gap = float(top["gap"].sum())
        bottom_gap = float(bottom["gap"].sum())
        if not (top_gap > 0.0 and bottom_gap > 0.0):
            raise CriticError("empty or non-positive placebo tercile")
        col = f"g_{primary}"
        return float(top[col].sum()) / top_gap - float(bottom[col].sum()) / bottom_gap

    try:
        placebo_delta = point(work)
    except Exception as exc:
        return False, f"placebo point estimate: {exc}", {"sizes_ok": sizes_ok}

    countries = np.sort(work["country"].astype(str).unique())
    codes = pd.Categorical(work["country"].astype(str), categories=countries).codes
    n_countries = int(len(countries))
    tier_codes = pd.Categorical(
        work["placebo_tier"], categories=labels
    ).codes.astype(np.int64)
    n_tiers = len(labels)
    group_sums = np.zeros((n_countries, n_tiers), dtype=np.float64)
    gap_sums = np.zeros((n_countries, n_tiers), dtype=np.float64)
    np.add.at(group_sums, (codes, tier_codes), work[f"g_{primary}"].to_numpy(dtype=float))
    np.add.at(gap_sums, (codes, tier_codes), work["gap"].to_numpy(dtype=float))

    p = np.full(n_countries, 1.0 / n_countries, dtype=np.float64)
    counts = rng.multinomial(n_countries, p, size=reps)
    sums = np.einsum("rc,ct->rt", counts, group_sums, optimize=True)
    gaps = counts @ gap_sums
    empty = int((gaps[:, 0] <= 0.0).sum() + (gaps[:, -1] <= 0.0).sum())
    with np.errstate(divide="ignore", invalid="ignore"):
        delta = sums[:, -1] / gaps[:, -1] - sums[:, 0] / gaps[:, 0]
    alpha = (1.0 - ci) / 2.0
    low, high = np.quantile(delta[np.isfinite(delta)], [alpha, 1.0 - alpha])

    point_ok = abs(placebo_delta) <= tolerance
    ci_ok = float(low) <= 0.0 <= float(high)
    ok = bool(sizes_ok and point_ok and ci_ok and empty == 0)
    detail = (
        f"placebo Delta {placebo_delta:+.6f} (tolerance {tolerance}), "
        f"95% CI [{low:+.6f}, {high:+.6f}], empty replicates {empty}, "
        f"tier sizes preserved={sizes_ok}"
    )
    if not ok:
        detail = "placebo failed: " + detail
    return ok, detail, {
        "placebo_delta": float(placebo_delta),
        "ci_low": float(low),
        "ci_high": float(high),
        "empty_replicates": empty,
        "sizes_ok": sizes_ok,
        "tolerance": tolerance,
    }


def _check_a2(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    return placebo_check(ctx.decomp, ctx.cfg)


# A4: independent re-bootstrap of the stored fixed tiers.  The seed lives in
# the config (``analysis.critic.rebootstrap_seed``); the replicate count and
# tolerance are fixed here so they cannot drift with a config edit.
REBOOTSTRAP_REPS = 2000
REBOOTSTRAP_TOLERANCE = 0.02


def rebootstrap_check(
    decomp: pd.DataFrame,
    boot: dict[str, Any],
    cfg: dict[str, Any],
    *,
    seed: int | None = None,
    reps: int | None = None,
    tolerance: float | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Country-cluster re-bootstrap of the stored fixed tiers with a new seed.

    Uses the same estimator (ratio of sums) and percentile CI as the analysis
    stage, but a different PCG64 seed and 2,000 replicates.  Pass iff both
    stored pooled CI endpoints are within 0.02 of the re-bootstrapped ones and
    no replicate has an empty bottom or top tier.
    Exposed for tests; the real A4 check calls this with the config values.
    """
    labels = [str(x) for x in cfg["analysis"]["tercile_labels"]]
    primary = str(cfg["analysis"]["primary_group"])
    critic_cfg = cfg["analysis"].get("critic", {})
    seed = int(seed if seed is not None else critic_cfg["rebootstrap_seed"])
    reps = int(reps if reps is not None else REBOOTSTRAP_REPS)
    tolerance = float(
        tolerance if tolerance is not None else REBOOTSTRAP_TOLERANCE
    )
    ci = float(cfg["analysis"]["bootstrap"]["ci"])

    try:
        stored = boot["delta_material"]["pooled"]
        stored_low = float(stored["ci_low"])
        stored_high = float(stored["ci_high"])
    except (KeyError, TypeError, ValueError) as exc:
        return False, f"stored pooled CI unavailable: {exc}", {}

    work = _ensure_group_cols(decomp, cfg)
    if "tier" not in work.columns:
        return False, "decomposition has no tier column", {}
    tier_codes = pd.Categorical(
        work["tier"].astype(str), categories=labels
    ).codes.astype(np.int64)
    if (tier_codes < 0).any():
        return False, "decomposition has a tier label outside the config labels", {}

    countries = np.sort(work["country"].astype(str).unique())
    codes = pd.Categorical(
        work["country"].astype(str), categories=countries
    ).codes.astype(np.int64)
    n_countries = int(len(countries))
    n_tiers = len(labels)

    group_sums = np.zeros((n_countries, n_tiers), dtype=np.float64)
    gap_sums = np.zeros((n_countries, n_tiers), dtype=np.float64)
    np.add.at(
        group_sums,
        (codes, tier_codes),
        work[f"g_{primary}"].to_numpy(dtype=float),
    )
    np.add.at(gap_sums, (codes, tier_codes), work["gap"].to_numpy(dtype=float))

    rng = np.random.Generator(np.random.PCG64(seed))
    p = np.full(n_countries, 1.0 / n_countries, dtype=np.float64)
    counts = rng.multinomial(n_countries, p, size=reps)
    sums = counts @ group_sums
    gaps = counts @ gap_sums
    empty = int((gaps[:, 0] <= 0.0).sum() + (gaps[:, -1] <= 0.0).sum())
    with np.errstate(divide="ignore", invalid="ignore"):
        delta = sums[:, -1] / gaps[:, -1] - sums[:, 0] / gaps[:, 0]
    finite = delta[np.isfinite(delta)]
    if finite.size == 0:
        return (
            False,
            "re-bootstrap produced no finite replicates",
            {"empty_replicates": empty},
        )
    alpha = (1.0 - ci) / 2.0
    low, high = np.quantile(finite, [alpha, 1.0 - alpha])

    diff_low = float(low) - stored_low
    diff_high = float(high) - stored_high
    ok = (
        abs(diff_low) <= tolerance
        and abs(diff_high) <= tolerance
        and empty == 0
    )
    detail = (
        f"seed {seed}, {reps} reps, 95% CI [{low:+.6f}, {high:+.6f}] vs stored "
        f"[{stored_low:+.6f}, {stored_high:+.6f}]; diffs "
        f"{diff_low:+.6f}/{diff_high:+.6f} (tolerance {tolerance}); "
        f"empty replicates {empty}"
    )
    if not ok:
        detail = "re-bootstrap failed: " + detail
    return ok, detail, {
        "seed": seed,
        "reps": reps,
        "ci": ci,
        "ci_low": float(low),
        "ci_high": float(high),
        "stored_ci_low": stored_low,
        "stored_ci_high": stored_high,
        "diff_low": diff_low,
        "diff_high": diff_high,
        "tolerance": tolerance,
        "empty_replicates": empty,
        "finite_replicates": int(finite.size),
    }


def _check_a4(ctx: _Context) -> tuple[bool, str, dict[str, Any]]:
    return rebootstrap_check(ctx.decomp, ctx.boot, ctx.cfg)


# --------------------------------------------------------------------------
# A3: report traceability (independent of report.py)
# --------------------------------------------------------------------------

LEDGER_FILES = frozenset(
    {
        "validation.json",
        "decomposition.csv",
        "tercile_shares.csv",
        "bootstrap.json",
        "row_log.csv",
    }
)

# A number token may be followed by sentence punctuation, but not by a word
# character or another decimal part (so "0.9876." is one token, not none).
_NUMERIC_TOKEN = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?!\w|\.\d)")


def _resolve_json_path(payload: Any, dotted: str) -> Any:
    current = payload
    for part in str(dotted).split("."):
        if isinstance(current, dict):
            if part not in current:
                raise CriticError(f"JSON path {dotted!r}: key {part!r} missing")
            current = current[part]
        elif isinstance(current, list):
            try:
                index = int(part)
            except ValueError as exc:
                raise CriticError(f"JSON path {dotted!r}: {part!r} is not an index") from exc
            if not (0 <= index < len(current)):
                raise CriticError(f"JSON path {dotted!r}: index {index} out of range")
            current = current[index]
        else:
            raise CriticError(
                f"JSON path {dotted!r}: cannot descend into {type(current).__name__}"
            )
    return current


def _csv_match(value: Any, wanted: Any) -> bool:
    try:
        return float(value) == float(wanted)
    except (TypeError, ValueError):
        return str(value).strip() == str(wanted).strip()


def _resolve_csv_row(path: Path, selector: dict[str, Any]) -> float:
    where = selector.get("where")
    column = selector.get("column")
    if not isinstance(where, dict) or not where:
        raise CriticError("CSV selector needs a non-empty 'where' object")
    if not column:
        raise CriticError("CSV selector needs a 'column'")
    frame = pd.read_csv(path, keep_default_na=False)
    mask = pd.Series(True, index=frame.index)
    for key, wanted in where.items():
        if key not in frame.columns:
            raise CriticError(f"CSV selector: column {key!r} not in {path.name}")
        mask &= frame[key].map(lambda value: _csv_match(value, wanted))
    hits = frame.loc[mask]
    if len(hits) != 1:
        raise CriticError(
            f"CSV selector {where!r} matched {len(hits)} rows in {path.name}"
        )
    raw = hits.iloc[0][column]
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise CriticError(
            f"CSV value {raw!r} in {path.name}:{column} is not numeric"
        ) from exc


def _resolve_ledger_entry(run_dir: Path, entry: dict[str, Any]) -> float:
    file = str(entry.get("file", ""))
    if file not in LEDGER_FILES:
        raise CriticError(f"ledger file {file!r} is not one of {sorted(LEDGER_FILES)}")
    path = Path(run_dir) / file
    if not path.is_file():
        raise CriticError(f"ledger file not found: {path}")
    selector = entry.get("selector")
    if file.endswith(".json"):
        if not isinstance(selector, str):
            raise CriticError(f"{file}: selector must be a dotted JSON path")
        return _resolve_json_path(_read_json(path), selector)
    if not isinstance(selector, dict):
        raise CriticError(f"{file}: selector must be a CSV {{where, column}} object")
    return _resolve_csv_row(path, selector)


def _display_number(text: Any) -> float:
    raw = str(text).strip().replace(",", "")
    if raw.endswith("%"):
        raw = raw[:-1]
    try:
        return float(raw)
    except ValueError as exc:
        raise CriticError(f"displayed text {text!r} is not numeric") from exc


def _rounds_to(value: Any, text: Any, decimals: int, kind: str) -> bool:
    displayed = _display_number(text)
    scaled = float(value) * 100.0 if kind == "percent" else float(value)
    unit = 10.0 ** (-int(decimals))
    return abs(scaled - displayed) <= 0.5 * unit + 1e-12


def _token_key(text: Any) -> str:
    raw = str(text).strip().replace(",", "")
    if raw.endswith("%"):
        raw = raw[:-1]
    return raw


def _numeric_tokens(text: str, cfg: dict[str, Any], run_id: str) -> list[str]:
    masked = str(text)
    if run_id:
        masked = masked.replace(run_id, " ")
    # Heading section numbers are allowed (e.g. "## 1. Decision outcome").
    masked = re.sub(r"(?m)^#{1,6}\s+\d+(?:\.\d+)*\.?\s*", "", masked)
    # Check ids are allowlisted: C1-C10, A1-A4, D1-D3, L1-L15.
    masked = re.sub(
        r"\b(?:C(?:10|[1-9])|A[1-4]|D[1-3]|L(?:1[0-5]|[1-9]))\b",
        " ",
        masked,
    )
    years = [str(y) for y in cfg.get("dataset", {}).get("years", [])]
    if years:
        masked = re.sub(
            r"\b(?:" + "|".join(re.escape(year) for year in years) + r")\b",
            " ",
            masked,
        )
    return _NUMERIC_TOKEN.findall(masked)


def check_a3(
    report_text: str | None,
    trace: list[dict[str, Any]] | None,
    cfg: dict[str, Any],
    run_dir: str | Path,
    *,
    require_report: bool = False,
) -> tuple[bool | None, str, dict[str, Any]]:
    """Check that every report number is allowlisted or traced one-to-one.

    Returns ``None`` for the not-applicable case only when no report text is
    supplied and ``require_report`` is false (the old test path).  In the single
    command ``require_report`` is true, so not-applicable is a failure.
    """
    if report_text is None:
        if require_report:
            return (
                False,
                "A3 not applicable: no report text supplied; failure required in the single command",
                {"applicable": False, "errors": ["no report text supplied"]},
            )
        return (
            None,
            "A3 not applicable: no report text supplied (old tests)",
            {"applicable": False, "errors": []},
        )

    run_dir = Path(run_dir)
    entries = list(trace or [])
    errors: list[str] = []

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"entry {index}: not an object")
            continue
        try:
            resolved = float(_resolve_ledger_entry(run_dir, entry))
        except Exception as exc:
            errors.append(
                f"entry {index} ({entry.get('text')!r}): cannot resolve: {exc}"
            )
            continue
        try:
            value = float(entry["value"])
            kind = str(entry.get("kind", "decimal"))
            decimals = int(entry.get("decimals", 0))
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"entry {index}: bad ledger value: {exc}")
            continue
        if kind == "count":
            if float(resolved) != value:
                errors.append(
                    f"entry {index} ({entry.get('text')!r}): resolves to "
                    f"{resolved} != ledger {value}"
                )
        elif abs(float(resolved) - value) > 1e-9:
            errors.append(
                f"entry {index} ({entry.get('text')!r}): resolves to "
                f"{resolved} != ledger {value}"
            )
        try:
            if not _rounds_to(value, entry.get("text"), decimals, kind):
                errors.append(
                    f"entry {index} ({entry.get('text')!r}): ledger value "
                    f"{value} does not round to displayed text"
                )
        except Exception as exc:
            errors.append(f"entry {index} ({entry.get('text')!r}): {exc}")

    tokens = _numeric_tokens(report_text, cfg, run_dir.name)
    token_counts = Counter(_token_key(token) for token in tokens)
    ledger_counts = Counter(
        _token_key(entry.get("text", ""))
        for entry in entries
        if isinstance(entry, dict)
    )
    missing = token_counts - ledger_counts
    extra = ledger_counts - token_counts
    if missing:
        errors.append(f"uncited number(s): {sorted(missing.elements())}")
    if extra:
        errors.append(f"extra ledger entry/entries: {sorted(extra.elements())}")

    ok = not errors
    detail = (
        f"{len(tokens)} numeric token(s), {len(entries)} ledger entry/entries; "
        + ("all traced one-to-one and re-resolved" if ok else "; ".join(errors[:12]))
    )
    return ok, detail, {
        "applicable": True,
        "errors": errors,
        "tokens": len(tokens),
        "entries": len(entries),
        "missing": sorted(missing.elements()),
        "extra": sorted(extra.elements()),
    }


# --------------------------------------------------------------------------
# orchestration
# --------------------------------------------------------------------------


def _run_check(checks: list[dict[str, Any]], cid: str, rule: str, func, ctx: _Context) -> None:
    try:
        ok, detail, evidence = func(ctx)
    except Exception as exc:  # a broken check is itself a failure
        ok, detail, evidence = False, f"{type(exc).__name__}: {exc}", {}
    checks.append(
        {
            "id": cid,
            "rule": rule,
            "ok": bool(ok),
            "detail": str(detail),
            "evidence": evidence,
        }
    )


def _configured_panel_path(cfg: dict[str, Any]) -> Path:
    """Panel path from the config, defaulting to data/derived/panel.csv."""
    configured = cfg.get("dataset", {}).get("panel_path")
    return Path(str(configured)) if configured is not None else Path("data/derived/panel.csv")


def run_critic_phase1(
    config_path: str | Path,
    run_dir: str | Path,
    *,
    panel_path: str | Path | None = None,
    raw_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run C1-C9, the row-log part of C10, A1, A2 and A4 without writing.

    The returned mapping is the in-memory hand-off to phase 2.  It contains the
    loaded config, the critic context, the check records and nothing written to
    disk.
    """
    run_dir = Path(run_dir)
    cfg = _load_config(config_path)
    raw_path = Path(raw_dir) if raw_dir is not None else Path(cfg["dataset"]["raw_dir"])
    if panel_path is None:
        panel_path = _configured_panel_path(cfg)

    checks: list[dict[str, Any]] = []
    extras: list[dict[str, Any]] = []
    try:
        ctx = _Context(cfg, run_dir, Path(panel_path), raw_path)
    except Exception as exc:
        detail = f"cannot assemble critic inputs: {type(exc).__name__}: {exc}"
        for cid, rule in [
            ("C1", "R1"), ("C2", "R2"), ("C3", "R3"), ("C4", "R4"),
            ("C5", "R5"), ("C6", "R6"), ("C7", "R7"), ("C8", "R8"),
            ("C9", "R9"), ("C10", "R10"),
        ]:
            checks.append({"id": cid, "rule": rule, "ok": False, "detail": detail})
        for aid, name in [
            ("A1", "range"),
            ("A2", "placebo"),
            ("A4", "rebootstrap"),
        ]:
            extras.append({"id": aid, "name": name, "ok": False, "detail": detail})
        return {
            "cfg": cfg,
            "ctx": None,
            "checks": checks,
            "extras": extras,
            "core_passed": False,
            "extras_passed": False,
            "error": detail,
        }

    _run_check(checks, "C1", "R1", _check_c1, ctx)
    _run_check(checks, "C2", "R2", _check_c2, ctx)
    _run_check(checks, "C3", "R3", _check_c3, ctx)
    _run_check(checks, "C4", "R4", _check_c4, ctx)
    _run_check(checks, "C5", "R5", _check_c5, ctx)
    _run_check(checks, "C6", "R6", _check_c6, ctx)
    _run_check(checks, "C7", "R7", _check_c7, ctx)
    _run_check(checks, "C8", "R8", _check_c8, ctx)
    _run_check(checks, "C9", "R9", _check_c9, ctx)
    _run_check(checks, "C10", "R10", _check_c10_rowlog, ctx)
    _run_check(extras, "A1", "range", _check_a1, ctx)
    _run_check(extras, "A2", "placebo", _check_a2, ctx)
    _run_check(extras, "A4", "rebootstrap", _check_a4, ctx)

    core_passed = all(c["ok"] for c in checks)
    extras_passed = all(e["ok"] for e in extras)
    return {
        "cfg": cfg,
        "ctx": ctx,
        "checks": checks,
        "extras": extras,
        "core_passed": bool(core_passed),
        "extras_passed": bool(extras_passed),
        "error": None,
    }


def run_critic_phase2(
    run_dir: str | Path,
    *,
    phase1: dict[str, Any],
    report_text: str | None = None,
    trace: list[dict[str, Any]] | None = None,
    require_report: bool = False,
) -> dict[str, Any]:
    """Add the causal scan and A3, then write the final ``critic_report.json``."""
    run_dir = Path(run_dir)
    cfg = phase1["cfg"]
    checks = [dict(check) for check in phase1.get("checks", [])]
    extras = [dict(extra) for extra in phase1.get("extras", [])]
    ctx = phase1.get("ctx")

    # C10 phase 2: causal scan of the candidate text (or a legacy on-disk
    # report.md when the caller did not supply text).
    c10 = next((check for check in checks if check.get("id") == "C10"), None)
    rowlog_ok = bool(c10.get("ok")) if c10 is not None else False
    rowlog_detail = str(c10.get("detail", "C10 missing")) if c10 is not None else "C10 missing"
    scan_text = report_text
    scan_source = "candidate report" if report_text is not None else None
    if scan_text is None:
        on_disk = run_dir / "report.md"
        if on_disk.is_file():
            scan_text = on_disk.read_text(encoding="utf-8")
            scan_source = "report.md"
    if scan_text is None:
        hits: list[str] = []
        causal_ok = True
        causal_detail = "causal scan not applicable: no report text"
    else:
        hits = _causal_hits(scan_text, cfg)
        causal_ok = not hits
        causal_detail = "causal scan clean" if causal_ok else f"causal wording: {hits}"
    if c10 is not None:
        base_detail = rowlog_detail.replace(
            "; causal scan deferred to phase 2", ""
        ).strip()
        c10["ok"] = bool(rowlog_ok and causal_ok)
        c10["detail"] = f"{base_detail}; {causal_detail}"
        evidence = dict(c10.get("evidence", {}))
        evidence.update({"causal_hits": hits, "causal_source": scan_source})
        c10["evidence"] = evidence

    a3_ok, a3_detail, a3_evidence = check_a3(
        report_text, trace, cfg, run_dir, require_report=require_report
    )
    if a3_ok is not None:
        extras.append(
            {
                "id": "A3",
                "rule": "traceability",
                "ok": bool(a3_ok),
                "detail": a3_detail,
                "evidence": a3_evidence,
            }
        )

    core_passed = all(check["ok"] for check in checks)
    extras_passed = all(extra["ok"] for extra in extras)
    passed = bool(core_passed and extras_passed)

    if ctx is not None:
        decision = {
            "d1": ctx.boot.get("decision", {}).get("d1"),
            "d2": ctx.boot.get("decision", {}).get("d2"),
            "d3_critic": bool(passed),
        }
        panel_path = Path(ctx.panel_path)
    else:
        decision = {}
        panel_path = _configured_panel_path(cfg)

    if passed and report_text is not None:
        report_payload = {
            "status": "written",
            "path": (run_dir / "report.md").as_posix(),
            "sha256": hashlib.sha256(report_text.encode("utf-8")).hexdigest().upper(),
            "trace": list(trace or []),
        }
    else:
        report_payload = {
            "status": "not_written",
            "path": None,
            "sha256": None,
            "trace": list(trace or []),
        }

    payload = {
        "stage": "critic",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_id": run_dir.name,
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "config": {
            "path": cfg["_path"],
            "sha256": cfg["_sha256"],
            "dataset": cfg["dataset"]["name"],
        },
        "panel": {
            "path": panel_path.as_posix(),
            "sha256": _sha256_file(panel_path) if panel_path.is_file() else None,
        },
        "checks": checks,
        "extras": extras,
        "core_passed": bool(core_passed),
        "extras_passed": bool(extras_passed),
        "passed": passed,
        "n_core_passed": sum(1 for check in checks if check["ok"]),
        "n_core": len(checks),
        "n_extras_passed": sum(1 for extra in extras if extra["ok"]),
        "n_extras": len(extras),
        "decision": decision,
        "report": report_payload,
    }
    _write_json(run_dir / "critic_report.json", payload)
    return payload


def run_critic(
    config_path: str | Path,
    run_dir: str | Path,
    *,
    panel_path: str | Path | None = None,
    raw_dir: str | Path | None = None,
    report_text: str | None = None,
    trace: list[dict[str, Any]] | None = None,
    require_report: bool = False,
) -> dict[str, Any]:
    """Backward-compatible single call: phase 1 then phase 2."""
    phase1 = run_critic_phase1(
        config_path, run_dir, panel_path=panel_path, raw_dir=raw_dir
    )
    return run_critic_phase2(
        run_dir,
        phase1=phase1,
        report_text=report_text,
        trace=trace,
        require_report=require_report,
    )
