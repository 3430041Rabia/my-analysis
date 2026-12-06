"""Load-stage tests that need a temporary raw file (data/raw is never touched)."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from my_analysis.load import read_raw


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


class BomTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="load-test-"))

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_read_raw_accepts_utf8_bom(self):
        """A raw CSV that starts with a UTF-8 BOM loads with clean headers."""
        path = self.tmp / "2001.csv"
        path.write_text(
            "Country,Score,GDP\nFinland,7.5,1.2\n",
            encoding="utf-8-sig",
        )
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))

        cfg = {
            "dataset": {
                "raw_dir": str(self.tmp),
                "files": [
                    {
                        "year": 2001,
                        "file": path.name,
                        "rows": 1,
                        "sha256": _sha256(path),
                    }
                ],
            },
            "columns": {
                "2001": {
                    "country_raw": "Country",
                    "score": "Score",
                    "gdp": "GDP",
                }
            },
            "unused_columns": {"2001": []},
            "analysis": {"outcome": "score", "components": ["gdp"]},
        }

        raw, inputs = read_raw(cfg, [])

        self.assertEqual(len(raw), 1)
        self.assertEqual(raw.loc[0, "country_raw"], "Finland")
        self.assertFalse(raw.loc[0, "country_raw"].startswith("\ufeff"))
        self.assertEqual(int(raw.loc[0, "year"]), 2001)
        self.assertEqual(float(raw.loc[0, "score"]), 7.5)
        self.assertEqual(inputs[0]["rows"], 1)
        self.assertEqual(inputs[0]["sha256"], _sha256(path))


if __name__ == "__main__":
    unittest.main()
