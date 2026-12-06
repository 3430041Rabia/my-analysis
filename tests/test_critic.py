"""Negative and baseline tests for the independent critic.

Uses only the standard library test runner plus the project's existing pandas
dependency for one synthetic placebo frame.  Every test works on a temporary
copy; data/raw and the valid results folder are never modified.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

import pandas as pd

from my_analysis.critic import placebo_check, rebootstrap_check, run_critic

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "configs" / "whr_gap.toml"
PANEL = REPO / "data" / "derived" / "panel.csv"
RAW = REPO / "data" / "raw"


def _valid_run() -> Path:
    candidates = [
        path
        for path in (REPO / "results").iterdir()
        if "-whr_gap-" in path.name and (path / "bootstrap.json").is_file()
        and (path / "decomposition.csv").is_file()
        and (path / "tercile_shares.csv").is_file()
    ]
    if not candidates:
        raise RuntimeError("no completed results run found")
    return sorted(candidates)[-1]


def _read_csv(path: Path):
    with path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return list(reader), list(reader.fieldnames or [])


def _write_csv(path: Path, rows, fields) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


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


def _find(rows, **criteria):
    for row in rows:
        if all(str(row[key]) == str(value) for key, value in criteria.items()):
            return row
    raise AssertionError(f"row not found: {criteria}")


class CriticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="critic-test-"))
        self.run_dir = self.tmp / "run"
        shutil.copytree(_valid_run(), self.run_dir)
        self.panel = self.tmp / "panel.csv"
        shutil.copy2(PANEL, self.panel)

        # The archived run predates the added config keys; stamp the current
        # config hash on the copied results so the fixture represents a run
        # made with the current config. Dataset facts are unchanged.
        config_sha = _sha256(CONFIG)
        for name in ("validation.json", "bootstrap.json"):
            payload = _read_json(self.run_dir / name)
            payload["config"]["sha256"] = config_sha
            _write_json(self.run_dir / name, payload)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, **kwargs):
        return run_critic(CONFIG, self.run_dir, panel_path=self.panel, **kwargs)

    def _check(self, report, check_id):
        for item in report["checks"] + report["extras"]:
            if item["id"] == check_id:
                return item
        raise AssertionError(f"check {check_id} not found")

    def _assert_failed(self, report, *check_ids):
        self.assertFalse(report["passed"], report)
        for check_id in check_ids:
            item = self._check(report, check_id)
            self.assertFalse(item["ok"], f"{check_id} unexpectedly passed: {item['detail']}")

    def _panel_rows(self):
        return _read_csv(self.panel)

    def _decomp_rows(self):
        return _read_csv(self.run_dir / "decomposition.csv")

    # ------------------------------------------------------------------
    # baseline
    # ------------------------------------------------------------------

    def test_valid_run_passes_all_checks(self):
        report = self._run()
        self.assertTrue(report["passed"], report)
        for item in report["checks"]:
            self.assertTrue(item["ok"], f"{item['id']}: {item['detail']}")
        for item in report["extras"]:
            self.assertTrue(item["ok"], f"{item['id']}: {item['detail']}")
        self.assertEqual(report["n_core_passed"], 10)
        self.assertEqual(report["n_extras_passed"], 3)

    # ------------------------------------------------------------------
    # C1
    # ------------------------------------------------------------------

    def test_changed_panel_score_trips_c1(self):
        rows, fields = self._panel_rows()
        row = _find(rows, year="2019", country="India")
        row["score"] = str(float(row["score"]) + 0.5)
        _write_csv(self.panel, rows, fields)
        self._assert_failed(self._run(), "C1")

    def test_missing_panel_row_trips_c1(self):
        rows, fields = self._panel_rows()
        rows = [
            row
            for row in rows
            if not (row["year"] == "2019" and row["country"] == "Finland")
        ]
        _write_csv(self.panel, rows, fields)
        self._assert_failed(self._run(), "C1")

    def test_bad_raw_hash_trips_c1(self):
        raw_copy = self.tmp / "raw"
        shutil.copytree(RAW, raw_copy)
        with (raw_copy / "2015.csv").open("a", encoding="utf-8") as fh:
            fh.write("\n")
        self._assert_failed(self._run(raw_dir=raw_copy), "C1")

    def test_stale_config_hash_trips_c1(self):
        """Results stamped with an older config hash must fail C1."""
        stale = self.tmp / "whr_gap_stale.toml"
        stale.write_text(
            CONFIG.read_text(encoding="utf-8") + "\n# stale-config test\n",
            encoding="utf-8",
        )
        report = run_critic(stale, self.run_dir, panel_path=self.panel)
        self._assert_failed(report, "C1")
        self.assertIn("config sha256", self._check(report, "C1")["detail"])

    def test_bad_raw_schema_trips_c1(self):
        """An extra raw column fails C1 even when the hash matches config."""
        raw_copy = self.tmp / "raw_schema"
        shutil.copytree(RAW, raw_copy)
        frame = pd.read_csv(raw_copy / "2015.csv", encoding="utf-8-sig")
        frame["Extra column"] = 0
        frame.to_csv(raw_copy / "2015.csv", index=False, lineterminator="\n")
        new_sha = _sha256(raw_copy / "2015.csv")

        text = CONFIG.read_text(encoding="utf-8")
        old_sha = "D79BE64D11B4E36159242055E028E29EE6B4C3DA6838E62D7A925BDDE26EAB5D"
        self.assertIn(old_sha, text)
        cfg_path = self.tmp / "whr_gap_schema.toml"
        cfg_path.write_text(text.replace(old_sha, new_sha), encoding="utf-8")

        # Keep the config-hash sub-check quiet so only the schema can fail.
        temp_sha = _sha256(cfg_path)
        for name in ("validation.json", "bootstrap.json"):
            payload = _read_json(self.run_dir / name)
            payload["config"]["sha256"] = temp_sha
            _write_json(self.run_dir / name, payload)

        report = run_critic(
            cfg_path, self.run_dir, panel_path=self.panel, raw_dir=raw_copy
        )
        self._assert_failed(report, "C1")
        self.assertIn("columns differ", self._check(report, "C1")["detail"])

    # ------------------------------------------------------------------
    # C2-C4
    # ------------------------------------------------------------------

    def test_duplicate_key_trips_c2(self):
        rows, fields = self._panel_rows()
        rows.append(dict(rows[0]))
        _write_csv(self.panel, rows, fields)
        self._assert_failed(self._run(), "C2")

    def test_unknown_country_trips_c3(self):
        rows, fields = self._panel_rows()
        row = _find(rows, year="2019", country="India")
        row["country"] = "Atlantis"
        _write_csv(self.panel, rows, fields)
        self._assert_failed(self._run(), "C3")

    def test_missing_value_trips_c4(self):
        rows, fields = self._panel_rows()
        row = _find(rows, year="2019", country="India")
        row["trust"] = ""
        _write_csv(self.panel, rows, fields)
        self._assert_failed(self._run(), "C4")

    def test_bad_published_residual_trips_c5_only(self):
        """C5 alone uses residual_published, so a 0.01 shift isolates it."""
        rows, fields = self._panel_rows()
        row = _find(rows, year="2015", country="Finland")
        row["residual_published"] = str(float(row["residual_published"]) + 0.01)
        _write_csv(self.panel, rows, fields)
        report = self._run()
        self._assert_failed(report, "C5")
        self.assertTrue(
            self._check(report, "C1")["ok"],
            "C1 must not use residual_published",
        )

    # ------------------------------------------------------------------
    # C6-C8
    # ------------------------------------------------------------------

    def test_benchmark_row_in_decomposition_trips_c6(self):
        rows, fields = self._decomp_rows()
        source = _find(rows, year="2019", country="India")
        extra = dict(source)
        extra["country"] = "Finland"
        rows.append(extra)
        _write_csv(self.run_dir / "decomposition.csv", rows, fields)
        self._assert_failed(self._run(), "C6")

    def test_flipped_tier_trips_c7(self):
        rows, fields = self._decomp_rows()
        row = _find(rows, year="2019", country="India")
        row["tier"] = "top" if row["tier"] != "top" else "bottom"
        _write_csv(self.run_dir / "decomposition.csv", rows, fields)
        self._assert_failed(self._run(), "C7")

    def test_all_bottom_terciles_in_one_year_trip_c7(self):
        rows, fields = self._decomp_rows()
        for row in rows:
            if row["year"] == "2019":
                row["tier"] = "bottom"
        _write_csv(self.run_dir / "decomposition.csv", rows, fields)
        self._assert_failed(self._run(), "C7")

    def test_share_sum_trips_c8(self):
        rows, fields = _read_csv(self.run_dir / "tercile_shares.csv")
        row = _find(rows, scope="pooled", tercile="bottom")
        row["s_material"] = str(float(row["s_material"]) + 0.1)
        _write_csv(self.run_dir / "tercile_shares.csv", rows, fields)
        self._assert_failed(self._run(), "C8")

    # ------------------------------------------------------------------
    # C9-C10 and A1
    # ------------------------------------------------------------------

    def test_impossible_ci_trips_c9_and_a1(self):
        payload = _read_json(self.run_dir / "bootstrap.json")
        payload["delta_material"]["pooled"]["ci_low"] = -2.43
        payload["delta_material"]["pooled"]["ci_high"] = -1.71
        _write_json(self.run_dir / "bootstrap.json", payload)
        self._assert_failed(self._run(), "C9", "A1")

    def test_wrong_seed_trips_c9(self):
        payload = _read_json(self.run_dir / "bootstrap.json")
        payload["bootstrap"]["seed"] = 1
        _write_json(self.run_dir / "bootstrap.json", payload)
        self._assert_failed(self._run(), "C9")

    def test_tampered_d1_flag_trips_c9(self):
        """d1.ok=true while the pooled CI upper bound is >= 0."""
        payload = _read_json(self.run_dir / "bootstrap.json")
        payload["delta_material"]["pooled"]["ci_high"] = 0.01
        payload["decision"]["d1"]["ci_high"] = 0.01
        payload["decision"]["d1"]["upper_bound"] = 0.01
        payload["decision"]["d1"]["ok"] = True
        _write_json(self.run_dir / "bootstrap.json", payload)
        report = self._run()
        self._assert_failed(report, "C9")
        self.assertIn("D1 stored", self._check(report, "C9")["detail"])

    def test_wrong_reps_trips_c9(self):
        payload = _read_json(self.run_dir / "bootstrap.json")
        payload["bootstrap"]["reps"] = 9999
        _write_json(self.run_dir / "bootstrap.json", payload)
        self._assert_failed(self._run(), "C9")

    def test_missing_drop_row_trips_c10(self):
        rows, fields = _read_csv(self.run_dir / "row_log.csv")
        rows = [row for row in rows if row["step"] != "drop"]
        _write_csv(self.run_dir / "row_log.csv", rows, fields)
        self._assert_failed(self._run(), "C10")

    # ------------------------------------------------------------------
    # A4
    # ------------------------------------------------------------------

    def test_a4_rebootstrap_passes_with_configured_seed(self):
        report = self._run()
        item = self._check(report, "A4")
        self.assertTrue(item["ok"], item["detail"])
        evidence = item["evidence"]
        cfg = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(
            evidence["seed"], cfg["analysis"]["critic"]["rebootstrap_seed"]
        )
        self.assertNotEqual(
            evidence["seed"], cfg["analysis"]["bootstrap"]["seed"]
        )
        self.assertEqual(evidence["reps"], 2000)
        self.assertLessEqual(abs(evidence["diff_low"]), 0.02)
        self.assertLessEqual(abs(evidence["diff_high"]), 0.02)

    def test_a4_fails_when_stored_ci_is_shifted(self):
        payload = _read_json(self.run_dir / "bootstrap.json")
        shift = 0.03
        payload["delta_material"]["pooled"]["ci_low"] += shift
        payload["delta_material"]["pooled"]["ci_high"] += shift
        payload["decision"]["d1"]["ci_low"] += shift
        payload["decision"]["d1"]["ci_high"] += shift
        payload["decision"]["d1"]["upper_bound"] += shift
        _write_json(self.run_dir / "bootstrap.json", payload)
        report = self._run()
        self._assert_failed(report, "A4")
        self.assertTrue(
            self._check(report, "C9")["ok"],
            "the shift must leave C9's decision recomputation intact",
        )

    def test_a4_is_deterministic(self):
        first = self._check(self._run(), "A4")["evidence"]
        second = self._check(self._run(), "A4")["evidence"]
        self.assertEqual(first["ci_low"], second["ci_low"])
        self.assertEqual(first["ci_high"], second["ci_high"])

    def test_a4_fails_when_replicates_have_empty_tiers(self):
        """Empty re-bootstrap tiers must fail A4 even when the CI endpoints match.

        One country per tier and a constant 0.5 share make every non-empty
        replicate give the same Delta, so the stored and re-bootstrapped CIs
        agree exactly; only the empty-tier condition can fail.
        """
        frame = pd.DataFrame(
            [
                {"year": 2019, "country": "A", "tier": "bottom", "gap": 1.0,
                 "g_material": 0.5},
                {"year": 2019, "country": "B", "tier": "middle", "gap": 1.0,
                 "g_material": 0.5},
                {"year": 2019, "country": "C", "tier": "top", "gap": 1.0,
                 "g_material": 0.5},
            ]
        )
        cfg = {
            "analysis": {
                "tercile_labels": ["bottom", "middle", "top"],
                "primary_group": "material",
                "bootstrap": {"ci": 0.95},
                "critic": {"rebootstrap_seed": 1},
            }
        }
        boot = {"delta_material": {"pooled": {"ci_low": 0.0, "ci_high": 0.0}}}
        ok, detail, evidence = rebootstrap_check(frame, boot, cfg)
        self.assertFalse(ok, detail)
        self.assertGreater(evidence["empty_replicates"], 0)
        self.assertLessEqual(abs(evidence["diff_low"]), 0.02)
        self.assertLessEqual(abs(evidence["diff_high"]), 0.02)
        self.assertIn("empty", detail.lower())

    # ------------------------------------------------------------------
    # A2
    # ------------------------------------------------------------------

    def test_placebo_fails_on_tier_correlated_frame(self):
        rows = []
        for year in (2018, 2019):
            rows.append(
                {"year": year, "country": f"C{year}b", "tier": "bottom",
                 "gap": 1.0, "g_material": 1.0}
            )
            rows.append(
                {"year": year, "country": f"C{year}t", "tier": "top",
                 "gap": 1.0, "g_material": 0.0}
            )
        frame = pd.DataFrame(rows)
        cfg = {
            "analysis": {
                "tercile_labels": ["bottom", "top"],
                "primary_group": "material",
                "bootstrap": {"ci": 0.95},
                "critic": {
                    "placebo_seed": 1,
                    "placebo_reps": 50,
                    "placebo_tolerance": 0.05,
                },
            }
        }
        ok, detail, evidence = placebo_check(frame, cfg)
        self.assertFalse(ok, detail)
        self.assertGreater(abs(evidence["placebo_delta"]), 0.05)


if __name__ == "__main__":
    unittest.main()
