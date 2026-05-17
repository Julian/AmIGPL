"""
Tests for ``amigpl._cli``.

We exercise the CLI through :class:`click.testing.CliRunner`, injecting
a fake list of distributions via ``obj={"distributions": [...]}`` so
the scan sees a known dependency tree rather than the host environment.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent
import json

from click.testing import CliRunner
import pytest

from amigpl import _cli
from amigpl._licenses import LicenseInfo
from amigpl._pypi import PyPIError
from amigpl.tests._fakes import FakeDistribution


@pytest.fixture
def runner():
    return CliRunner()


def _invoke(runner, args, distributions=()):
    """
    Run the CLI with a fixed set of distributions stood in for the env.
    """
    return runner.invoke(
        _cli.main,
        args,
        obj={"distributions": list(distributions)},
    )


def test_clean_env_exits_zero(runner):
    result = _invoke(
        runner,
        [],
        [
            FakeDistribution("safe", "1.0", license_expression="MIT"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "No disallowed copyleft licenses found." in result.output


def test_disallowed_exits_one(runner):
    result = _invoke(
        runner,
        [],
        [
            FakeDistribution(
                "copyleft",
                "1.0",
                license_expression="GPL-3.0-only",
            ),
        ],
    )
    assert result.exit_code == 1
    assert "Disallowed copyleft licenses found" in result.output
    assert "copyleft 1.0: GPL-3.0-only" in result.output


def test_unknown_exits_two_by_default(runner):
    result = _invoke(runner, [], [FakeDistribution("mystery", "1.0")])
    assert result.exit_code == 2
    assert "Packages with no parseable license" in result.output


def test_ignore_unknown_flag_suppresses_unknown(runner):
    result = _invoke(
        runner,
        ["--ignore-unknown"],
        [FakeDistribution("mystery", "1.0")],
    )
    assert result.exit_code == 0
    assert "No disallowed" in result.output


def test_both_disallowed_and_unknown_exit_one_not_two(runner):
    """
    Disallowed wins: exit 1, even if there are also unknowns.
    """
    result = _invoke(
        runner,
        [],
        [
            FakeDistribution("a", "1", license_expression="GPL-3.0-only"),
            FakeDistribution("mystery", "1"),
        ],
    )
    assert result.exit_code == 1
    assert "copyleft licenses found" in result.output
    assert "Packages with no parseable license" in result.output


def test_ignore_package(runner):
    result = _invoke(
        runner,
        ["--ignore", "copyleft"],
        [
            FakeDistribution(
                "copyleft",
                "1.0",
                license_expression="GPL-3.0-only",
            ),
        ],
    )
    assert result.exit_code == 0, result.output


def test_disallow_license_extends_default(runner):
    dists = [
        FakeDistribution("weakly", "1.0", license_expression="LGPL-3.0-only"),
    ]
    clean = _invoke(runner, [], dists)
    assert clean.exit_code == 0
    flagged = _invoke(runner, ["--disallow-license", "LGPL"], dists)
    assert flagged.exit_code == 1
    assert "LGPL-3.0-only" in flagged.output


def test_allow_license_unflags_default(runner):
    result = _invoke(
        runner,
        ["--allow-license", "GPL-3.0-only"],
        [FakeDistribution("g", "1", license_expression="GPL-3.0-only")],
    )
    assert result.exit_code == 0, result.output


def test_invalid_license_alias_is_a_usage_error(runner):
    result = _invoke(runner, ["--disallow-license", "bogus-license"], [])
    assert result.exit_code != 0
    assert "bogus-license" in result.output


def test_format_json(runner):
    result = _invoke(
        runner,
        ["--format", "json"],
        [
            FakeDistribution("a", "1.0", license_expression="GPL-3.0-only"),
        ],
    )
    assert result.exit_code == 1
    assert json.loads(result.output) == [
        {
            "name": "a",
            "version": "1.0",
            "status": "disallowed",
            "license": {
                "expression": "GPL-3.0-only",
                "classifiers": [],
                "raw": None,
            },
        },
    ]


def test_format_markdown(runner):
    result = _invoke(
        runner,
        ["--format", "markdown"],
        [
            FakeDistribution("a", "1.0", license_expression="GPL-3.0-only"),
        ],
    )
    assert result.exit_code == 1
    assert "| Package | Version | Status | License |" in result.output
    assert "| a | 1.0 | disallowed | GPL-3.0-only |" in result.output


def test_format_markdown_clean(runner):
    result = _invoke(
        runner,
        ["--format", "markdown"],
        [
            FakeDistribution("a", "1", license_expression="MIT"),
        ],
    )
    assert result.exit_code == 0
    assert "**No disallowed copyleft licenses found.**" in result.output


def test_help(runner):
    result = runner.invoke(_cli.main, ["--help"])
    assert result.exit_code == 0
    assert "check" in result.output
    assert "list" in result.output


def test_unknown_subcommand_does_not_silently_route_to_check(runner):
    """
    Typos like ``amigpl chek`` should surface a "no such command"
    error rather than being silently rerouted as ``amigpl check chek``.
    """
    result = runner.invoke(_cli.main, ["chek"])
    assert result.exit_code != 0
    assert "chek" in result.output


def test_explicit_check_subcommand(runner):
    result = _invoke(
        runner,
        ["check"],
        [FakeDistribution("a", "1", license_expression="MIT")],
    )
    assert result.exit_code == 0


class TestListCommand:
    def test_human(self, runner):
        result = _invoke(
            runner,
            ["list"],
            [
                FakeDistribution("a", "1", license_expression="MIT"),
                FakeDistribution("b", "2", license_expression="GPL-3.0-only"),
                FakeDistribution("c", "3"),
            ],
        )
        assert result.exit_code == 0, result.output
        assert "a" in result.output
        assert "ok" in result.output
        assert "disallowed" in result.output
        assert "unknown" in result.output

    def test_empty(self, runner):
        result = _invoke(runner, ["list"], [])
        assert result.exit_code == 0
        assert "(no packages installed)" in result.output

    def test_json(self, runner):
        result = _invoke(
            runner,
            ["list", "--format", "json"],
            [
                FakeDistribution("a", "1", license_expression="MIT"),
            ],
        )
        assert result.exit_code == 0
        payload = json.loads(result.output)
        assert payload[0]["name"] == "a"
        assert payload[0]["status"] == "ok"

    def test_markdown(self, runner):
        result = _invoke(
            runner,
            ["list", "--format", "markdown"],
            [
                FakeDistribution("a", "1", license_expression="MIT"),
            ],
        )
        assert result.exit_code == 0
        assert "| Package" in result.output
        assert "| a | 1 | ok | MIT |" in result.output

    def test_markdown_empty(self, runner):
        result = _invoke(runner, ["list", "--format", "markdown"], [])
        assert result.exit_code == 0
        assert "_(no packages installed)_" in result.output


class TestConfigFile:
    def test_pyproject_picked_up_from_cwd(self, runner):
        with runner.isolated_filesystem() as fs:
            (Path(fs) / "pyproject.toml").write_text(
                dedent("""
                [tool.amigpl]
                ignore = ["copyleft"]
            """)
            )
            result = _invoke(
                runner,
                [],
                [
                    FakeDistribution(
                        "copyleft",
                        "1.0",
                        license_expression="GPL-3.0-only",
                    ),
                ],
            )
        assert result.exit_code == 0, result.output

    def test_explicit_config_path(self, runner, tmp_path):
        config = tmp_path / "other.toml"
        config.write_text(
            dedent("""
            [tool.amigpl]
            ignore-unknown = true
        """)
        )
        result = _invoke(
            runner,
            ["--config", str(config)],
            [FakeDistribution("mystery", "1")],
        )
        assert result.exit_code == 0

    def test_cli_disallow_combines_with_config(self, runner, tmp_path):
        config = tmp_path / "extra.toml"
        config.write_text(
            dedent("""
            [tool.amigpl]
            disallow-license = ["LGPL"]
        """)
        )
        result = _invoke(
            runner,
            ["--config", str(config)],
            [FakeDistribution("g", "1", license_expression="LGPL-3.0-only")],
        )
        assert result.exit_code == 1

    def test_cli_allow_overrides_config_default_disallow(
        self,
        runner,
        tmp_path,
    ):
        config = tmp_path / "permit.toml"
        config.write_text(
            dedent("""
            [tool.amigpl]
            allow-license = ["GPL-3.0-only"]
        """)
        )
        result = _invoke(
            runner,
            ["--config", str(config)],
            [FakeDistribution("g", "1", license_expression="GPL-3.0-only")],
        )
        assert result.exit_code == 0


# Tests for the `lockfile` subcommand group.


def _make_lockfile(tmp_path, *packages):
    path = tmp_path / "uv.lock"
    body = "\n".join(
        dedent(f"""
            [[package]]
            name = "{name}"
            version = "{version}"
        """)
        for name, version in packages
    )
    path.write_text(body)
    return path


def _fake_resolver(mapping):
    """
    A resolver callable backed by an in-memory ``(name, version)`` map.

    Returns a LicenseInfo with no metadata if nothing is mapped, which
    causes the package to be classified as ``"unknown"``.
    """
    empty = LicenseInfo(expression=None, classifiers=(), raw_license=None)

    def resolve(name, version):
        return mapping.get((name, version), empty)

    return resolve


class TestLockfileCommands:
    def test_check_passes_when_all_permissive(self, runner, tmp_path):
        lockfile = _make_lockfile(
            tmp_path,
            ("click", "8.3.3"),
            ("rich", "13.7.0"),
        )
        resolver = _fake_resolver(
            {
                ("click", "8.3.3"): LicenseInfo(
                    expression="BSD-3-Clause",
                    classifiers=(),
                    raw_license=None,
                ),
                ("rich", "13.7.0"): LicenseInfo(
                    expression="MIT",
                    classifiers=(),
                    raw_license=None,
                ),
            },
        )
        result = runner.invoke(
            _cli.main,
            ["lockfile", "check", str(lockfile)],
            obj={"resolver": resolver},
        )
        assert result.exit_code == 0, result.output

    def test_check_fails_on_copyleft(self, runner, tmp_path):
        lockfile = _make_lockfile(tmp_path, ("evil", "1.0"))
        resolver = _fake_resolver(
            {
                ("evil", "1.0"): LicenseInfo(
                    expression="GPL-3.0-only",
                    classifiers=(),
                    raw_license=None,
                ),
            },
        )
        result = runner.invoke(
            _cli.main,
            ["lockfile", "check", str(lockfile)],
            obj={"resolver": resolver},
        )
        assert result.exit_code == 1
        assert "evil 1.0: GPL-3.0-only" in result.output

    def test_list_renders_every_package(self, runner, tmp_path):
        lockfile = _make_lockfile(tmp_path, ("a", "1"), ("b", "2"))
        resolver = _fake_resolver(
            {
                ("a", "1"): LicenseInfo(
                    expression="MIT",
                    classifiers=(),
                    raw_license=None,
                ),
            },
        )
        result = runner.invoke(
            _cli.main,
            ["lockfile", "list", str(lockfile)],
            obj={"resolver": resolver},
        )
        assert result.exit_code == 0, result.output
        assert "a" in result.output
        assert "b" in result.output
        assert "unknown" in result.output  # b had no resolver entry

    def test_unknown_lockfile_format_is_usage_error(self, runner, tmp_path):
        path = tmp_path / "requirements.txt"
        path.write_text("click==8\n")
        result = runner.invoke(
            _cli.main,
            ["lockfile", "check", str(path)],
            obj={},
        )
        assert result.exit_code != 0
        assert "requirements.txt" in result.output

    def test_invalid_lockfile_is_usage_error(self, runner, tmp_path):
        path = tmp_path / "uv.lock"
        path.write_text('package = "oops"\n')
        result = runner.invoke(
            _cli.main,
            ["lockfile", "check", str(path)],
            obj={},
        )
        assert result.exit_code != 0
        assert "must be an array" in result.output

    def test_pypi_error_surfaces(self, runner, tmp_path):
        lockfile = _make_lockfile(tmp_path, ("a", "1"))

        def boom(name, version):
            raise PyPIError(f"network is down for {name}")

        result = runner.invoke(
            _cli.main,
            ["lockfile", "check", str(lockfile)],
            obj={"resolver": boom},
        )
        assert result.exit_code != 0
        assert "network is down for a" in result.output

    def test_format_json(self, runner, tmp_path):
        lockfile = _make_lockfile(tmp_path, ("a", "1"))
        resolver = _fake_resolver(
            {
                ("a", "1"): LicenseInfo(
                    expression="GPL-3.0-only",
                    classifiers=(),
                    raw_license=None,
                ),
            },
        )
        result = runner.invoke(
            _cli.main,
            ["lockfile", "check", str(lockfile), "--format", "json"],
            obj={"resolver": resolver},
        )
        assert result.exit_code == 1
        assert '"name": "a"' in result.output
        assert '"status": "disallowed"' in result.output

    def test_list_format_markdown(self, runner, tmp_path):
        lockfile = _make_lockfile(tmp_path, ("a", "1"))
        resolver = _fake_resolver(
            {
                ("a", "1"): LicenseInfo(
                    expression="MIT",
                    classifiers=(),
                    raw_license=None,
                ),
            },
        )
        result = runner.invoke(
            _cli.main,
            ["lockfile", "list", str(lockfile), "--format", "markdown"],
            obj={"resolver": resolver},
        )
        assert result.exit_code == 0
        assert "| a | 1 | ok | MIT |" in result.output

    def test_no_resolver_in_obj_falls_through_to_default(
        self,
        runner,
        tmp_path,
    ):
        """
        When ``ctx.obj`` has no ``resolver``, the CLI builds the default
        PyPI-backed one.  We only verify wiring — the lockfile here is
        empty, so the default resolver is never actually invoked.
        """
        path = tmp_path / "uv.lock"
        path.write_text("")
        result = runner.invoke(
            _cli.main,
            ["lockfile", "list", str(path)],
            obj={},
        )
        assert result.exit_code == 0, result.output

    def test_no_pypi_cache_flag(self, runner, tmp_path):
        """
        ``--no-pypi-cache`` reaches the resolver-construction path even
        though we override the resolver — covers that branch of
        ``_resolver``.
        """
        path = tmp_path / "uv.lock"
        path.write_text("")
        result = runner.invoke(
            _cli.main,
            ["lockfile", "list", str(path), "--no-pypi-cache"],
            obj={},
        )
        assert result.exit_code == 0
