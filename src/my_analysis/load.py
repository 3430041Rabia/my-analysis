"""Config-driven loading and harmonisation of the WHR 2015-2019 panel.

This is the only module that reads ``data/raw``. It

1. loads and hashes the run config;
2. hashes and schema-checks each raw CSV *before* reading it;
3. renames the per-year columns to the canonical panel schema;
4. applies the exact country aliases from the config;
5. applies the configured row drops, logging n_before / n_after / reason;
6. computes ``remainder = score - sum(six components)`` after the drops;
7. writes ``validation.json`` and ``row_log.csv`` under ``results/<run_id>/``
   and ``data/derived/panel.csv`` plus ``data/derived/panel_manifest.json``.

No benchmark, tercile or share logic lives here; that is ``analyse.py``.
"""

from __future__ import annotations

import hashlib
import json
import platform
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

#: Fallback harmonised panel columns for configs that do not declare
#: ``[panel] columns``. The config list is authoritative when present.
PANEL_COLUMNS = [
    "year",
    "country",
    "country_raw",
    "score",
    "gdp",
    "social",
    "health",
    "freedom",
    "trust",
    "generosity",
    "remainder",
    "residual_published",
    "rank",
    "region",
    "source_file",
    "source_row",
]

DERIVED_DIR = Path("data/derived")


def panel_columns(cfg: dict[str, Any]) -> list[str]:
    """Return the panel write order: ``[panel] columns`` or the fallback."""
    columns = cfg.get("panel", {}).get("columns")
    if columns is None:
        return list(PANEL_COLUMNS)
    return [str(column) for column in columns]


def resolve_panel_path(cfg: dict[str, Any]) -> Path:
    """Return the configured panel path, defaulting to data/derived/panel.csv."""
    configured = cfg.get("dataset", {}).get("panel_path")
    if configured is None:
        return DERIVED_DIR / "panel.csv"
    return Path(str(configured))


def numeric_fields(cfg: dict[str, Any]) -> list[str]:
    """Numeric panel fields implied by the config: outcome, components, residual."""
    outcome = str(cfg["analysis"]["outcome"])
    components = [str(c) for c in cfg["analysis"]["components"]]
    return [outcome, *components, "residual_published"]


def residual_years(cfg: dict[str, Any]) -> list[int]:
    """Years whose column map carries a published residual (same rule as critic)."""
    years = [int(y) for y in cfg["dataset"]["years"]]
    return [y for y in years if "residual_published" in cfg["columns"][str(y)]]


_NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
}


def count_phrase(count: int) -> str:
    """'all five' for 5, 'both' for 2; digits beyond ten."""
    if count == 1:
        return "the single"
    if count == 2:
        return "both"
    return f"all {_NUMBER_WORDS.get(count, str(count))}"


def drop_suffix(cfg: dict[str, Any]) -> str:
    """' after the UAE drop' from configured [[drops]] labels ('' if none)."""
    labels = [
        str(spec.get("label", spec.get("id", "drop"))) for spec in cfg.get("drops", [])
    ]
    if not labels:
        return ""
    if len(labels) == 1:
        joined = labels[0]
    else:
        joined = ", ".join(labels[:-1]) + " and " + labels[-1]
    return f" after the {joined} drop" + ("" if len(labels) == 1 else "s")


class LoadError(RuntimeError):
    """Raised when the raw data or the config facts do not agree."""


# --------------------------------------------------------------------------
# config and hashing
# --------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    """Return the uppercase SHA256 of ``path``."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def load_config(path: str | Path) -> dict[str, Any]:
    """Read the TOML config and attach its path and hash."""
    path = Path(path)
    if not path.is_file():
        raise LoadError(f"config not found: {path}")
    with path.open("rb") as fh:
        cfg = tomllib.load(fh)
    cfg["_path"] = path.as_posix()
    cfg["_sha256"] = sha256_file(path)
    return cfg


# --------------------------------------------------------------------------
# raw read
# --------------------------------------------------------------------------


