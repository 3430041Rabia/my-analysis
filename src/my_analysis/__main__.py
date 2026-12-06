"""Command line entry point.

    uv run python -m my_analysis run --config configs/whr_gap.toml

Runs load -> analyse -> critic phase 1 -> in-memory report -> critic phase 2.
Only when phase 2 passes is ``report.md`` written.  Any failure writes a
``critic_report.json`` and a ``run_manifest.json`` with ``"report": null`` and
exits 2.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .analyse import AnalyseError, run_analyse
from .critic import run_critic_phase1, run_critic_phase2
from .load import (
    LoadError,
    default_run_id,
    load_config,
    resolve_panel_path,
    run_load,
)
from .report import ReportError, build_report


# --------------------------------------------------------------------------
# small file helpers
# --------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _plain(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(key): _plain(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(value) for value in obj]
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


def _read_json(path: Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(_plain(payload), fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def _command(args: argparse.Namespace) -> str:
    parts = [
        "uv",
        "run",
        "python",
        "-m",
        "my_analysis",
        "run",
        "--config",
        str(args.config),
    ]
    if str(args.results_dir) != "results":
        parts += ["--results-dir", str(args.results_dir)]
    if args.run_id:
        parts += ["--run-id", str(args.run_id)]
    return " ".join(parts)


# --------------------------------------------------------------------------
# parser and printing
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="my_analysis",
        description="WHR happiness-gap pipeline.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run load, analyse, critic, report and manifest")
    run.add_argument(
        "--config",
        required=True,
        type=Path,
        help="path to the run config, e.g. configs/whr_gap.toml",
    )
    run.add_argument(
        "--results-dir",
        type=Path,
        default=Path("results"),
        help="parent directory for run outputs (default: results)",
    )
    run.add_argument(
        "--run-id",
        default=None,
        help="override the generated run id",
    )
    return parser


def _print_inputs(validation: dict[str, Any]) -> None:
    print("raw inputs")
    for item in validation["inputs"]:
        status = "hash ok" if item["sha256"] == item["sha256_config"] else "HASH MISMATCH"
        print(
            f"  {item['year']}  {Path(item['file']).name:<9} "
            f"{item['rows']:>4} rows  {len(item['columns']):>2} cols  "
            f"{item['sha256']}  [{status}, {len(item['unused_columns'])} unused]"
        )
    print(f"  total {sum(i['rows'] for i in validation['inputs'])} raw rows")


def _print_aliases(validation: dict[str, Any]) -> None:
    aliases = validation["aliases"]
    print(
        f"\naliases ({aliases['raw_names']} raw names -> "
        f"{aliases['canonical_names']} canonical names)"
    )
    for raw, info in aliases["applied"].items():
        print(f"  {raw!r:<28} -> {info['to']:<18} ({info['rows']} row(s))")
    if aliases["unused_aliases"]:
        print(f"  unused alias keys: {aliases['unused_aliases']}")


def _fmt(value: Any) -> str:
    """Format a row-log cell for printing ('' for missing, no trailing '.0')."""
    text = str(value).strip()
    if text in ("", "nan", "None", "<NA>"):
        return ""
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _print_row_log(run_dir: Path) -> None:
    log = pd.read_csv(run_dir / "row_log.csv", dtype=str, keep_default_na=False)
    print(f"\nrow log ({(run_dir / 'row_log.csv').as_posix()})")
    for row in log.to_dict("records"):
        before = _fmt(row["n_before"])
        after = _fmt(row["n_after"])
        year = _fmt(row["year"])
        counts = f"{before} -> {after}" if before else f"-> {after}"
        print(f"  {row['step']:<6} {year:<5} {counts:<11} {row['reason']}")


def _print_panel(validation: dict[str, Any]) -> None:
    panel = validation["panel"]
    per_year = "; ".join(f"{y} {n}" for y, n in panel["per_year"].items())
    means = validation["remainder"]["mean_by_year"]
    mean_text = "; ".join(f"{y} {v:.4f}" for y, v in means.items())
    print("\npanel")
    print(
        f"  {panel['rows']} rows, {len(panel['per_year'])} years, "
        f"{panel['canonical_countries']} countries "
        f"({panel['countries_all_years_panel']} in all five panel years; "
        f"{panel['countries_all_years_raw']} before the UAE drop)"
    )
    print(f"  per year: {per_year}")
    print(f"  mean remainder: {mean_text}")


def _print_checks(validation: dict[str, Any]) -> None:
    checks = validation["checks"]
    print("\nchecks")
    width = max(len(c["id"]) for c in checks)
    for check in checks:
        flag = "PASS" if check["ok"] else "FAIL"
        print(f"  [{flag}] {check['id']:<{width}}  {check['detail']}")
    passed = sum(1 for c in checks if c["ok"])
    print(f"\n{passed}/{len(checks)} checks passed")


def _print_analysis(summary: dict[str, Any]) -> None:
    print("\nanalysis stage")
    print(
        f"  rows: {summary['panel_rows']} panel -> "
        f"{summary['nonbenchmark_rows']} non-benchmark "
        f"({summary['benchmark_rows']} benchmark rows excluded)"
    )
    print("  terciles (within-year GDP, positional cut):")
    for entry in summary["tercile_audit"]:
        sizes = entry["sizes"]
        print(
            f"    {entry['year']}  n={entry['n']:>3}  "
            f"{sizes['bottom']}/{sizes['middle']}/{sizes['top']}  "
            f"cut low={entry['gdp_cut_low']:.4f} high={entry['gdp_cut_high']:.4f}"
        )

    print("  pooled shares (ratio of sums):")
    print(
        f"    {'tercile':<8}{'n':>5}{'material':>10}{'instit':>10}"
        f"{'generos':>10}{'unexpl':>10}{'gdp':>10}"
    )
    for tier in ("bottom", "middle", "top"):
        row = summary["pooled_shares"][tier]
        print(
            f"    {tier:<8}{row['n_rows']:>5}{row['s_material']:>10.4f}"
            f"{row['s_institutional']:>10.4f}{row['s_generosity']:>10.4f}"
            f"{row['s_unexplained']:>10.4f}{row['s_gdp']:>10.4f}"
        )

    delta = summary["delta_material"]
    print(
        f"\n  Delta_material (pooled) = {delta['estimate']:+.6f}  "
        f"95% CI [{delta['ci_low']:+.6f}, {delta['ci_high']:+.6f}]"
    )
    print("  Delta_material by year:")
    for year, value in summary["by_year"].items():
        print(
            f"    {year}  {value['estimate']:+.6f}  "
            f"[{value['ci_low']:+.6f}, {value['ci_high']:+.6f}]"
        )
    print("  sensitivities (95% CI):")
    for name, value in summary["sensitivity"].items():
        print(f"    {name:<20} [{value['ci_low']:+.6f}, {value['ci_high']:+.6f}]")

    decision = summary["decision"]
    print("\n  decision")
    print(f"    D1 pooled upper bound < 0 : {'PASS' if decision['d1']['ok'] else 'FAIL'}")
    print(
        f"    D2 >=4 of 5 years negative: "
        f"{'PASS' if decision['d2']['ok'] else 'FAIL'} "
        f"({decision['d2']['n_negative']}/5)"
    )
    print(f"    D3 critic                 : {decision['d3']}")
    print(f"    provisional               : {decision['provisional']}")
    for caveat in decision["caveats"]:
        print(f"    caveat: {caveat}")
    print(f"  seconds: {summary['seconds']}")


def _print_critic(report: dict[str, Any]) -> None:
    print("\ncritic stage")
    width = max((len(c["id"]) for c in report["checks"] + report["extras"]), default=2)
    for check in report["checks"]:
        flag = "PASS" if check["ok"] else "FAIL"
        print(f"  [{flag}] {check['id']:<{width}} ({check['rule']})  {check['detail']}")
    for extra in report["extras"]:
        flag = "PASS" if extra["ok"] else "FAIL"
        label = extra.get("name") or extra.get("rule", "")
        print(f"  [{flag}] {extra['id']:<{width}} ({label})  {extra['detail']}")
    print(
        f"\n  core: {report['n_core_passed']}/{report['n_core']} passed; "
        f"extras: {report['n_extras_passed']}/{report['n_extras']} passed"
    )
    print(f"  critic report: {report.get('run_id', '')}/critic_report.json")
    if report["passed"]:
        print("  critic status: PASS")
    else:
        failed = [c["id"] for c in report["checks"] if not c["ok"]]
        failed += [e["id"] for e in report["extras"] if not e["ok"]]
        print(f"  critic status: FAIL ({', '.join(failed)})")


# --------------------------------------------------------------------------
# manifest and failure artifacts
# --------------------------------------------------------------------------


def _seeds(cfg: dict[str, Any] | None) -> dict[str, int]:
    if not cfg:
        return {}
    try:
        return {
            "bootstrap": int(cfg["analysis"]["bootstrap"]["seed"]),
            "placebo": int(cfg["analysis"]["critic"]["placebo_seed"]),
            "rebootstrap": int(cfg["analysis"]["critic"]["rebootstrap_seed"]),
        }
    except (KeyError, TypeError, ValueError):
        return {}


def _manifest_payload(
    *,
    run_dir: Path,
    cfg: dict[str, Any] | None,
    validation: dict[str, Any] | None,
    summary: dict[str, Any] | None,
    critic_report: dict[str, Any] | None,
    stages: dict[str, str],
    command: str,
    report: dict[str, Any] | None,
    report_trace: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    output_names = [
        "validation.json",
        "row_log.csv",
        "decomposition.csv",
        "tercile_shares.csv",
        "bootstrap.json",
        "critic_report.json",
    ]
    if report is not None:
        output_names.append("report.md")
    outputs: dict[str, str] = {}
    for name in output_names:
        path = run_dir / name
        if path.is_file():
            outputs[name] = _sha256_file(path)

    config_block: dict[str, Any]
    if cfg:
        config_block = {
            "path": cfg.get("_path"),
            "sha256": cfg.get("_sha256"),
            "dataset": cfg.get("dataset", {}).get("name"),
        }
    else:
        config_block = {
            "path": (validation or {}).get("config", {}).get("path"),
            "sha256": (validation or {}).get("config", {}).get("sha256"),
            "dataset": (validation or {}).get("config", {}).get("dataset"),
        }

    panel_path = (
        resolve_panel_path(cfg) if cfg else Path("data/derived/panel.csv")
    )
    panel_sha = _sha256_file(panel_path) if panel_path.is_file() else None

    versions: dict[str, str] = {}
    for source in (critic_report, summary, validation):
        if isinstance(source, dict):
            for key in ("python", "pandas", "numpy"):
                if source.get(key) and key not in versions:
                    versions[key] = str(source[key])

    decision = None
    if critic_report and critic_report.get("decision"):
        decision = critic_report["decision"]
    elif summary and summary.get("decision"):
        decision = summary["decision"]

    critic_summary = None
    if critic_report:
        failed = [
            item.get("id")
            for item in (
                list(critic_report.get("checks", []))
                + list(critic_report.get("extras", []))
            )
            if not item.get("ok")
        ]
        critic_summary = {
            "passed": bool(critic_report.get("passed")),
            "core_passed": bool(critic_report.get("core_passed")),
            "extras_passed": bool(critic_report.get("extras_passed")),
            "n_core_passed": int(critic_report.get("n_core_passed", 0)),
            "n_core": int(critic_report.get("n_core", 0)),
            "n_extras_passed": int(critic_report.get("n_extras_passed", 0)),
            "n_extras": int(critic_report.get("n_extras", 0)),
            "failed": failed,
        }

    return {
        "stage": "manifest",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_id": run_dir.name,
        "command": command,
        "stages": dict(stages),
        "config": config_block,
        "panel": {"path": panel_path.as_posix(), "sha256": panel_sha},
        "versions": versions,
        "seeds": _seeds(cfg),
        "decision": decision,
        "critic": critic_summary,
        "outputs": outputs,
        "report": report,
        "report_trace": list(report_trace or []),
    }


def _write_failure_artifacts(
    run_dir: Path,
    cfg: dict[str, Any] | None,
    validation: dict[str, Any] | None,
    *,
    stages: dict[str, str],
    command: str,
    reason: str,
    summary: dict[str, Any] | None = None,
    report_trace: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    panel_path = resolve_panel_path(cfg) if cfg else Path("data/derived/panel.csv")
    critic_path = run_dir / "critic_report.json"
    if critic_path.is_file():
        critic_report = _read_json(critic_path)
        if critic_report.get("report", {}).get("status") == "written":
            critic_report["report"] = {
                "status": "not_written",
                "path": None,
                "sha256": None,
                "trace": critic_report.get("report", {}).get("trace", []),
                "reason": reason,
            }
            _write_json(critic_path, critic_report)
    else:
        critic_report = {
            "stage": "critic",
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": run_dir.name,
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "config": {
                "path": cfg.get("_path") if cfg else (validation or {}).get("config", {}).get("path"),
                "sha256": cfg.get("_sha256") if cfg else (validation or {}).get("config", {}).get("sha256"),
                "dataset": cfg.get("dataset", {}).get("name") if cfg else (validation or {}).get("config", {}).get("dataset"),
            },
            "panel": {
                "path": panel_path.as_posix(),
                "sha256": _sha256_file(panel_path) if panel_path.is_file() else None,
            },
            "checks": [],
            "extras": [],
            "core_passed": False,
            "extras_passed": False,
            "passed": False,
            "n_core_passed": 0,
            "n_core": 0,
            "n_extras_passed": 0,
            "n_extras": 0,
            "decision": None,
            "report": {
                "status": "not_written",
                "path": None,
                "sha256": None,
                "trace": list(report_trace or []),
                "reason": reason,
            },
        }
        _write_json(critic_path, critic_report)

    manifest = _manifest_payload(
        run_dir=run_dir,
        cfg=cfg,
        validation=validation,
        summary=summary,
        critic_report=critic_report,
        stages=stages,
        command=command,
        report=None,
        report_trace=report_trace,
    )
    _write_json(run_dir / "run_manifest.json", manifest)
    return critic_report


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != "run":  # pragma: no cover - argparse enforces this
        return 2

    command = _command(args)
    stages = {
        "load": "not_run",
        "analyse": "not_run",
        "critic": "not_run",
        "report": "not_run",
    }
    cfg: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    summary: dict[str, Any] | None = None
    critic_report: dict[str, Any] | None = None
    trace: list[dict[str, Any]] | None = None

    try:
        cfg = load_config(args.config)
        run_id = args.run_id or default_run_id(cfg)
    except Exception as exc:
        print(f"ERROR: cannot read config: {exc}", file=sys.stderr)
        return 2

    run_dir = Path(args.results_dir) / run_id
    if run_dir.exists():
        print(f"ERROR: run directory already exists: {run_dir}", file=sys.stderr)
        return 2

    try:
        panel, run_dir, validation = run_load(args.config, args.results_dir, run_id)
    except LoadError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        stages["load"] = "failed"
        if not run_dir.exists():
            run_dir.mkdir(parents=True, exist_ok=True)
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=str(exc),
        )
        return 2
    except Exception as exc:
        print(f"ERROR: load stage failed unexpectedly: {exc}", file=sys.stderr)
        stages["load"] = "failed"
        if not run_dir.exists():
            run_dir.mkdir(parents=True, exist_ok=True)
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=f"{type(exc).__name__}: {exc}",
        )
        return 2

    print(f"load stage: {validation['config']['dataset']}")
    print(f"config      {validation['config']['path']}")
    print(f"            sha256 {validation['config']['sha256']}")
    print(f"run_id      {validation['run_id']}")
    print(f"results     {run_dir.as_posix()}")
    print()

    _print_inputs(validation)
    _print_aliases(validation)
    _print_panel(validation)
    _print_checks(validation)

    if not validation["ok"]:
        stages["load"] = "failed"
        print("\nstatus: FAIL (load checks failed; see validation.json)")
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason="load checks failed",
        )
        return 2
    stages["load"] = "ok"

    try:
        summary = run_analyse(args.config, run_dir)
    except AnalyseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        stages["analyse"] = "failed"
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=str(exc),
        )
        return 2
    except Exception as exc:
        print(f"ERROR: analyse stage failed unexpectedly: {exc}", file=sys.stderr)
        stages["analyse"] = "failed"
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=f"{type(exc).__name__}: {exc}",
        )
        return 2
    stages["analyse"] = "ok"

    _print_analysis(summary)
    _print_row_log(run_dir)

    try:
        phase1 = run_critic_phase1(args.config, run_dir)
    except Exception as exc:
        print(f"ERROR: critic phase 1 failed to run: {exc}", file=sys.stderr)
        stages["critic"] = "failed"
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=str(exc),
            summary=summary,
        )
        return 2

    try:
        report_payload = build_report(args.config, run_dir)
        if not report_payload or not report_payload.get("text"):
            raise ReportError("report builder returned no report text")
        report_text: str | None = str(report_payload["text"])
        trace = list(report_payload.get("trace", []))
    except Exception as exc:
        print(f"ERROR: report candidate could not be built: {exc}", file=sys.stderr)
        report_text = None
        trace = None

    try:
        critic_report = run_critic_phase2(
            run_dir,
            phase1=phase1,
            report_text=report_text,
            trace=trace,
            require_report=True,
        )
    except Exception as exc:
        print(f"ERROR: critic phase 2 failed to run: {exc}", file=sys.stderr)
        stages["critic"] = "failed"
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=str(exc),
            summary=summary,
            report_trace=trace,
        )
        return 2

    _print_critic(critic_report)

    if not critic_report["passed"]:
        stages["critic"] = "failed"
        print("\nstatus: FAIL (critic checks failed; see critic_report.json)")
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason="critic checks failed",
            summary=summary,
            report_trace=trace,
        )
        return 2
    stages["critic"] = "ok"

    # Only now, after phase 2 has passed, write the report.
    report_path = run_dir / "report.md"
    try:
        with report_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(report_text or "")
    except Exception as exc:
        print(f"ERROR: could not write report.md: {exc}", file=sys.stderr)
        stages["report"] = "failed"
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason=str(exc),
            summary=summary,
            report_trace=trace,
        )
        return 2

    actual_sha = _sha256_file(report_path)
    expected_sha = (critic_report.get("report") or {}).get("sha256")
    if actual_sha != expected_sha:
        print("ERROR: report.md hash differs from the critic's recorded hash", file=sys.stderr)
        report_path.unlink(missing_ok=True)
        stages["report"] = "failed"
        _write_failure_artifacts(
            run_dir,
            cfg,
            validation,
            stages=stages,
            command=command,
            reason="report hash mismatch",
            summary=summary,
            report_trace=trace,
        )
        return 2

    stages["report"] = "ok"
    manifest = _manifest_payload(
        run_dir=run_dir,
        cfg=cfg,
        validation=validation,
        summary=summary,
        critic_report=critic_report,
        stages=stages,
        command=command,
        report={"path": "report.md", "sha256": actual_sha},
        report_trace=trace,
    )
    _write_json(run_dir / "run_manifest.json", manifest)

    print(f"\noutputs: {summary['outputs']}")
    print(f"         {(run_dir / 'critic_report.json').as_posix()}")
    print(f"         {(run_dir / 'report.md').as_posix()}")
    print(f"         {(run_dir / 'run_manifest.json').as_posix()}")
    print("\nstatus: PASS (load, analysis, critic and report complete)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
