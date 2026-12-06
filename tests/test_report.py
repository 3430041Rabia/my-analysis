"""Report-stage and traceability tests (plan.md section 6, critic A3).

Every test works on a temporary copy of the archived results run or on a
temporary results directory.  ``data/raw`` and the archived valid run are never
modified.  The manifest tests patch the loader's derived directory and the
analyser's panel reader so the whole single command runs inside ``tempfile``.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import my_analysis.analyse as analyse_module
import my_analysis.critic as critic_module
import my_analysis.load as load_module
from my_analysis.__main__ import main
from my_analysis.critic import _causal_hits, _load_config, check_a3, run_critic_phase2
from my_analysis.report import ReportError, build_report, format_number

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "configs" / "whr_gap.toml"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _read_json(path: Path):
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path: Path, payload) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def _valid_run() -> Path:
    candidates = [
        path
        for path in (REPO / "results").iterdir()
        if "-whr_gap-" in path.name and (path / "bootstrap.json").is_file()
        and (path / "decomposition.csv").is_file()
        and (path / "tercile_shares.csv").is_file()
        and (path / "validation.json").is_file()
    ]
    if not candidates:
        raise RuntimeError("no completed results run found")
    return sorted(candidates)[-1]


def _config_text() -> str:
    return CONFIG.read_text(encoding="utf-8")


class TraceabilityTests(unittest.TestCase):
    """A3 must re-resolve every ledger entry and match report numbers 1:1."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="report-test-"))
        self.run_dir = self.tmp / "run"
        shutil.copytree(_valid_run(), self.run_dir)

        # The archived run may predate the [report] config section.  Stamp the
        # current config hash on the copied results so only the test mutation
        # can fail the traceability check.
        config_sha = _sha256(CONFIG)
        for name in ("validation.json", "bootstrap.json"):
            payload = _read_json(self.run_dir / name)
            payload["config"]["sha256"] = config_sha
            _write_json(self.run_dir / name, payload)

        self.cfg = _load_config(CONFIG)
        self.candidate = build_report(CONFIG, self.run_dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _check(self, text=None, trace=None, *, require_report=True):
        return check_a3(
            self.candidate["text"] if text is None else text,
            self.candidate["trace"] if trace is None else trace,
            self.cfg,
            self.run_dir,
            require_report=require_report,
        )

    def test_candidate_report_is_fully_traceable(self):
        ok, detail, evidence = self._check()
        self.assertTrue(ok, detail)
        self.assertEqual(evidence["missing"], [])
        self.assertEqual(evidence["extra"], [])
        self.assertEqual(evidence["tokens"], evidence["entries"])

    def test_uncited_number_fails(self):
        """A number in the report with no ledger entry is uncited."""
        text = self.candidate["text"] + "\nThe extra gap is 0.9876.\n"
        ok, detail, evidence = self._check(text=text)
        self.assertFalse(ok)
        self.assertIn("uncited number", detail)
        self.assertIn("0.9876", evidence["missing"])

    def test_untraceable_number_fails(self):
        """A ledger entry that cannot be re-resolved from its file is untraceable."""
        trace = [dict(entry) for entry in self.candidate["trace"]]
        trace[0]["selector"] = "delta_material.pooled.missing_key"
        ok, detail, evidence = self._check(trace=trace)
        self.assertFalse(ok)
        self.assertIn("cannot resolve", detail)
        self.assertTrue(evidence["errors"])

    def test_ledger_value_differs_from_file_value_fails(self):
        trace = [dict(entry) for entry in self.candidate["trace"]]
        trace[0]["value"] = float(trace[0]["value"]) + 0.01
        ok, detail, evidence = self._check(trace=trace)
        self.assertFalse(ok)
        self.assertIn("resolves to", detail)

    def test_extra_ledger_entry_fails(self):
        trace = [dict(entry) for entry in self.candidate["trace"]]
        trace.append(dict(trace[0]))
        ok, detail, evidence = self._check(trace=trace)
        self.assertFalse(ok)
        self.assertIn("extra ledger entry", detail)
        self.assertTrue(evidence["extra"])

    def test_a3_not_applicable_fails_when_report_required(self):
        # Call the checker directly: passing None means no candidate exists.
        ok, detail, evidence = check_a3(
            None, None, self.cfg, self.run_dir, require_report=True
        )
        self.assertFalse(ok)
        self.assertIn("not applicable", detail)
        self.assertFalse(evidence["applicable"])

    def test_a3_not_applicable_is_allowed_for_old_tests(self):
        ok, detail, _ = check_a3(None, None, self.cfg, self.run_dir)
        self.assertIsNone(ok)
        self.assertIn("not applicable", detail)

    def test_phase2_fails_not_applicable_report_in_single_command_mode(self):
        phase1 = {
            "cfg": self.cfg,
            "ctx": None,
            "checks": [
                {
                    "id": "C10",
                    "rule": "R10",
                    "ok": True,
                    "detail": "row log complete",
                    "evidence": {},
                }
            ],
            "extras": [],
            "core_passed": True,
            "extras_passed": True,
            "error": None,
        }
        payload = run_critic_phase2(
            self.run_dir,
            phase1=phase1,
            report_text=None,
            trace=None,
            require_report=True,
        )
        a3 = next(item for item in payload["extras"] if item["id"] == "A3")
        self.assertFalse(a3["ok"])
        self.assertFalse(payload["passed"])
        self.assertEqual(payload["report"]["status"], "not_written")

    def test_causal_wording_fails_the_causal_scan(self):
        text = self.candidate["text"] + "\nGDP increases happiness.\n"
        phase1 = {
            "cfg": self.cfg,
            "ctx": None,
            "checks": [
                {
                    "id": "C10",
                    "rule": "R10",
                    "ok": True,
                    "detail": "row log complete",
                    "evidence": {},
                }
            ],
            "extras": [],
            "core_passed": True,
            "extras_passed": True,
            "error": None,
        }
        payload = run_critic_phase2(
            self.run_dir,
            phase1=phase1,
            report_text=text,
            trace=self.candidate["trace"],
            require_report=True,
        )
        c10 = next(item for item in payload["checks"] if item["id"] == "C10")
        self.assertFalse(c10["ok"])
        self.assertIn("increases", c10["evidence"]["causal_hits"])
        self.assertFalse(payload["passed"])

    def test_accounting_disclaimer_is_allowed(self):
        disclaimer = "This is an accounting decomposition, not a causal analysis."
        self.assertEqual(_causal_hits(disclaimer, self.cfg), [])

    def test_every_markdown_table_has_equal_cell_counts(self):
        """Header, separator and body rows of every table agree on cell count."""
        tables: list[list[str]] = []
        current: list[str] = []
        for line in self.candidate["text"].splitlines():
            if line.startswith("|"):
                current.append(line)
            elif current:
                tables.append(current)
                current = []
        if current:
            tables.append(current)
        self.assertTrue(tables, "report has no markdown tables")
        for table in tables:
            rows = [row.strip().strip("|").split("|") for row in table]
            separator_cells = {cell.strip() for cell in rows[1]}
            self.assertTrue(
                separator_cells <= {"---", "---:"},
                f"second row is not a separator row: {table[1]!r}",
            )
            counts = [len(cells) for cells in rows]
            self.assertEqual(
                len(set(counts)),
                1,
                f"table rows disagree on cell count: {table!r}",
            )


class FormattingTests(unittest.TestCase):
    def test_four_decimals_and_negative_zero(self):
        self.assertEqual(format_number(-0.41625419882911635), "-0.4163")
        self.assertEqual(format_number(-0.00001), "0.0000")
        self.assertEqual(format_number(-0.0), "0.0000")

    def test_counts_have_no_decimals(self):
        self.assertEqual(format_number(781, 0, kind="count"), "781")
        self.assertEqual(format_number(781.0, 0, kind="count"), "781")
        with self.assertRaises(ReportError):
            format_number(781.5, 0, kind="count")

    def test_percent_and_non_finite(self):
        self.assertEqual(format_number(0.95, 0, kind="percent"), "95%")
        with self.assertRaises(ReportError):
            format_number(float("nan"))

    def test_report_cites_every_number_and_has_no_final_wording(self):
        tmp = Path(tempfile.mkdtemp(prefix="report-format-"))
        try:
            run_dir = tmp / "run"
            shutil.copytree(_valid_run(), run_dir)
            payload = build_report(CONFIG, run_dir)
            text = payload["text"]

            self.assertIn(
                "Decision outcome: supported. This report is written only "
                "after the critic (D3) passes.",
                text,
            )
            self.assertNotIn("final", text.lower())
            self.assertIn("s_gdp is a component of s_material", text)
            self.assertIn("| s_gdp | mr_material |", text)
            self.assertIn(
                "mr_material is the mean-of-country-ratios robustness measure",
                text,
            )

            bottom = next(
                line for line in text.splitlines() if line.startswith("| bottom |")
            )
            cells = [cell.strip() for cell in bottom.strip("|").split("|")]
            self.assertRegex(cells[1], r"^\d+$")
            for cell in cells[2:]:
                self.assertRegex(cell, r"^-?\d+\.\d{4}$")

            # Every rendered number is backed by exactly one ledger entry.
            self.assertTrue(payload["trace"])
            ok, detail, _ = check_a3(
                text,
                payload["trace"],
                _load_config(CONFIG),
                run_dir,
                require_report=True,
            )
            self.assertTrue(ok, detail)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class SingleCommandTests(unittest.TestCase):
    """End-to-end manifest behaviour of ``python -m my_analysis run``."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="report-main-"))
        self.results = self.tmp / "results"
        self.derived = self.tmp / "derived"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_main(self, config: Path, run_id: str):
        panel_path = self.derived / "panel.csv"
        original_read_panel = analyse_module.read_panel
        original_phase1 = critic_module.run_critic_phase1

        def read_panel_temp(cfg, path=None):
            return original_read_panel(cfg, panel_path)

        def phase1_temp(config_path, run_dir, **kwargs):
            kwargs.setdefault("panel_path", panel_path)
            return original_phase1(config_path, run_dir, **kwargs)

        with mock.patch.object(load_module, "DERIVED_DIR", self.derived), mock.patch.object(
            analyse_module, "read_panel", side_effect=read_panel_temp
        ), mock.patch(
            "my_analysis.__main__.run_critic_phase1", side_effect=phase1_temp
        ):
            return main(
                [
                    "run",
                    "--config",
                    str(config),
                    "--results-dir",
                    str(self.results),
                    "--run-id",
                    run_id,
                ]
            )

    def test_success_writes_report_and_manifest(self):
        code = self._run_main(CONFIG, "ok-run")
        self.assertEqual(code, 0)
        run_dir = self.results / "ok-run"

        report_path = run_dir / "report.md"
        self.assertTrue(report_path.is_file())
        critic = _read_json(run_dir / "critic_report.json")
        self.assertTrue(critic["passed"])
        self.assertEqual(critic["report"]["status"], "written")
        self.assertEqual(critic["report"]["sha256"], _sha256(report_path))

        manifest = _read_json(run_dir / "run_manifest.json")
        self.assertEqual(
            manifest["stages"],
            {"load": "ok", "analyse": "ok", "critic": "ok", "report": "ok"},
        )
        self.assertEqual(manifest["report"], {"path": "report.md", "sha256": _sha256(report_path)})
        self.assertNotIn("run_manifest.json", manifest["outputs"])
        for name, digest in manifest["outputs"].items():
            self.assertRegex(digest, r"^[0-9A-F]{64}$", name)
            self.assertEqual(digest, _sha256(run_dir / name), name)

        self.assertTrue(manifest["report_trace"])
        self.assertEqual(
            manifest["report_trace"], critic["report"]["trace"]
        )
        self.assertIn("bootstrap", manifest["seeds"])

        text = report_path.read_text(encoding="utf-8")
        cfg = tomllib.loads(_config_text())
        for limitation in cfg["report"]["limitations"]:
            self.assertIn(limitation, text)
        self.assertEqual(_causal_hits(text, cfg), [])

    def test_failure_writes_critic_report_and_manifest_without_report(self):
        broken = self.tmp / "broken.toml"
        text = _config_text().replace("panel_rows = 781", "panel_rows = 780")
        self.assertIn("panel_rows = 780", text)
        broken.write_text(text, encoding="utf-8")

        code = self._run_main(broken, "fail-run")
        self.assertEqual(code, 2)
        run_dir = self.results / "fail-run"

        self.assertFalse((run_dir / "report.md").exists())
        critic = _read_json(run_dir / "critic_report.json")
        self.assertFalse(critic["passed"])
        self.assertEqual(critic["report"]["status"], "not_written")
        self.assertIsNone(critic["report"]["path"])
        self.assertIsNone(critic["report"]["sha256"])

        manifest = _read_json(run_dir / "run_manifest.json")
        self.assertEqual(manifest["stages"]["load"], "failed")
        self.assertIsNone(manifest["report"])
        self.assertNotIn("report.md", manifest["outputs"])

    def test_unexpected_load_error_writes_failure_artifacts(self):
        with mock.patch(
            "my_analysis.__main__.run_load", side_effect=KeyError("boom")
        ):
            code = self._run_main(CONFIG, "unexpected-load")
        self.assertEqual(code, 2)
        run_dir = self.results / "unexpected-load"

        self.assertFalse((run_dir / "report.md").exists())
        critic = _read_json(run_dir / "critic_report.json")
        self.assertFalse(critic["passed"])
        self.assertEqual(critic["report"]["status"], "not_written")
        self.assertIsNone(critic["report"]["path"])
        self.assertIsNone(critic["report"]["sha256"])

        manifest = _read_json(run_dir / "run_manifest.json")
        self.assertEqual(manifest["stages"]["load"], "failed")
        self.assertIsNone(manifest["report"])
        self.assertNotIn("report.md", manifest["outputs"])

    def test_unexpected_analyse_error_writes_failure_artifacts(self):
        with mock.patch(
            "my_analysis.__main__.run_analyse", side_effect=KeyError("boom")
        ):
            code = self._run_main(CONFIG, "unexpected-analyse")
        self.assertEqual(code, 2)
        run_dir = self.results / "unexpected-analyse"

        self.assertFalse((run_dir / "report.md").exists())
        critic = _read_json(run_dir / "critic_report.json")
        self.assertFalse(critic["passed"])
        self.assertEqual(critic["report"]["status"], "not_written")
        self.assertIsNone(critic["report"]["path"])
        self.assertIsNone(critic["report"]["sha256"])

        manifest = _read_json(run_dir / "run_manifest.json")
        self.assertEqual(manifest["stages"]["analyse"], "failed")
        self.assertIsNone(manifest["report"])
        self.assertNotIn("report.md", manifest["outputs"])


if __name__ == "__main__":
    unittest.main()