def read_raw(cfg: dict[str, Any], log: list[dict[str, Any]]) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Read the five raw files, hash- and schema-check them, rename columns."""
    raw_dir = Path(cfg["dataset"]["raw_dir"])
    frames: list[pd.DataFrame] = []
    inputs: list[dict[str, Any]] = []

    for spec in cfg["dataset"]["files"]:
        year = int(spec["year"])
        path = raw_dir / str(spec["file"])
        if not path.is_file():
            raise LoadError(f"raw file not found: {path}")

        digest = sha256_file(path)
        expected_digest = str(spec["sha256"]).upper()
        if digest != expected_digest:
            raise LoadError(
                f"hash mismatch for {path}: config {expected_digest} != file {digest}"
            )

        df = pd.read_csv(path, encoding="utf-8-sig")

        mapping = {str(k): str(v) for k, v in cfg["columns"][str(year)].items()}
        required = [str(cfg["analysis"]["outcome"]), *map(str, cfg["analysis"]["components"])]
        missing_required = [field for field in required if field not in mapping]
        if missing_required:
            raise LoadError(
                f"{path}: [columns.\"{year}\"] does not map required field(s) "
                f"{missing_required}"
            )
        unused = [str(c) for c in cfg["unused_columns"].get(str(year), [])]
        expected_cols = set(mapping.values()) | set(unused)
        got_cols = set(df.columns)
        if got_cols != expected_cols:
            raise LoadError(
                f"{path}: header differs from config; "
                f"missing={sorted(expected_cols - got_cols)} "
                f"extra={sorted(got_cols - expected_cols)}"
            )

        if len(df) != int(spec["rows"]):
            raise LoadError(f"{path}: {len(df)} data rows, config expects {spec['rows']}")

        frame = pd.DataFrame(
            {
                "year": year,
                "country_raw": df[mapping["country_raw"]].astype(str),
                "source_file": path.as_posix(),
                "source_row": (df.index + 2).astype("int64"),  # header is line 1
            }
        )
        for field, raw_name in mapping.items():
            if field == "country_raw":
                continue
            frame[field] = df[raw_name]

        frames.append(frame)
        inputs.append(
            {
                "year": year,
                "file": path.as_posix(),
                "rows": int(len(df)),
                "rows_config": int(spec["rows"]),
                "columns": list(df.columns),
                "unused_columns": unused,
                "sha256": digest,
                "sha256_config": expected_digest,
            }
        )
        log.append(
            {
                "step": "read",
                "year": year,
                "n_before": None,
                "n_after": int(len(df)),
                "n_removed": 0,
                "reason": f"read {path.name}: {len(df)} raw rows",
            }
        )

    return pd.concat(frames, ignore_index=True), inputs


# --------------------------------------------------------------------------
# harmonise, alias, drop, remainder
# --------------------------------------------------------------------------


def harmonise(raw: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """Coerce dtypes and add the columns a given year does not carry."""
    out = raw.copy()

    for field in numeric_fields(cfg):
        if field not in out.columns:
            out[field] = float("nan")
        out[field] = pd.to_numeric(out[field], errors="raise").astype("float64")

    if "rank" not in out.columns:
        out["rank"] = pd.Series(pd.array([pd.NA] * len(out), dtype="Int64"))
    else:
        out["rank"] = pd.to_numeric(out["rank"], errors="raise").astype("Int64")

    if "region" not in out.columns:
        out["region"] = pd.Series([pd.NA] * len(out), dtype="object")

    out["year"] = out["year"].astype("int64")
    out["source_row"] = out["source_row"].astype("int64")
    out["country_raw"] = out["country_raw"].astype("object")
    return out


def apply_aliases(
    df: pd.DataFrame, cfg: dict[str, Any], log: list[dict[str, Any]]
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Map the six documented raw spellings to canonical names; fail on the rest."""
    aliases = {str(k): str(v) for k, v in cfg["aliases"].items()}
    canonical = {str(n) for n in cfg["canonical_names"]}

    raw_names = df["country_raw"]
    unknown = sorted(set(raw_names) - set(aliases) - canonical)
    if unknown:
        raise LoadError(
            f"{len(unknown)} raw country name(s) are neither aliased nor canonical: {unknown}"
        )

    out = df.copy()
    out["country"] = raw_names.map(lambda name: aliases.get(name, name))

    applied = {
        raw: {"to": target, "rows": int((raw_names == raw).sum())}
        for raw, target in aliases.items()
        if int((raw_names == raw).sum()) > 0
    }
    unused = sorted(set(aliases) - set(applied))

    log.append(
        {
            "step": "alias",
            "year": None,
            "n_before": int(len(out)),
            "n_after": int(len(out)),
            "n_removed": 0,
            "reason": (
                f"applied {len(applied)} alias mappings "
                f"({raw_names.nunique()} raw names -> {out['country'].nunique()} canonical)"
            ),
        }
    )
    return out, {
        "applied": applied,
        "unused_aliases": unused,
        "raw_names": int(raw_names.nunique()),
        "canonical_names": int(out["country"].nunique()),
    }


