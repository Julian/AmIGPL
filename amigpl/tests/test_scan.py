"""
Tests for ``amigpl._scan``.
"""

from amigpl import _scan
from amigpl._licenses import DEFAULT_DISALLOWED
from amigpl.tests._fakes import FakeDistribution


def test_scan_classifies_each_distribution():
    dists = [
        FakeDistribution("safe-pkg", "1.0", license_expression="MIT"),
        FakeDistribution(
            "copyleft-pkg",
            "2.0",
            license_expression="GPL-3.0-only",
        ),
        FakeDistribution("mystery-pkg", "0.1"),
    ]
    results = _scan.scan(DEFAULT_DISALLOWED, distributions=dists)
    by_name = {r.name: r for r in results}
    assert by_name["safe-pkg"].status == "ok"
    assert by_name["copyleft-pkg"].status == "disallowed"
    assert by_name["mystery-pkg"].status == "unknown"


def test_scan_ignores_named_packages_regardless_of_license():
    dists = [
        FakeDistribution(
            "copyleft-pkg",
            "2.0",
            license_expression="GPL-3.0-only",
        ),
    ]
    results = _scan.scan(
        DEFAULT_DISALLOWED,
        ignored=frozenset({"copyleft_pkg"}),  # canonicalized form
        distributions=dists,
    )
    assert [(r.name, r.status) for r in results] == [
        ("copyleft-pkg", "ignored"),
    ]


def test_scan_sorts_by_canonical_name():
    dists = [
        FakeDistribution("Zebra", "1"),
        FakeDistribution("apple", "1"),
        FakeDistribution("Banana", "1"),
    ]
    results = _scan.scan(DEFAULT_DISALLOWED, distributions=dists)
    assert [r.name for r in results] == ["apple", "Banana", "Zebra"]


def test_scan_defaults_to_active_environment():
    """
    With no ``distributions`` argument, scan reads the real env.

    We don't assert on the contents — the env varies — only that the
    call succeeds and gives back a list of :class:`_scan.Result`.
    """
    results = _scan.scan(DEFAULT_DISALLOWED)
    assert isinstance(results, list)
    assert all(isinstance(r, _scan.Result) for r in results)
