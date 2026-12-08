"""Database rules (R1-R10, CHECKs, views): runs db/tests/consistency_test.sql.

Each expect_ok / expect_fail case in that file becomes one pytest test, so a
broken rule shows up by name. The SQL file is the source of truth; add cases there.
"""

import pytest

from .conftest import CONSISTENCY_RESULTS, consistency_cases

CASES = consistency_cases()


def test_every_case_reported():
    assert len(CONSISTENCY_RESULTS) == len(CASES), CONSISTENCY_RESULTS


@pytest.mark.parametrize("index,label", list(enumerate(CASES)), ids=CASES)
def test_rule(index, label):
    result = CONSISTENCY_RESULTS[index]
    assert result.startswith("PASS  " + label), result