def apply_drops(
    df: pd.DataFrame, cfg: dict[str, Any], log: list[dict[str, Any]]
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Apply the configured (year, country_raw) drops; log n and reason."""
    out = df
    records: list[dict[str, Any]] = []

    for spec in cfg.get("drops", []):
        year = int(spec["year"])
        raw_name = str(spec["country_raw"])
        mask = (out["year"] == year) & (out["country_raw"] == raw_name)
        hits = int(mask.sum())
        if hits != 1:
            raise LoadError(
                f"drop {spec['id']}: expected exactly 1 row for "
                f"({year}, {raw_name}), found {hits}"
            )

        row = out.loc[mask].iloc[0]
        mapping = {str(k): str(v) for k, v in cfg["columns"][str(year)].items()}
        raw_missing = str(spec.get("missing_in", ""))
        canonical_missing = [field for field, col in mapping.items() if col == raw_missing]
        observed = [
            field
            for field in (str(cfg["analysis"]["outcome"]), *cfg["analysis"]["components"])
            if pd.isna(row[field])
        ]
        if canonical_missing and canonical_missing[0] not in observed:
            raise LoadError(
                f"drop {spec['id']}: {raw_missing!r} is not missing on "
                f"({year}, {raw_name}); observed missing: {observed}"
            )

        n_before = int((out["year"] == year).sum())
        if n_before != int(spec["expect_before"]):
            raise LoadError(
                f"drop {spec['id']}: {year} has {n_before} rows before the drop, "
                f"config expects {spec['expect_before']}"
            )

        out = out.loc[~mask].copy()
        n_after = int((out["year"] == year).sum())
        if n_after != int(spec["expect_after"]):
            raise LoadError(
                f"drop {spec['id']}: {n_after} rows after the drop, "
                f"config expects {spec['expect_after']}"
            )

        records.append(
            {
                "id": str(spec["id"]),
                "year": year,
                "country_raw": raw_name,
                "missing_in": raw_missing,
                "missing_columns": observed,
                "n_before": n_before,
                "n_after": n_after,
                "reason": str(spec["reason"]),
            }
        )
        log.append(
            {
                "step": "drop",
                "year": year,
                "n_before": n_before,
                "n_after": n_after,
                "n_removed": n_before - n_after,
                "reason": str(spec["reason"]),
            }
        )

    return out, records


def add_remainder(df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """remainder := outcome - sum(components), computed after the drops."""
    outcome = str(cfg["analysis"]["outcome"])
    components = list(cfg["analysis"]["components"])
    out = df.copy()
    out["remainder"] = out[outcome] - out[components].sum(axis=1)
    return out


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------


def validate(
    panel: pd.DataFrame,
    cfg: dict[str, Any],
    inputs: list[dict[str, Any]],
    alias_report: dict[str, Any],
    drops: list[dict[str, Any]],
    log: list[dict[str, Any]],
    raw_country_stats: dict[str, int],
) -> dict[str, Any]:
    """Build the load-stage checks (L1-L15). R-labels map to the critic later."""
    checks: list[dict[str, Any]] = []

    def add(check_id: str, ok: bool, detail: str) -> None:
        checks.append({"id": check_id, "ok": bool(ok), "detail": detail})

    exp = cfg["expect"]
    years = [int(y) for y in cfg["dataset"]["years"]]
    outcome = str(cfg["analysis"]["outcome"])
    components = list(cfg["analysis"]["components"])
    analysis_cols = list(cfg["analysis"]["analysis_columns"])

    # L1 hashes and row counts
    ok = all(
        i["sha256"] == i["sha256_config"] and i["rows"] == i["rows_config"]
        for i in inputs
    )
    add(
        "L1",
        ok,
        "rows " + "/".join(str(i["rows"]) for i in inputs)
        + f"; {count_phrase(len(years))} SHA256 match config",
    )

    # L2 per-year schema
    add(
        "L2",
        True,
        "per-year headers match [columns.<year>] + [unused_columns] "
        f"({sum(len(i['unused_columns']) for i in inputs)} declared unused columns)",
    )

    # L3 total raw rows
    total_raw = int(len(panel)) + sum(int(d["n_before"]) - int(d["n_after"]) for d in drops)
    add(
        "L3",
        total_raw == int(exp["total_raw_rows"]),
        f"{total_raw} raw rows (config {exp['total_raw_rows']})",
    )

    # L4 R3 every raw name known
    unknown = sorted(
        set(panel["country_raw"])
        - set(str(k) for k in cfg["aliases"])
        - set(str(n) for n in cfg["canonical_names"])
    )
    add(
        "L4",
        not unknown,
        f"{alias_report['raw_names']} raw names, 0 unmapped"
        if not unknown
        else f"unmapped raw names: {unknown}",
    )

    # L5 canonical set equals config
    expected_canonical = set(str(n) for n in cfg["canonical_names"])
    used = set(panel["country"])
    add(
        "L5",
        used == expected_canonical,
        f"{len(used)} canonical names"
        + ("" if used == expected_canonical else f"; missing {sorted(expected_canonical - used)}"),
    )

    # L6 R2 one row per (year, country)
    dups = int(panel.duplicated(["year", "country"]).sum())
    add("L6", dups == 0, f"duplicate (year, country) keys: {dups}")

    # L7 configured drops
    ok = len(drops) == len(cfg.get("drops", [])) and all(
        d["n_before"] - d["n_after"] == 1 and d["missing_columns"] for d in drops
    )
    add(
        "L7",
        ok,
        "; ".join(
            f"{d['id']}: {d['n_before']} -> {d['n_after']}, missing {d['missing_columns']}"
            for d in drops
        )
        or "no drops configured",
    )

    # L8 R4 no missing analysis values
    missing = {c: int(panel[c].isna().sum()) for c in analysis_cols}
    add(
        "L8",
        sum(missing.values()) == 0,
        "no missing values in " + ", ".join(analysis_cols),
    )

    # L9 panel size
    add(
        "L9",
        len(panel) == int(exp["panel_rows"]),
        f"{len(panel)} panel rows (config {exp['panel_rows']})",
    )

    # L10 years
    got_years = sorted(int(y) for y in panel["year"].unique())
    add("L10", got_years == years, f"years {got_years}")

    # L11 country counts (raw panel vs the analysis panel)
    n_countries = int(panel["country"].nunique())
    n_all_years = int(
        (panel.groupby("country")["year"].nunique() == len(years)).sum()
    )
    years_phrase = count_phrase(len(years))
    add(
        "L11",
        n_countries == int(exp["canonical_countries"])
        and raw_country_stats["all_years"] == int(exp["countries_all_years_raw"])
        and n_all_years == int(exp["countries_all_years_panel"]),
        f"{n_countries} canonical countries; "
        f"{raw_country_stats['all_years']} in {years_phrase} raw years "
        f"(config {exp['countries_all_years_raw']}); "
        f"{n_all_years} in {years_phrase} panel years{drop_suffix(cfg)} "
        f"(config {exp['countries_all_years_panel']})",
    )

    # L12 remainder identity (by construction)
    identity = float(
        (panel[outcome] - panel[components].sum(axis=1) - panel["remainder"])
        .abs()
        .max()
    )
    add(
        "L12",
        identity <= float(cfg["analysis"]["identity_tolerance"]),
        f"max |score - sum(six) - remainder| = {identity:.2e} (by construction)",
    )

    # L13 R5 published residual, in the years whose column map has one
    published_years = residual_years(cfg)
    early = panel.loc[panel["year"].isin(published_years)]
    residual = (
        early[outcome] - early[components].sum(axis=1) - early["residual_published"]
    ).abs()
    by_year = {
        int(year): float(value)
        for year, value in residual.groupby(early["year"]).max().items()
    }
    tol = float(cfg["analysis"]["residual_tolerance"])
    add(
        "L13",
        all(value <= tol for value in by_year.values()),
        (
            "max |score - sum(six) - residual_published|: "
            + ", ".join(f"{y} {v:.5f}" for y, v in by_year.items())
            + f" (tolerance {tol})"
            if by_year
            else "no year declares a published residual; check not applicable"
        ),
    )

    # L14 configured mean remainder per year, post-drop
    means = {
        int(year): float(value)
        for year, value in panel.groupby("year")["remainder"].mean().items()
    }
    expected_means = {
        int(year): float(value) for year, value in cfg["expect"]["remainder_mean"].items()
    }
    mean_tol = float(cfg["expect"]["remainder_mean_tolerance"])
    add(
        "L14",
        all(abs(means[y] - v) <= mean_tol for y, v in expected_means.items()),
        ", ".join(
            f"{y} {means[y]:.4f} (config {v})" for y, v in expected_means.items()
        )
        + drop_suffix(cfg),
    )

    # L15 row log completeness
    reads = [e for e in log if e["step"] == "read"]
    drop_rows = [e for e in log if e["step"] == "drop"]
    read_total = sum(int(e["n_after"]) for e in reads)
    removed_total = sum(int(e["n_removed"]) for e in drop_rows)
    chain_ok = (
        read_total == int(exp["total_raw_rows"])
        and read_total - removed_total == int(exp["panel_rows"])
        and all(e["reason"] and e["n_before"] is not None for e in drop_rows)
        and all(int(e["n_before"]) - int(e["n_after"]) == int(e["n_removed"]) for e in drop_rows)
    )
    add(
        "L15",
        chain_ok,
        f"read {read_total} -> {removed_total} dropped -> {read_total - removed_total}; "
        "every drop row has n_before, n_after, reason",
    )

    return {
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
    }


# --------------------------------------------------------------------------
# outputs
# --------------------------------------------------------------------------


def _plain(obj: Any) -> Any:
    """Make a value JSON-safe (numpy scalars, NaN and pd.NA -> null)."""
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if obj is pd.NA:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return None if obj != obj else obj
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        try:
            return _plain(obj.item())
        except (TypeError, ValueError):
            return str(obj)
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(_plain(payload), fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def write_panel(panel: pd.DataFrame, path: Path, columns: list[str]) -> str:
    """Write the panel CSV and return its SHA256."""
    out = panel[columns].copy()
    out["region"] = out["region"].astype("object").where(out["region"].notna(), None)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False, lineterminator="\n")
    return sha256_file(path)


def default_run_id(cfg: dict[str, Any]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{cfg['dataset']['name']}-{cfg['_sha256'][:8].lower()}"


def run_load(
    config_path: str | Path,
    results_dir: str | Path = "results",
    run_id: str | None = None,
) -> tuple[pd.DataFrame, Path, dict[str, Any]]:
    """Run the loading stage end to end and write its outputs."""
    cfg = load_config(config_path)
    run_id = run_id or default_run_id(cfg)
    run_dir = Path(results_dir) / run_id
    if run_dir.exists():
        raise LoadError(f"run directory already exists: {run_dir}")

    log: list[dict[str, Any]] = []
    raw, inputs = read_raw(cfg, log)
    panel = harmonise(raw, cfg)
    panel, alias_report = apply_aliases(panel, cfg, log)
    raw_country_stats = {
        "rows": int(len(panel)),
        "canonical": int(panel["country"].nunique()),
        "all_years": int(
            (panel.groupby("country")["year"].nunique() == len(cfg["dataset"]["years"])).sum()
        ),
    }
    panel, drops = apply_drops(panel, cfg, log)
    panel = add_remainder(panel, cfg)
    columns = panel_columns(cfg)
    panel = (
        panel.sort_values(["year", "country"], kind="stable")
        .reset_index(drop=True)[columns]
    )

    result = validate(panel, cfg, inputs, alias_report, drops, log, raw_country_stats)

    run_dir.mkdir(parents=True)
    row_log_path = run_dir / "row_log.csv"
    pd.DataFrame(
        log,
        columns=["step", "year", "n_before", "n_after", "n_removed", "reason"],
    ).to_csv(row_log_path, index=False, lineterminator="\n")

    panel_path = resolve_panel_path(cfg)
    panel_sha = write_panel(panel, panel_path, columns)

    manifest_path = panel_path.parent / "panel_manifest.json"
    _write_json(
        manifest_path,
        {
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": run_id,
            "config": {
                "path": cfg["_path"],
                "sha256": cfg["_sha256"],
                "dataset": cfg["dataset"]["name"],
            },
            "inputs": inputs,
            "column_maps": {
                str(year): {k: v for k, v in cfg["columns"][str(year)].items()}
                for year in cfg["dataset"]["years"]
            },
            "unused_columns": {
                str(year): list(cfg["unused_columns"].get(str(year), []))
                for year in cfg["dataset"]["years"]
            },
            "aliases": alias_report,
            "drops": drops,
            "rows": {
                "raw": int(sum(i["rows"] for i in inputs)),
                "panel": int(len(panel)),
                "per_year": {
                    int(year): int(count)
                    for year, count in panel.groupby("year").size().items()
                },
            },
            "countries": {
                "canonical": int(panel["country"].nunique()),
                "all_years_raw": int(raw_country_stats["all_years"]),
                "all_years_panel": int(
                    (panel.groupby("country")["year"].nunique() == len(cfg["dataset"]["years"])).sum()
                ),
            },
            "remainder": {
                "method": "score - sum(six components)",
                "computed_after_drops": True,
                "mean_by_year": {
                    int(year): float(value)
                    for year, value in panel.groupby("year")["remainder"].mean().items()
                },
            },
            "panel_csv": {
                "path": panel_path.as_posix(),
                "sha256": panel_sha,
                "bytes": panel_path.stat().st_size,
            },
        },
    )

    outcome = str(cfg["analysis"]["outcome"])
    components = list(cfg["analysis"]["components"])
    published = panel.loc[panel["year"].isin(residual_years(cfg))]
    residual_by_year = {
        int(year): float(value)
        for year, value in (
            (published[outcome] - published[components].sum(axis=1) - published["residual_published"])
            .abs()
            .groupby(published["year"])
            .max()
            .items()
        )
    }

    validation = {
        "stage": "load",
        "run_id": run_id,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "config": {
            "path": cfg["_path"],
            "sha256": cfg["_sha256"],
            "dataset": cfg["dataset"]["name"],
            "years": [int(y) for y in cfg["dataset"]["years"]],
        },
        "inputs": inputs,
        "aliases": alias_report,
        "drops": drops,
        "panel": {
            "rows": int(len(panel)),
            "per_year": {
                int(year): int(count)
                for year, count in panel.groupby("year").size().items()
            },
            "canonical_countries": int(panel["country"].nunique()),
            "countries_all_years_raw": int(raw_country_stats["all_years"]),
            "countries_all_years_panel": int(
                (panel.groupby("country")["year"].nunique() == len(cfg["dataset"]["years"])).sum()
            ),
            "duplicate_keys": int(panel.duplicated(["year", "country"]).sum()),
            "missing_analysis_values": {
                c: int(panel[c].isna().sum()) for c in cfg["analysis"]["analysis_columns"]
            },
        },
        "remainder": {
            "residual_max_abs_diff_by_year": residual_by_year,
            "mean_by_year": {
                int(year): float(value)
                for year, value in panel.groupby("year")["remainder"].mean().items()
            },
        },
        "outputs": {
            "validation_json": (run_dir / "validation.json").as_posix(),
            "row_log_csv": row_log_path.as_posix(),
            "panel_csv": panel_path.as_posix(),
            "panel_manifest_json": manifest_path.as_posix(),
        },
        "checks": result["checks"],
        "ok": result["ok"],
    }
    _write_json(run_dir / "validation.json", validation)

    return panel, run_dir, validation
