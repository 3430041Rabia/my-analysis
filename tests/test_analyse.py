"""Analyse-stage tests on synthetic fixtures (generality plan step 9).

No raw files and no network are used: the config-driven tests write a small
synthetic panel and a TOML config into a temporary directory and run the real
``run_analyse``.  The golden-hash test reruns the full whr_gap pipeline with the
derived directory and the panel reader redirected into ``tempfile`` so
``data/derived`` and ``results/`` are never written to.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import my_analysis.analyse as analyse_module
import my_analysis.critic as critic_module
import my_analysis.load as load_module
from my_analysis.__main__ import main
from my_analysis.analyse import AnalyseError, run_analyse, split_benchmark

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "configs" / "whr_gap.toml"

# Pinned whr_gap hashes (generality_plan.md "Pinned outputs").
PINNED_DECOMPOSITION = "5A2303083DA95DDFE5CB3ACBF173222C11B1D98F10E20BBEA1336BCA32776B3E"
PINNED_TERCILE_SHARES = "4235B83B60A853637719BC3BFDF5D12A14C63598BFD67687375AF66EA07FEA42"
PINNED_PANEL = "0016FAB1B616F92959774A4CF1E12CEE0F2AD46675973D960F7F615078CD1640"

# Synthetic panel shape: 40 countries x 3 years, benchmark 2/year.  The tercile
# variable is "beta" (not the first component) and the primary group is
# "second" (not the first group).  Each country lands in a rotating tercile band
# per year, so a pooled tier always contains rows from ~all countries and the
# bootstrap cannot draw an empty tier.
N_COUNTRIES = 40
YEARS = (2030, 2031, 2032)
BENCH_SIZE = 2
YEAR_OFFSETS = {2030: 0, 2031: 13, 2032: 26}  # rotation per year
BENCH_SLOT = N_COUNTRIES - BENCH_SIZE  # slots >= BENCH_SLOT are benchmark rows


def _synthetic_panel() -> pd.DataFrame:
    """One row per (year, country); tier = ((i + offset) mod 40) band."""
    rows = []
    for year in YEARS:
        offset = YEAR_OFFSETS[year]
        for i in range(N_COUNTRIES):
            slot = (i + offset) % N_COUNTRIES
            country = f"c{i:02d}"
            if slot >= BENCH_SLOT:
                score = 100.0  # benchmark rows: top score that year
                beta = 0.30 + 0.01 * (i % 4)
            else:
                # Scrambled score (uncorrelated with the tercile variable) so a
                # bug that sorted on score instead of beta is caught.
                score = 1.0 + ((7 * i + 3 * year) % 89)
                if slot <= 12:
                    beta = 0.10 + 0.01 * slot  # bottom band, slots 0..12
                elif slot <= 24:
                    beta = 0.50 + 0.01 * (slot - 13)  # middle band
                else:
                    beta = 0.90 + 0.01 * (slot - 25)  # top band
            alpha = 0.5 * score + 0.01 * (i % 7)
            remainder = score - alpha - beta
            rows.append(
                {
                    "year": year,
                    "country": country,
                    "score": score,
                    "alpha": alpha,
                    "beta": beta,
                    "remainder": remainder,
                }
            )
    return pd.DataFrame(rows)


def _synthetic_config_text(panel_path: Path) -> str:
    return f"""\
[dataset]
name = "synthetic"
years = [{", ".join(str(y) for y in YEARS)}]
panel_path = "{panel_path.as_posix()}"

[expect]
panel_rows = {N_COUNTRIES * len(YEARS)}

[analysis]
outcome = "score"
components = ["alpha", "beta"]
benchmark_size = {BENCH_SIZE}
identity_tolerance = 1e-9
primary_group = "second"
tercile_variable = "beta"
tercile_labels = ["low", "mid", "high"]
remainder_group = "second"

[analysis.decision]
direction = "negative"
min_matching_years = 1

[analysis.bootstrap]
seed = 20261209
reps = 200
rng = "PCG64"
ci = 0.95

