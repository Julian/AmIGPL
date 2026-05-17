"""
Scan installed distributions and classify their licenses.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import metadata as importlib_metadata
from typing import TYPE_CHECKING, Literal, Protocol

from packaging.utils import canonicalize_name

from amigpl._licenses import (
    LicenseInfo,
    Status as ClassifyStatus,
    classify,
    extract,
)

if TYPE_CHECKING:
    from collections.abc import Iterable


#: A package's overall outcome — the license verdict plus
#: ``"ignored"``, which means it was opted out of the check by name.
Status = ClassifyStatus | Literal["ignored"]


class DistributionLike(Protocol):
    """
    The slice of :class:`importlib.metadata.Distribution` we depend on.

    Defined as a protocol so tests can substitute their own
    distribution-shaped objects without having to subclass the concrete
    class.
    """

    @property
    def metadata(self) -> importlib_metadata.PackageMetadata: ...

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...


@dataclass(frozen=True, order=True)
class Result:
    """
    The outcome of inspecting one package.
    """

    name: str
    version: str
    license: LicenseInfo
    status: Status


@dataclass(frozen=True)
class Record:
    """
    A name/version pair plus the license info we've gathered for it.

    Lets the scan logic accept already-extracted records — useful for
    lockfile input where the license info comes from PyPI rather than
    from a locally installed distribution.
    """

    name: str
    version: str
    license: LicenseInfo


def scan(
    disallowed: frozenset[str],
    ignored: frozenset[str] = frozenset(),
    distributions: Iterable[DistributionLike] | None = None,
) -> list[Result]:
    """
    Inspect every installed distribution against ``disallowed``.

    ``ignored`` is a set of package names (canonicalized) to mark as
    ``"ignored"`` regardless of license — useful for opting individual
    packages out of the check.

    ``distributions`` may be passed in to scan a specific iterable
    instead of the active environment.  This is mostly here for tests.
    """
    if distributions is None:
        distributions = importlib_metadata.distributions()
    return scan_records(
        (
            Record(
                name=dist.metadata["Name"] or dist.name,
                version=dist.metadata["Version"] or dist.version,
                license=extract(dist.metadata),
            )
            for dist in distributions
        ),
        disallowed=disallowed,
        ignored=ignored,
    )


def scan_records(
    records: Iterable[Record],
    disallowed: frozenset[str],
    ignored: frozenset[str] = frozenset(),
) -> list[Result]:
    """
    Classify already-extracted ``(name, version, license)`` records.
    """
    ignored_canonical = {canonicalize_name(n) for n in ignored}

    results: list[Result] = []
    for record in records:
        status: Status
        if canonicalize_name(record.name) in ignored_canonical:
            status = "ignored"
        else:
            status = classify(record.license, disallowed)
        results.append(
            Result(
                name=record.name,
                version=record.version,
                license=record.license,
                status=status,
            ),
        )
    results.sort(key=lambda r: canonicalize_name(r.name))
    return results
