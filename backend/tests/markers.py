"""Markers shared by test files."""

import pytest

# Spec tests describe endpoints that are not built yet.
# strict=True: once the endpoint works, the test "unexpectedly passes" and
# FAILS the run. That's the reminder to delete the @spec line above it.
spec = pytest.mark.xfail(strict=True, reason="endpoint not built yet (remove @spec when it is)")
