"""
Load [tool.amigpl] configuration from a pyproject.toml.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
import tomllib

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class Config:
    """
    Project-level configuration drawn from ``[tool.amigpl]``.

    All fields are optional; absent keys leave the corresponding CLI
    behavior at its default.
    """

    disallow: tuple[str, ...] = ()
    allow: tuple[str, ...] = ()
    ignore: tuple[str, ...] = ()
    ignore_unknown: bool | None = None


_VALID_KEYS = frozenset(
    {
        "disallow-license",
        "allow-license",
        "ignore",
        "ignore-unknown",
    }
)


def load(path: Path) -> Config:
    """
    Read ``[tool.amigpl]`` from a TOML file at ``path``.

    Returns an empty :class:`Config` if the file has no ``[tool.amigpl]``
    table.  Raises :class:`InvalidConfig` if it contains unknown keys or
    values of the wrong type, so that typos surface immediately instead
    of silently doing nothing.
    """
    with path.open("rb") as file:
        data = tomllib.load(file)

    section = data.get("tool", {}).get("amigpl")
    if section is None:
        return Config()
    if not isinstance(section, dict):
        raise InvalidConfig(
            f"[tool.amigpl] in {path} must be a table",
        )

    unknown = set(section) - _VALID_KEYS
    if unknown:
        raise InvalidConfig(
            f"unknown key(s) in [tool.amigpl] in {path}: "
            f"{', '.join(sorted(unknown))}",
        )

    return Config(
        disallow=_string_list(section, "disallow-license", path),
        allow=_string_list(section, "allow-license", path),
        ignore=_string_list(section, "ignore", path),
        ignore_unknown=_optional_bool(section, "ignore-unknown", path),
    )


def discover(start: Path) -> Path | None:
    """
    Walk upward from ``start`` looking for a ``pyproject.toml``.

    Returns the first one found, or ``None`` if we hit the filesystem
    root without finding any.
    """
    for directory in (start, *start.parents):
        candidate = directory / "pyproject.toml"
        if candidate.is_file():
            return candidate
    return None


class InvalidConfig(ValueError):
    """
    Raised when a ``[tool.amigpl]`` table is malformed.
    """


def _string_list(
    section: dict,
    key: str,
    path: Path,
) -> tuple[str, ...]:
    value = section.get(key, [])
    if not isinstance(value, list) or not all(
        isinstance(v, str) for v in value
    ):
        raise InvalidConfig(
            f"[tool.amigpl].{key} in {path} must be a list of strings",
        )
    return tuple(value)


def _optional_bool(
    section: dict,
    key: str,
    path: Path,
) -> bool | None:
    if key not in section:
        return None
    value = section[key]
    if not isinstance(value, bool):
        raise InvalidConfig(
            f"[tool.amigpl].{key} in {path} must be a boolean",
        )
    return value
