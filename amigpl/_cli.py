"""
Command line interface for ``amigpl``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
import functools
import json
import sys

import click

from amigpl import _config, _lockfile, _pypi, _scan
from amigpl._licenses import (
    DEFAULT_DISALLOWED,
    UnknownLicense,
    expand_aliases,
)

if TYPE_CHECKING:
    from collections.abc import Iterable


_FORMATS = ("human", "json", "markdown")

_CONTEXT = dict(help_option_names=["--help", "-h"])


def _common_options(fn):
    """
    Apply the options shared between ``check`` and ``list``.
    """
    options = [
        click.option(
            "--disallow-license",
            "disallow",
            multiple=True,
            metavar="SPDX",
            help=(
                "Add a license to the disallow list. Accepts a single "
                "SPDX identifier (e.g. LGPL-3.0-only) or a family alias "
                "(GPL, LGPL, AGPL, EUPL, MPL, EPL, CDDL). Repeatable."
            ),
        ),
        click.option(
            "--allow-license",
            "allow",
            multiple=True,
            metavar="SPDX",
            help=(
                "Remove a license from the disallow list. Same syntax "
                "as --disallow-license. Applied after --disallow-license. "
                "Repeatable."
            ),
        ),
        click.option(
            "--ignore",
            "ignore",
            multiple=True,
            metavar="PACKAGE",
            help=(
                "Skip a specific package by name. Package names are "
                "compared canonically, so spelling differences "
                "(hyphens, underscores, case) don't matter. Repeatable."
            ),
        ),
        click.option(
            "--ignore-unknown/--no-ignore-unknown",
            default=None,
            help=(
                "Don't fail when a package has no parseable license "
                "metadata. Default: fail."
            ),
        ),
        click.option(
            "--format",
            "fmt",
            type=click.Choice(_FORMATS),
            default="human",
            show_default=True,
            help="Output format.",
        ),
        click.option(
            "--config",
            "config_path",
            type=click.Path(
                exists=True,
                dir_okay=False,
                path_type=Path,
            ),
            default=None,
            help=(
                "Path to a TOML file containing a [tool.amigpl] table. "
                "Defaults to the nearest pyproject.toml in or above the "
                "current directory."
            ),
        ),
    ]
    for option in reversed(options):
        fn = option(fn)
    return fn


class _DefaultGroup(click.Group):
    """
    A :class:`click.Group` that falls through to ``check`` by default.

    When the first argument looks like a flag for ``check`` (rather
    than a subcommand name or one of the group's own flags), we route
    everything to ``check``.  Non-flag arguments are left alone so
    click's normal "no such command" error — with its did-you-mean
    suggestions — still fires for typos like ``amigpl chek``.
    """

    _GROUP_FLAGS = frozenset({"-h", "--help", "--version"})

    def parse_args(self, ctx, args):
        if (
            args
            and args[0].startswith("-")
            and args[0] not in self._GROUP_FLAGS
        ):
            args = ["check", *args]
        return super().parse_args(ctx, args)


@click.group(
    cls=_DefaultGroup,
    context_settings=_CONTEXT,
    invoke_without_command=True,
)
@click.version_option(prog_name="amigpl")
@click.pass_context
def main(ctx: click.Context) -> None:
    """
    Tell me whether my dependencies are GPL (or other copyleft).

    With no subcommand, runs `check`: scans the currently installed
    environment and exits non-zero if any disallowed copyleft license
    is found.
    """
    if ctx.invoked_subcommand is None:
        ctx.invoke(check)


@main.command()
@_common_options
@click.pass_context
def check(
    ctx: click.Context,
    disallow: tuple[str, ...],
    allow: tuple[str, ...],
    ignore: tuple[str, ...],
    ignore_unknown: bool | None,
    fmt: str,
    config_path: Path | None,
) -> None:
    """Scan the installed environment and fail if any disallowed license is found."""  # noqa: E501
    settings = _settings(
        disallow=disallow,
        allow=allow,
        ignore=ignore,
        ignore_unknown=ignore_unknown,
        config_path=config_path,
    )
    results = _scan.scan(
        disallowed=settings.disallowed,
        ignored=settings.ignored,
        distributions=_distributions(ctx),
    )
    _render_check(results, fmt, settings.ignore_unknown)


@main.command(name="list")
@_common_options
@click.pass_context
def list_(
    ctx: click.Context,
    disallow: tuple[str, ...],
    allow: tuple[str, ...],
    ignore: tuple[str, ...],
    ignore_unknown: bool | None,
    fmt: str,
    config_path: Path | None,
) -> None:
    """
    List every installed package with its detected license and status.
    """
    settings = _settings(
        disallow=disallow,
        allow=allow,
        ignore=ignore,
        ignore_unknown=ignore_unknown,
        config_path=config_path,
    )
    results = _scan.scan(
        disallowed=settings.disallowed,
        ignored=settings.ignored,
        distributions=_distributions(ctx),
    )
    _render_list(results, fmt)


def _lockfile_options(fn):
    """Apply the path argument and PyPI-cache flag to lockfile commands."""
    decorators = [
        click.argument(
            "path",
            type=click.Path(exists=True, dir_okay=False, path_type=Path),
        ),
        click.option(
            "--pypi-cache/--no-pypi-cache",
            default=True,
            show_default=True,
            help=(
                "Cache PyPI responses on disk (in $XDG_CACHE_HOME/amigpl "
                "or ~/.cache/amigpl)."
            ),
        ),
    ]
    for decorator in reversed(decorators):
        fn = decorator(fn)
    return fn


@main.group(context_settings=_CONTEXT)
def lockfile() -> None:
    """
    Scan a lockfile (uv.lock or pylock.toml) instead of an installed env.

    Package license metadata is fetched from PyPI on demand, since
    lockfiles themselves don't carry it.  Responses are cached on disk
    to keep re-runs fast.
    """


@lockfile.command(name="check")
@_lockfile_options
@_common_options
@click.pass_context
def lockfile_check(
    ctx: click.Context,
    path: Path,
    pypi_cache: bool,
    disallow: tuple[str, ...],
    allow: tuple[str, ...],
    ignore: tuple[str, ...],
    ignore_unknown: bool | None,
    fmt: str,
    config_path: Path | None,
) -> None:
    """Scan a lockfile and fail if any disallowed license is found."""
    settings = _settings(
        disallow=disallow,
        allow=allow,
        ignore=ignore,
        ignore_unknown=ignore_unknown,
        config_path=config_path,
    )
    results = _scan_lockfile(ctx, path, settings, pypi_cache)
    _render_check(results, fmt, settings.ignore_unknown)


@lockfile.command(name="list")
@_lockfile_options
@_common_options
@click.pass_context
def lockfile_list(
    ctx: click.Context,
    path: Path,
    pypi_cache: bool,
    disallow: tuple[str, ...],
    allow: tuple[str, ...],
    ignore: tuple[str, ...],
    ignore_unknown: bool | None,
    fmt: str,
    config_path: Path | None,
) -> None:
    """List every package in a lockfile with its detected license."""
    settings = _settings(
        disallow=disallow,
        allow=allow,
        ignore=ignore,
        ignore_unknown=ignore_unknown,
        config_path=config_path,
    )
    results = _scan_lockfile(ctx, path, settings, pypi_cache)
    _render_list(results, fmt)


def _scan_lockfile(
    ctx: click.Context,
    path: Path,
    settings: _Settings,
    pypi_cache: bool,
) -> list[_scan.Result]:
    try:
        locked = _lockfile.parse(path)
    except (_lockfile.UnknownLockfileFormat, _lockfile.InvalidLockfile) as e:
        raise click.UsageError(str(e))

    resolver = _resolver(ctx, pypi_cache)
    try:
        records = [
            _scan.Record(
                name=pkg.name,
                version=pkg.version,
                license=resolver(pkg.name, pkg.version),
            )
            for pkg in locked
        ]
    except _pypi.PyPIError as error:
        raise click.ClickException(str(error))

    return _scan.scan_records(
        records,
        disallowed=settings.disallowed,
        ignored=settings.ignored,
    )


def _distributions(ctx: click.Context):
    """
    Return the iterable of distributions to scan.

    Tests inject their own via ``CliRunner.invoke(..., obj={...})``;
    in normal use ``ctx.obj`` is ``None`` and the scanner falls back to
    the active environment.
    """
    return (ctx.obj or {}).get("distributions")


def _resolver(ctx: click.Context, pypi_cache: bool):
    """
    Return the callable that maps ``(name, version)`` to a LicenseInfo.

    Tests inject a fake via ``ctx.obj["resolver"]`` (so we never have
    to hit the network); the default resolver fetches from PyPI.
    """
    injected = (ctx.obj or {}).get("resolver")
    if injected is not None:
        return injected
    cache_dir = _pypi.default_cache_dir() if pypi_cache else None
    return functools.partial(_pypi.fetch, cache_dir=cache_dir)


def _render_check(
    results: list[_scan.Result],
    fmt: str,
    ignore_unknown: bool,
) -> None:
    disallowed = [r for r in results if r.status == "disallowed"]
    unknown = [r for r in results if r.status == "unknown"]

    if fmt == "human":
        _write_check_human(disallowed, unknown, ignore_unknown)
    elif fmt == "json":
        _write_json(disallowed + unknown)
    else:
        _write_markdown(disallowed + unknown, mode="check")

    if disallowed:
        sys.exit(1)
    if unknown and not ignore_unknown:
        sys.exit(2)


def _render_list(results: list[_scan.Result], fmt: str) -> None:
    if fmt == "human":
        _write_list_human(results)
    elif fmt == "json":
        _write_json(results)
    else:
        _write_markdown(results, mode="list")


class _Settings:
    """
    The reconciled configuration for one CLI invocation.
    """

    def __init__(
        self,
        disallowed: frozenset[str],
        ignored: frozenset[str],
        ignore_unknown: bool,
    ):
        self.disallowed = disallowed
        self.ignored = ignored
        self.ignore_unknown = ignore_unknown


def _settings(
    disallow: tuple[str, ...],
    allow: tuple[str, ...],
    ignore: tuple[str, ...],
    ignore_unknown: bool | None,
    config_path: Path | None,
) -> _Settings:
    if config_path is None:
        config_path = _config.discover(Path.cwd())
    config = (
        _config.load(config_path)
        if config_path is not None
        else _config.Config()
    )

    combined_disallow = (*config.disallow, *disallow)
    combined_allow = (*config.allow, *allow)
    combined_ignore = (*config.ignore, *ignore)
    final_ignore_unknown = (
        ignore_unknown
        if ignore_unknown is not None
        else (config.ignore_unknown or False)
    )

    try:
        disallowed = DEFAULT_DISALLOWED | expand_aliases(combined_disallow)
        disallowed -= expand_aliases(combined_allow)
    except UnknownLicense as error:
        raise click.UsageError(str(error))

    return _Settings(
        disallowed=disallowed,
        ignored=frozenset(combined_ignore),
        ignore_unknown=final_ignore_unknown,
    )


def _write_check_human(
    disallowed: list[_scan.Result],
    unknown: list[_scan.Result],
    ignore_unknown: bool,
) -> None:
    if not disallowed and (not unknown or ignore_unknown):
        click.echo("No disallowed copyleft licenses found.")
        return

    if disallowed:
        click.echo("Disallowed copyleft licenses found:")
        for result in disallowed:
            click.echo(
                f"  {result.name} {result.version}: "
                f"{result.license.display()}",
            )

    if unknown and not ignore_unknown:
        if disallowed:
            click.echo("")
        click.echo("Packages with no parseable license:")
        for result in unknown:
            click.echo(
                f"  {result.name} {result.version}: "
                f"{result.license.display()}",
            )


def _write_list_human(results: Iterable[_scan.Result]) -> None:
    results = list(results)
    if not results:
        click.echo("(no packages installed)")
        return
    name_width = max(len(r.name) for r in results)
    version_width = max(len(r.version) for r in results)
    status_width = max(len(r.status) for r in results)
    for result in results:
        click.echo(
            f"{result.name:<{name_width}}  "
            f"{result.version:<{version_width}}  "
            f"{result.status:<{status_width}}  "
            f"{result.license.display()}",
        )


def _write_json(results: Iterable[_scan.Result]) -> None:
    payload = [
        {
            "name": result.name,
            "version": result.version,
            "status": result.status,
            "license": {
                "expression": result.license.expression,
                "classifiers": list(result.license.classifiers),
                "raw": result.license.raw_license,
            },
        }
        for result in results
    ]
    click.echo(json.dumps(payload, indent=2))


def _write_markdown(
    results: Iterable[_scan.Result],
    mode: str,
) -> None:
    results = list(results)
    if mode == "check" and not results:
        click.echo("**No disallowed copyleft licenses found.**")
        return
    if not results:
        click.echo("_(no packages installed)_")
        return

    click.echo("| Package | Version | Status | License |")
    click.echo("| --- | --- | --- | --- |")
    for result in results:
        click.echo(
            f"| {result.name} | {result.version} | "
            f"{result.status} | {result.license.display()} |",
        )
