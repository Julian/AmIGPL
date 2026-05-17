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
    The outcome of inspecting one installed distribution.
    """

    name: str
    version: str
    license: LicenseInfo
    status: Status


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

    ignored_canonical = {canonicalize_name(n) for n in ignored}

    results: list[Result] = []
    for dist in distributions:
        metadata = dist.metadata
        name = metadata["Name"] or dist.name
        version = metadata["Version"] or dist.version
        info = extract(metadata)

        if canonicalize_name(name) in ignored_canonical:
            status: Status = "ignored"
        else:
            status = classify(info, disallowed)

        results.append(
            Result(
                name=name,
                version=version,
                license=info,
                status=status,
            ),
        )

    results.sort(key=lambda r: canonicalize_name(r.name))
    return results
