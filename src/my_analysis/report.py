"""Render ``report.md`` from results files only (plan.md section 6).

Every number written by this module goes through :meth:`_Report.cite`, which
formats the value, appends a ledger entry naming the results file and the
selector used to find it again, and returns the displayed text.  The critic's
A3 check re-resolves each entry independently; this module never writes the
report unless the caller has already run that check.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from .critic import _load_config


class ReportError(RuntimeError):
    """Raised when the report cannot be rendered from the results files."""


ALLOWED_LEDGER_FILES = frozenset(
    {
        "validation.json",
        "decomposition.csv",
        "tercile_shares.csv",
        "bootstrap.json",
        "row_log.csv",
    }
)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def format_number(value: Any, decimals: int = 4, *, kind: str = "decimal") -> str:
    """Format one number, normalising negative zero and rejecting non-integers.

    ``kind`` is ``"decimal"``, ``"count"`` or ``"percent"``.  Percentages are
    stored as fractions in the results files (0.95 -> ``95%``).
    """
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ReportError(f"not numeric: {value!r}") from exc
    if not math.isfinite(number):
        raise ReportError(f"non-finite number: {value!r}")
    if kind == "count":
        rounded = int(round(number))
        if abs(number - rounded) > 1e-9:
            raise ReportError(f"count is not an integer: {value!r}")
        return f"{rounded:d}"
    suffix = ""
    if kind == "percent":
        number *= 100.0
        suffix = "%"
    if decimals < 0:
        raise ReportError("decimals must be non-negative")
    rounded = round(number, decimals)
    if rounded == 0.0:  # normalise negative zero
        rounded = 0.0
    return f"{rounded:.{decimals}f}{suffix}"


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
_ORDINALS = {
    1: "first",
    2: "second",
    3: "third",
    4: "fourth",
    5: "fifth",
    6: "sixth",
    7: "seventh",
    8: "eighth",
    9: "ninth",
    10: "tenth",
}


def count_phrase(count: int) -> str:
    """'all five' for 5, 'both' for 2; digits beyond ten."""
    if count == 1:
        return "the single"
    if count == 2:
        return "both"
    return f"all {_NUMBER_WORDS.get(count, str(count))}"


def ordinal(number: int) -> str:
    return _ORDINALS.get(number, f"{number}th")


def _get_json(payload: Any, dotted: str) -> Any:
    current = payload
    for part in str(dotted).split("."):
        if isinstance(current, dict):
            if part not in current:
                raise ReportError(f"JSON path {dotted!r}: missing key {part!r}")
            current = current[part]
        elif isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError) as exc:
                raise ReportError(f"JSON path {dotted!r}: bad index {part!r}") from exc
        else:
            raise ReportError(f"JSON path {dotted!r}: cannot descend into {type(current).__name__}")
    return current


def _select_row(frame: pd.DataFrame, where: dict[str, Any]) -> pd.Series:
    mask = pd.Series(True, index=frame.index)
    for key, wanted in where.items():
        if key not in frame.columns:
            raise ReportError(f"CSV selector: column {key!r} not present")
        mask &= frame[key].map(lambda cell: str(cell).strip() == str(wanted).strip())
    hits = frame.loc[mask]
    if len(hits) != 1:
        raise ReportError(f"CSV selector {where!r} matched {len(hits)} rows")
    return hits.iloc[0]


def _read_json(path: Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


class _Report:
    def __init__(self, cfg: dict[str, Any], run_dir: Path) -> None:
        self.cfg = cfg
        self.run_dir = Path(run_dir)
        self.validation = _read_json(self.run_dir / "validation.json")
        self.bootstrap = _read_json(self.run_dir / "bootstrap.json")
        self.shares = pd.read_csv(self.run_dir / "tercile_shares.csv")
        self.json_docs = {
            "validation.json": self.validation,
            "bootstrap.json": self.bootstrap,
        }
        self.csv_docs = {"tercile_shares.csv": self.shares}
        self.trace: list[dict[str, Any]] = []

    def cite(
        self,
        value: Any,
        file: str,
        selector: Any,
        *,
        decimals: int = 4,
        kind: str = "decimal",
    ) -> str:
        if file not in ALLOWED_LEDGER_FILES:
            raise ReportError(f"{file!r} is not an allowed ledger file")
        text = format_number(value, decimals, kind=kind)
        self.trace.append(
            {
                "text": text,
                "value": float(value),
                "decimals": int(decimals),
                "kind": kind,
                "file": file,
                "selector": selector,
            }
        )
        return text

    def cite_json(
        self,
        file: str,
        path: str,
        *,
        decimals: int = 4,
        kind: str = "decimal",
    ) -> str:
        value = _get_json(self.json_docs[file], path)
        return self.cite(value, file, path, decimals=decimals, kind=kind)

    def cite_csv(
        self,
        file: str,
        where: dict[str, Any],
        column: str,
        *,
        decimals: int = 4,
        kind: str = "decimal",
    ) -> str:
        value = _select_row(self.csv_docs[file], where)[column]
        selector = {"where": dict(where), "column": column}
        return self.cite(value, file, selector, decimals=decimals, kind=kind)


def build_report(config_path: str | Path, run_dir: str | Path) -> dict[str, Any]:
    """Build the candidate report text and its trace ledger in memory."""
    cfg = _load_config(config_path)
    report = _Report(cfg, Path(run_dir))
    years = [int(y) for y in cfg["dataset"]["years"]]
    labels = [str(x) for x in cfg["analysis"]["tercile_labels"]]
    group_names = [str(g) for g in cfg["analysis"]["groups"]]
    primary = str(cfg["analysis"]["primary_group"])
    variable = str(cfg["analysis"]["tercile_variable"])
    direction = str(cfg["analysis"]["decision"]["direction"]).lower()

    report_cfg = cfg.get("report", {})
    title = report_cfg.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ReportError("config [report].title must be a non-empty string")
    drop_note = report_cfg.get("drop_note")
    if drop_note is not None and not isinstance(drop_note, str):
        raise ReportError("config [report].drop_note must be a string when present")
    drop_clause = f" {drop_note}" if drop_note else ""

    decision = report.bootstrap.get("decision", {})
    d1 = decision.get("d1", {}) if isinstance(decision, dict) else {}
    d2 = decision.get("d2", {}) if isinstance(decision, dict) else {}
    supported = bool(d1.get("ok") and d2.get("ok"))
    outcome = "supported" if supported else "not supported"

    pooled = report.bootstrap["delta_material"]["pooled"]
    pooled_est = report.cite_json(
        "bootstrap.json", "delta_material.pooled.estimate"
    )
    pooled_low = report.cite_json(
        "bootstrap.json", "delta_material.pooled.ci_low"
    )
    pooled_high = report.cite_json(
        "bootstrap.json", "delta_material.pooled.ci_high"
    )

    panel = report.validation["panel"]
    panel_rows = report.cite_json(
        "validation.json", "panel.rows", decimals=0, kind="count"
    )
    canonical = report.cite_json(
        "validation.json", "panel.canonical_countries", decimals=0, kind="count"
    )
    all_raw = report.cite_json(
        "validation.json", "panel.countries_all_years_raw", decimals=0, kind="count"
    )
    all_panel = report.cite_json(
        "validation.json", "panel.countries_all_years_panel", decimals=0, kind="count"
    )
    benchmark_rows = report.cite_json(
        "bootstrap.json", "rows.benchmark", decimals=0, kind="count"
    )
    benchmark_per_year = report.cite_json(
        "bootstrap.json", "rows.benchmark_per_year", decimals=0, kind="count"
    )
    nonbenchmark_rows = report.cite_json(
        "bootstrap.json", "rows.nonbenchmark", decimals=0, kind="count"
    )
    ci_level = report.cite_json(
        "bootstrap.json", "bootstrap.ci", decimals=0, kind="percent"
    )

    share_columns = [f"s_{group}" for group in group_names]
    share_columns += [f"s_{variable}", f"mr_{primary}"]
    tercile_columns = ["Tercile", "n", *share_columns]
    share_rows: list[list[str]] = []
    for tier in labels:
        where = {"scope": "pooled", "tercile": tier}
        cells = [
            report.cite_csv(
                "tercile_shares.csv", where, "n_rows", decimals=0, kind="count"
            )
        ]
        for column in share_columns:
            cells.append(report.cite_csv("tercile_shares.csv", where, column))
        share_rows.append([tier, *cells])

    delta_rows: list[list[str]] = [
        [
            "Pooled",
            report.cite_json("bootstrap.json", "delta_material.pooled.estimate"),
            report.cite_json("bootstrap.json", "delta_material.pooled.ci_low"),
            report.cite_json("bootstrap.json", "delta_material.pooled.ci_high"),
        ]
    ]
    for year in years:
        prefix = f"delta_material.by_year.{year}"
        delta_rows.append(
            [
                str(year),
                report.cite_json("bootstrap.json", f"{prefix}.estimate"),
                report.cite_json("bootstrap.json", f"{prefix}.ci_low"),
                report.cite_json("bootstrap.json", f"{prefix}.ci_high"),
            ]
        )

    sensitivity_keys = [
        str(entry.get("label", ""))
        for entry in cfg["analysis"].get("sensitivity", []) or []
    ]
    sensitivity_rows: list[list[str]] = []
    for key in [*sensitivity_keys, "recomputed_terciles"]:
        label = key.replace("_", " ")
        block = report.bootstrap["sensitivity"][key]
        estimate = block.get("estimate")
        estimate_text = (
            "—"
            if estimate is None
            else report.cite_json("bootstrap.json", f"sensitivity.{key}.estimate")
        )
        sensitivity_rows.append(
            [
                label,
                estimate_text,
                report.cite_json("bootstrap.json", f"sensitivity.{key}.ci_low"),
                report.cite_json("bootstrap.json", f"sensitivity.{key}.ci_high"),
            ]
        )

    sign_word = "negative" if direction == "negative" else "positive"
    opposite_word = "non-negative" if direction == "negative" else "non-positive"
    flips = list(d2.get("flips", []))
    if flips:
        flip_line = (
            "Year flips: "
            + ", ".join(str(int(year)) for year in flips)
            + f". The per-year estimates for those years are {opposite_word}."
        )
    else:
        flip_line = f"No year is a flip: every per-year estimate is {sign_word}."

    limitations = cfg.get("report", {}).get("limitations")
    if not isinstance(limitations, list) or not all(
        isinstance(item, str) for item in limitations
    ):
        raise ReportError("config [report].limitations must be a list of strings")

    years_phrase = count_phrase(len(years))
    lines: list[str] = [
        f"# {title}",
        "",
        "## 1. Decision outcome",
        "",
        f"Decision outcome: {outcome}. This report is written only after the critic (D3) passes.",
        "",
        f"The pooled Delta_{primary} is {pooled_est} with interval [{pooled_low}, {pooled_high}].",
        "",
        "## 2. Panel",
        "",
        (
            f"The analysis panel has {panel_rows} country-year rows: "
            f"{benchmark_rows} benchmark rows ({benchmark_per_year} per year) "
            f"and {nonbenchmark_rows} non-benchmark rows. The panel covers "
            f"{canonical} canonical countries; {all_raw} appear in {years_phrase} raw "
            f"years and {all_panel} in {years_phrase} panel years{drop_clause}."
        ),
        "",
        "## 3. Pooled tercile shares",
        "",
        "| " + " | ".join(tercile_columns) + " |",
        "|"
        + "|".join("---" if i == 0 else "---:" for i in range(len(tercile_columns)))
        + "|",
    ]
    for tier, *cells in share_rows:
        lines.append("| " + " | ".join([tier, *cells]) + " |")
    lines += [
        "",
        f"s_{variable} is a component of s_{primary}, not a {ordinal(len(group_names) + 1)} group.",
        "",
        f"mr_{primary} is the mean-of-country-ratios robustness measure from "
        "plan.md; the s_ columns are ratios of sums.",
        "",
        f"## 4. Delta_{primary}",
        "",
        f"Delta_{primary} = s_{primary}(top tercile) - s_{primary}(bottom tercile).",
        "",
        "| Scope | Estimate | CI low | CI high |",
        "|---|---:|---:|---:|",
    ]
    for scope, estimate, low, high in delta_rows:
        lines.append(f"| {scope} | {estimate} | {low} | {high} |")
    lines += [
        "",
        f"All intervals are {ci_level} CIs.",
        "",
        "## 5. Sensitivities",
        "",
        "| Scope | Estimate | CI low | CI high |",
        "|---|---:|---:|---:|",
    ]
    for scope, estimate, low, high in sensitivity_rows:
        lines.append(f"| {scope} | {estimate} | {low} | {high} |")
    lines += [
        "",
        "## 6. Flips",
        "",
        flip_line,
        "",
        "## 7. Limitations",
        "",
    ]
    for limitation in limitations:
        lines.append(f"- {limitation}")
    lines += [
        "",
        "## 8. Sources",
        "",
        "| Content | Results file | Producing module |",
        "|---|---|---|",
        "| Panel counts | validation.json | load.py |",
        "| Pooled tercile shares | tercile_shares.csv | analyse.py |",
        f"| Delta_{primary}, sensitivities, flips | bootstrap.json | analyse.py |",
        f"| Limitations | {cfg['_path']} [report] | report.py |",
        "",
    ]

    text = "\n".join(lines)
    return {
        "text": text,
        "trace": report.trace,
        "supported": supported,
        "decision": {"d1": d1, "d2": d2},
    }
