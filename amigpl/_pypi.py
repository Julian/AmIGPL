"""
Fetch package license metadata from PyPI's JSON API.
"""

from __future__ import annotations

from email.message import Message
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import json
import os

from amigpl._licenses import LicenseInfo, extract

if TYPE_CHECKING:
    from collections.abc import Mapping
    from importlib.metadata import PackageMetadata


_DEFAULT_TIMEOUT = 30.0
_USER_AGENT = "amigpl (+https://github.com/Julian/AmIGPL)"


class PyPIError(Exception):
    """
    Raised when PyPI metadata can't be retrieved for a package.
    """


class HTTPGetter(Protocol):
    """
    The minimal HTTP-GET shape :func:`fetch` needs.

    Production uses :func:`_http_get_json`, which goes to PyPI; tests
    pass in a callable that returns canned JSON.
    """

    def __call__(self, url: str, *, timeout: float) -> dict: ...


def default_cache_dir(env: Mapping[str, str] | None = None) -> Path:
    """
    Where to store cached PyPI responses by default.

    Follows the XDG cache spec on Unix; falls back to ``~/.cache/amigpl``.
    ``env`` defaults to :data:`os.environ`; tests pass a fixed mapping.
    """
    if env is None:
        env = os.environ
    xdg = env.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "amigpl" / "pypi"


def fetch(
    name: str,
    version: str,
    *,
    cache_dir: Path | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
    http_get: HTTPGetter | None = None,
) -> LicenseInfo:
    """
    Look up a specific ``name``/``version`` on PyPI and extract license info.

    Caches the raw JSON response on disk so a re-run doesn't have to
    re-fetch.  Pass ``cache_dir=None`` to disable the cache, or an
    explicit path to opt in to a particular directory.  ``http_get``
    overrides the network call; the default goes to ``pypi.org``.
    """
    if cache_dir is not None:
        cached = _read_cache(cache_dir, name, version)
        if cached is not None:
            return extract(_to_metadata(cached))

    getter = http_get or _http_get_json
    payload = getter(_pypi_url(name, version), timeout=timeout)

    if cache_dir is not None:
        _write_cache(cache_dir, name, version, payload)

    return extract(_to_metadata(payload))


def _pypi_url(name: str, version: str) -> str:
    return (
        f"https://pypi.org/pypi/{quote(name, safe='')}/"
        f"{quote(version, safe='')}/json"
    )


def _http_get_json(url: str, *, timeout: float) -> dict:  # pragma: no cover
    # Excluded from coverage: this is the only code path that actually
    # opens a socket, and exercising it would mean either monkey-patching
    # urllib (which we don't do) or hitting pypi.org from a test (which
    # we also don't do).  All callers receive an HTTPGetter they can
    # substitute; ``fetch`` is tested through that seam.
    request = Request(url, headers={"User-Agent": _USER_AGENT})  # noqa: S310
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.load(response)
    except HTTPError as error:
        raise PyPIError(
            f"PyPI returned HTTP {error.code} for {url}",
        )
    except URLError as error:
        raise PyPIError(f"could not reach PyPI ({url}): {error.reason}")
    except json.JSONDecodeError as error:
        raise PyPIError(f"PyPI returned malformed JSON for {url}: {error}")


def _to_metadata(payload: dict) -> PackageMetadata:
    """
    Adapt PyPI's JSON shape to a ``METADATA``-compatible ``Message``.

    Lets the existing :func:`amigpl._licenses.extract` machinery do the
    actual parsing without caring where the metadata came from.  The
    ``cast`` is honest: ``Message`` *is* what ``importlib.metadata``
    hands you at runtime — the protocol stubs just spell ``__contains__``
    with a different parameter name.
    """
    info = payload.get("info") or {}
    message = Message()
    if "name" in info:
        message["Name"] = info["name"]
    if "version" in info:
        message["Version"] = info["version"]
    if info.get("license_expression"):
        message["License-Expression"] = info["license_expression"]
    if info.get("license"):
        message["License"] = info["license"]
    for classifier in info.get("classifiers") or ():
        message["Classifier"] = classifier
    return cast("PackageMetadata", message)


def _cache_path(cache_dir: Path, name: str, version: str) -> Path:
    safe_name = quote(name, safe="")
    safe_version = quote(version, safe="")
    return cache_dir / f"{safe_name}-{safe_version}.json"


def _read_cache(cache_dir: Path, name: str, version: str) -> dict | None:
    path = _cache_path(cache_dir, name, version)
    if not path.is_file():
        return None
    try:
        with path.open("rb") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        # Treat a corrupt cache entry as a miss; we'll refresh it.
        return None


def _write_cache(
    cache_dir: Path,
    name: str,
    version: str,
    payload: dict,
) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cache_dir, name, version)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(payload, file)
    tmp.replace(path)