# Empty sensitivity list must be valid (generality decision 3 / addition (c)).

[analysis.groups]
first = ["alpha"]
second = ["beta", "remainder"]
"""


def _tier_codes(panel: pd.DataFrame) -> pd.DataFrame:
    """Independent re-derivation of assign_terciles on the synthetic panel."""
    frame = panel.sort_values(["year", "beta", "country"], kind="stable").copy()
    pos = frame.groupby("year").cumcount().to_numpy()
    n = frame.groupby("year")["beta"].transform("size").to_numpy()
    k1 = np.floor(n / 3.0 + 0.5).astype(np.int64)
    k2 = np.floor(2.0 * n / 3.0 + 0.5).astype(np.int64)
    frame["tier_code"] = np.where(pos < k1, 0, np.where(pos < k2, 1, 2))
    return frame


def _expected_shares_and_delta(panel: pd.DataFrame) -> dict[str, float]:
    """Independent shares/Delta recomputation (benchmark means, gap split)."""
    bench = panel.loc[panel.groupby("year")["score"].rank(ascending=False) <= BENCH_SIZE]
    nonbench = _tier_codes(panel.loc[panel.index.difference(bench.index)])
    means = bench.groupby("year")[["score", "alpha", "beta", "remainder"]].mean()
    work = nonbench.merge(means, on="year", suffixes=("", "_bm"))
    work["gap"] = work["score_bm"] - work["score"]
    work["g_first"] = work["alpha_bm"] - work["alpha"]
    work["g_second"] = (work["beta_bm"] - work["beta"]) + (
        work["remainder_bm"] - work["remainder"]
    )
    shares = {}
    for code in (0, 2):
        part = work.loc[work["tier_code"] == code]
        total = float(part["gap"].sum())
        shares[code] = {
            "s_first": float(part["g_first"].sum()) / total,
            "s_second": float(part["g_second"].sum()) / total,
        }
    return {
        "s_first_bottom": shares[0]["s_first"],
        "s_second_bottom": shares[0]["s_second"],
        "s_first_top": shares[2]["s_first"],
        "s_second_top": shares[2]["s_second"],
        "delta": shares[2]["s_second"] - shares[0]["s_second"],
    }


class ConfigDrivenAnalyseTests(unittest.TestCase):
    """run_analyse must read groups/terciles/labels/primary from the config."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="analyse-synth-"))
        panel_path = self.tmp / "panel.csv"
        _synthetic_panel().to_csv(panel_path, index=False, lineterminator="\n")
        config_path = self.tmp / "synthetic.toml"
        config_path.write_text(
            _synthetic_config_text(panel_path), encoding="utf-8", newline="\n"
        )
        self.config_path = config_path
        self.panel_path = panel_path

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_shares_and_delta_follow_config_not_position(self):
        run_dir = self.tmp / "run"
        run_dir.mkdir()
        # run_analyse appends its benchmark/tercile rows to the load stage's
        # row log; the synthetic fixture provides the header only.
        pd.DataFrame(
            columns=["step", "year", "n_before", "n_after", "n_removed", "reason"]
        ).to_csv(run_dir / "row_log.csv", index=False, lineterminator="\n")
        run_analyse(self.config_path, run_dir)

        shares = pd.read_csv(run_dir / "tercile_shares.csv")
        expected = _expected_shares_and_delta(_synthetic_panel())

        # Config-driven column names and labels (not gdp / bottom-middle-top).
        for column in ("s_first", "s_second", "s_beta", "mr_second"):
            self.assertIn(column, shares.columns)
        self.assertEqual(
            sorted(shares.loc[shares["scope"] == "pooled", "tercile"]),
            ["high", "low", "mid"],
        )
        pooled = shares.loc[shares["scope"] == "pooled"].set_index("tercile")
        # 13/12/13 nonbench rows per year -> 39/36/39 pooled.
        self.assertEqual(
            [int(pooled.loc[t, "n_rows"]) for t in ("low", "mid", "high")],
            [39, 36, 39],
        )

        for tier, key in (("low", "bottom"), ("high", "top")):
            for group in ("first", "second"):
                self.assertAlmostEqual(
                    float(pooled.loc[tier, f"s_{group}"]),
                    expected[f"s_{group}_{key}"],
                    places=12,
                    msg=f"pooled s_{group} [{tier}] must match the independent "
                    "recomputation",
                )

        with (run_dir / "bootstrap.json").open("r", encoding="utf-8") as fh:
            boot = json.load(fh)
        self.assertEqual(
            boot["delta_material"]["definition"],
            "s_second(top) - s_second(bottom)",
        )
        self.assertAlmostEqual(
            float(boot["delta_material"]["pooled"]["estimate"]),
            expected["delta"],
            places=12,
        )
        # The regression must bite: the two groups cannot share a share value,
        # so using group index 0 instead of the configured primary would fail.
        self.assertNotAlmostEqual(
            expected["s_second_bottom"], expected["s_first_bottom"], places=6
        )
        self.assertNotAlmostEqual(
            expected["s_second_top"], expected["s_first_top"], places=6
        )

    def test_direction_other_than_negative_raises(self):
        text = self.config_path.read_text(encoding="utf-8").replace(
            'direction = "negative"', 'direction = "positive"'
        )
        config_path = self.tmp / "positive.toml"
        config_path.write_text(text, encoding="utf-8", newline="\n")
        run_dir = self.tmp / "run-positive"
        run_dir.mkdir()
        with self.assertRaises(AnalyseError) as ctx:
            run_analyse(config_path, run_dir)
        self.assertIn("only direction = 'negative' is supported", str(ctx.exception))


