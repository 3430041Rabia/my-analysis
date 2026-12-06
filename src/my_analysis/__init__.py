"""WHR happiness-gap analysis package.

The command line lives in ``__main__`` so that both entry points work:

    uv run python -m my_analysis run --config configs/whr_gap.toml
    uv run my-analysis run --config configs/whr_gap.toml
"""

from __future__ import annotations

import sys


def main() -> None:
    """Console-script entry point (``my-analysis``); delegates to the module CLI."""
    from .__main__ import main as _main

    sys.exit(_main())


__all__ = ["main"]
