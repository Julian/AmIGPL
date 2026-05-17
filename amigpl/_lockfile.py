"""
Parse uv.lock and PEP 751 (pylock.toml) into (name, version) records.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
import tomllib

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, order=True)
class Locked:
    """
    One package pinned by a lockfile.
    """

    name: str
    version: str


class UnknownLockfileFormat(ValueError):
    """
    Raised when a path doesn't look like a lockfile we know how to read.
    """


class InvalidLockfile(ValueError):
    """
    Raised when a recognized lockfile is malformed.
    """


def parse(path: Path) -> list[Locked]:
    """
    Parse ``path`` and return its pinned packages.

    The format is auto-detected from the filename: ``uv.lock`` for uv's
    native format, and ``pylock.toml`` (or ``pylock.<name>.toml``) for
    `PEP 751 <https://peps.python.org/pep-0751/>`_.

    Packages without a concrete pinned version (typically the project
    being locked itself, or VCS / local-directory entries) are skipped
    — there's nothing to look up for them.
    """
    name = path.name
    if name == "uv.lock":
        return _parse_uv(path)
    if name.startswith("pylock.") and name.endswith(".toml"):
        # Covers both "pylock.toml" and "pylock.<group>.toml".
        return _parse_pep_751(path)
    raise UnknownLockfileFormat(
        f"unrecognized lockfile name: {name!r} "
        "(expected 'uv.lock' or 'pylock.toml' / 'pylock.<name>.toml')",
    )


def _parse_uv(path: Path) -> list[Locked]:
    data = _load_toml(path)
    packages = data.get("package", [])
    if not isinstance(packages, list):
        raise InvalidLockfile(f"{path}: 'package' must be an array of tables")
    return _collect(packages, path)


def _parse_pep_751(path: Path) -> list[Locked]:
    data = _load_toml(path)
    packages = data.get("packages", [])
    if not isinstance(packages, list):
        raise InvalidLockfile(f"{path}: 'packages' must be an array of tables")
    return _collect(packages, path)


def _collect(packages: list, path: Path) -> list[Locked]:
    # uv.lock may list the same (name, version) under several markers;
    # the set collapses those duplicates.
    locked: set[Locked] = set()
    for entry in packages:
        if not isinstance(entry, dict):
            raise InvalidLockfile(
                f"{path}: each package entry must be a table",
            )
        name = entry.get("name")
        version = entry.get("version")
        if not isinstance(name, str):
            raise InvalidLockfile(
                f"{path}: package entry is missing a string 'name'",
            )
        if not isinstance(version, str):
            # Packages locked from VCS, local paths, or the project
            # itself can omit version.  Nothing to look up.
            continue
        locked.add(Locked(name=name, version=version))
    return sorted(locked)


def _load_toml(path: Path) -> dict:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except tomllib.TOMLDecodeError as error:
        raise InvalidLockfile(f"{path}: not valid TOML: {error}")
