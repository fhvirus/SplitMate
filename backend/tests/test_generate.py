"""Smoke test for db/seed/generate.py (the 1M-row benchmark generator).

Runs it small, with every rule trigger on: the deferred R1/R2/R7 checks at each
batch COMMIT are the real assertions, so bad generated money data fails here.
"""

import os
import subprocess
import sys
from pathlib import Path

from .conftest import DB_DIR, TEST_URL

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_generator_output_passes_all_rules(db):
    result = subprocess.run(
        [sys.executable, str(DB_DIR / "seed" / "generate.py"),
         "--users", "6", "--groups", "3", "--expenses", "200", "--batch-size", "100"],
        env={**os.environ, "DATABASE_URL": TEST_URL, "PYTHONPATH": str(BACKEND_DIR)},
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    n = db.execute("SELECT (SELECT count(*) FROM expenses) AS expenses, (SELECT count(*) FROM debt_items) AS debts,"
                   " (SELECT count(*) FROM repayments) AS repayments").fetchone()
    assert n["expenses"] == 200
    assert n["debts"] > 0 and n["repayments"] > 0