class BoundaryGapTests(unittest.TestCase):
    """boundary_gap = benchmark min score - best non-benchmark score."""

    def test_known_gap_and_tie(self):
        frame = pd.DataFrame(
            {
                "year": [2030] * 5 + [2031] * 4,
                "country": ["a", "b", "c", "d", "e", "a", "b", "c", "d"],
                "score": [10.0, 9.0, 8.5, 7.0, 6.0, 10.0, 8.0, 8.0, 7.0],
            }
        )
        bench, nonbench, audit = split_benchmark(frame, 2)
        by_year = {int(row["year"]): row for row in audit}

        # 2030: benchmark min 9.0, best non-benchmark 8.5 -> gap 0.5, no tie.
        self.assertAlmostEqual(by_year[2030]["boundary_gap"], 0.5, places=12)
        self.assertIs(by_year[2030]["boundary_tie"], False)
        # 2031: benchmark min 8.0 (b wins the tie by country name), best
        # non-benchmark 8.0 (c) -> gap 0.0, tie.
        self.assertAlmostEqual(by_year[2031]["boundary_gap"], 0.0, places=12)
        self.assertIs(by_year[2031]["boundary_tie"], True)
        self.assertEqual(
            list(bench.loc[bench["year"] == 2031, "country"]), ["a", "b"]
        )
        self.assertEqual(
            list(nonbench.loc[nonbench["year"] == 2031, "country"]), ["c", "d"]
        )


class GoldenHashTests(unittest.TestCase):
    """A fresh whr_gap run must reproduce the three pinned SHA-256 values."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="analyse-golden-"))
        self.results = self.tmp / "results"
        self.derived = self.tmp / "derived"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _sha256(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest().upper()

    def test_whr_gap_run_reproduces_pinned_hashes(self):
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
            code = main(
                [
                    "run",
                    "--config",
                    str(CONFIG),
                    "--results-dir",
                    str(self.results),
                    "--run-id",
                    "golden",
                ]
            )
        self.assertEqual(code, 0)

        run_dir = self.results / "golden"
        self.assertEqual(
            self._sha256(run_dir / "decomposition.csv"), PINNED_DECOMPOSITION
        )
        self.assertEqual(
            self._sha256(run_dir / "tercile_shares.csv"), PINNED_TERCILE_SHARES
        )
        self.assertEqual(self._sha256(panel_path), PINNED_PANEL)


if __name__ == "__main__":
    unittest.main()
