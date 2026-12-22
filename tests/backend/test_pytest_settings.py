"""Tests of the pytest settings in backend/pyproject.toml (WBS-10.5, #222)."""


def test_a_hanging_test_prints_the_stacks_of_all_threads(pytestconfig) -> None:
    """After 120 s, pytest prints where each thread waits. The test keeps running."""
    assert float(pytestconfig.getini("faulthandler_timeout")) == 120
