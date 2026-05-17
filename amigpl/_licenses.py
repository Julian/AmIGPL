"""
SPDX license expressions, family aliases, and metadata extraction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast
import re

from packaging.licenses import (
    InvalidLicenseExpression,
    canonicalize_license_expression,
)

if TYPE_CHECKING:
    from collections.abc import Iterable
    from importlib.metadata import PackageMetadata


Status = Literal["ok", "disallowed", "unknown"]


@dataclass(frozen=True)
class LicenseInfo:
    """
    The license information extracted for a single distribution.

    Carries every license-shaped fact we can read from a package's
    ``METADATA`` file.  The classifier — when present — is kept verbatim
    rather than coerced into a specific SPDX identifier, because Trove
    classifier names like ``"BSD License"`` are genuinely ambiguous and
    we don't want to invent precision the package never claimed.
    """

    expression: str | None
    classifiers: tuple[str, ...]
    raw_license: str | None

    def display(self) -> str:
        """
        A human-readable label for this license, preferring SPDX.
        """
        if self.expression is not None:
            return self.expression
        if self.classifiers:
            return ", ".join(self.classifiers)
        if self.raw_license is not None:
            return self.raw_license
        return "(no license metadata)"


# Shorthand families users may pass to --disallow-license / --allow-license.
# Each maps to the full set of SPDX identifiers in that family — including
# the deprecated unsuffixed and ``+`` forms, which ``packaging.licenses``
# canonicalizes to themselves rather than to the modern -only/-or-later
# spellings, so packages that still use them would otherwise slip past.
_FAMILIES: dict[str, frozenset[str]] = {
    "GPL": frozenset(
        {
            "GPL-1.0-only",
            "GPL-1.0-or-later",
            "GPL-2.0-only",
            "GPL-2.0-or-later",
            "GPL-3.0-only",
            "GPL-3.0-or-later",
            # Deprecated SPDX spellings.
            "GPL-1.0",
            "GPL-1.0+",
            "GPL-2.0",
            "GPL-2.0+",
            "GPL-3.0",
            "GPL-3.0+",
        }
    ),
    "LGPL": frozenset(
        {
            "LGPL-2.0-only",
            "LGPL-2.0-or-later",
            "LGPL-2.1-only",
            "LGPL-2.1-or-later",
            "LGPL-3.0-only",
            "LGPL-3.0-or-later",
            # Deprecated SPDX spellings.
            "LGPL-2.0",
            "LGPL-2.0+",
            "LGPL-2.1",
            "LGPL-2.1+",
            "LGPL-3.0",
            "LGPL-3.0+",
        }
    ),
    "AGPL": frozenset(
        {
            "AGPL-1.0-only",
            "AGPL-1.0-or-later",
            "AGPL-3.0-only",
            "AGPL-3.0-or-later",
            # Deprecated SPDX spellings.
            "AGPL-1.0",
            "AGPL-3.0",
        }
    ),
    "EUPL": frozenset({"EUPL-1.0", "EUPL-1.1", "EUPL-1.2"}),
    "MPL": frozenset({"MPL-1.0", "MPL-1.1", "MPL-2.0"}),
    "EPL": frozenset({"EPL-1.0", "EPL-2.0"}),
    "CDDL": frozenset({"CDDL-1.0", "CDDL-1.1"}),
}


def _osi(name: str) -> str:
    """Build a Trove classifier with the ``OSI Approved`` prefix."""
    return f"License :: OSI Approved :: {name}"


# Each license-related Trove classifier maps to the *set* of SPDX
# identifiers it could plausibly represent.  Classifiers that name a
# specific version (e.g. ``GPLv3``) resolve to a single SPDX id; broader
# classifiers (e.g. ``BSD License``, which Trove offers without a
# version) resolve to every plausible candidate.  Classifications then
# work by set comparison against the disallow set — see :func:`classify`.
_CLASSIFIER_CANDIDATES: dict[str, frozenset[str]] = {
    # GPL family — specific versions.
    _osi("GNU General Public License v2 (GPLv2)"): frozenset({"GPL-2.0-only"}),
    _osi("GNU General Public License v2 or later (GPLv2+)"): frozenset(
        {"GPL-2.0-or-later"}
    ),
    _osi("GNU General Public License v3 (GPLv3)"): frozenset({"GPL-3.0-only"}),
    _osi("GNU General Public License v3 or later (GPLv3+)"): frozenset(
        {"GPL-3.0-or-later"}
    ),
    _osi("GNU General Public License (GPL)"): _FAMILIES["GPL"],
    # AGPL family.
    _osi("GNU Affero General Public License v3"): frozenset({"AGPL-3.0-only"}),
    _osi("GNU Affero General Public License v3 or later (AGPLv3+)"): frozenset(
        {"AGPL-3.0-or-later"}
    ),
    # LGPL family.
    _osi("GNU Lesser General Public License v2 (LGPLv2)"): frozenset(
        {"LGPL-2.0-only"}
    ),
    _osi("GNU Lesser General Public License v2 or later (LGPLv2+)"): frozenset(
        {"LGPL-2.0-or-later"}
    ),
    _osi("GNU Lesser General Public License v3 (LGPLv3)"): frozenset(
        {"LGPL-3.0-only"}
    ),
    _osi("GNU Lesser General Public License v3 or later (LGPLv3+)"): frozenset(
        {"LGPL-3.0-or-later"}
    ),
    _osi("GNU Library or Lesser General Public License (LGPL)"): _FAMILIES[
        "LGPL"
    ],
    # Other copyleft families.
    _osi("Mozilla Public License 1.0 (MPL)"): frozenset({"MPL-1.0"}),
    _osi("Mozilla Public License 1.1 (MPL 1.1)"): frozenset({"MPL-1.1"}),
    _osi("Mozilla Public License 2.0 (MPL 2.0)"): frozenset({"MPL-2.0"}),
    _osi("European Union Public Licence 1.0 (EUPL 1.0)"): frozenset(
        {"EUPL-1.0"}
    ),
    _osi("European Union Public Licence 1.1 (EUPL 1.1)"): frozenset(
        {"EUPL-1.1"}
    ),
    _osi("European Union Public Licence 1.2 (EUPL 1.2)"): frozenset(
        {"EUPL-1.2"}
    ),
    _osi("Eclipse Public License 1.0 (EPL-1.0)"): frozenset({"EPL-1.0"}),
    _osi("Eclipse Public License 2.0 (EPL-2.0)"): frozenset({"EPL-2.0"}),
    _osi(
        "Common Development and Distribution License 1.0 (CDDL-1.0)"
    ): frozenset({"CDDL-1.0"}),
    # Permissive classifiers — each maps to every SPDX id that the
    # Trove name might mean.  We don't pick a winner: if a user
    # disallows BSD-3-Clause specifically, a "BSD License" classifier
    # is ambiguous and resolves to "unknown".
    _osi("MIT License"): frozenset({"MIT"}),
    _osi("MIT No Attribution License (MIT-0)"): frozenset({"MIT-0"}),
    _osi("BSD License"): frozenset(
        {"0BSD", "BSD-2-Clause", "BSD-3-Clause", "BSD-4-Clause"}
    ),
    _osi("Apache Software License"): frozenset(
        {"Apache-1.0", "Apache-1.1", "Apache-2.0"}
    ),
    _osi("ISC License (ISCL)"): frozenset({"ISC"}),
    _osi("Python Software Foundation License"): frozenset(
        {"Python-2.0", "Python-2.0.1", "PSF-2.0"}
    ),
    _osi("Python License (CNRI Python License)"): frozenset({"CNRI-Python"}),
    _osi("The Unlicense (Unlicense)"): frozenset({"Unlicense"}),
    _osi("zlib/libpng License"): frozenset({"Zlib"}),
    _osi("Boost Software License 1.0 (BSL-1.0)"): frozenset({"BSL-1.0"}),
    _osi("SIL Open Font License 1.1 (OFL-1.1)"): frozenset({"OFL-1.1"}),
    _osi("Universal Permissive License (UPL)"): frozenset({"UPL-1.0"}),
    _osi("Academic Free License (AFL)"): frozenset(
        {"AFL-1.1", "AFL-1.2", "AFL-2.0", "AFL-2.1", "AFL-3.0"}
    ),
    _osi("University of Illinois/NCSA Open Source License"): frozenset(
        {"NCSA"}
    ),
    _osi("PostgreSQL License"): frozenset({"PostgreSQL"}),
    _osi("Artistic License"): frozenset({"Artistic-1.0", "Artistic-2.0"}),
    _osi("Historical Permission Notice and Disclaimer (HPND)"): frozenset(
        {"HPND"}
    ),
    "License :: Public Domain": frozenset({"LicenseRef-Public-Domain"}),
}


#: Licenses disallowed by default — strong copyleft families which
#: typically force a depending project to adopt the same license.
DEFAULT_DISALLOWED: frozenset[str] = frozenset(
    _FAMILIES["GPL"] | _FAMILIES["AGPL"] | _FAMILIES["EUPL"],
)


class UnknownLicense(ValueError):
    """
    Raised when a license identifier is not a known SPDX id or alias.
    """

    def __init__(self, name: str):
        super().__init__(f"{name!r} is not a known SPDX id or family alias")
        self.name = name


def expand_aliases(names: Iterable[str]) -> frozenset[str]:
    """
    Expand a mix of SPDX identifiers and family aliases into SPDX ids.

    Family aliases (``"GPL"``, ``"LGPL"``, ``"AGPL"``, ``"EUPL"``,
    ``"MPL"``, ``"EPL"``, ``"CDDL"``) are matched case-insensitively
    and expand to every SPDX identifier in that family — including
    deprecated spellings.  Anything else is treated as an SPDX
    expression and canonicalized; raises :class:`UnknownLicense` if it
    is neither a known family alias nor a parseable SPDX expression.
    """
    out: set[str] = set()
    for name in names:
        family = _FAMILIES.get(name.upper())
        if family is not None:
            out |= family
        else:
            try:
                out.add(canonicalize_license_expression(name))
            except InvalidLicenseExpression:
                raise UnknownLicense(name)
    return frozenset(out)


# Tokenization for SPDX expressions: parens, operators (case-insensitive),
# or a license/exception identifier.
_TOKEN = re.compile(
    r"""
    \s*
    (?:
        (?P<lp>\()
      | (?P<rp>\))
      | (?P<op>\bAND\b|\bOR\b|\bWITH\b)
      | (?P<id>[A-Za-z0-9.\-+]+)
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)


@dataclass
class _Parser:
    """
    Tiny recursive-descent evaluator for canonicalized SPDX expressions.

    Returns ``True`` for an expression whose *entire* meaning is
    disallowed — i.e. there is no permissible interpretation a consumer
    could choose.  Boolean rules:

      * ``A AND B`` is disallowed if *either* operand is disallowed
        (both apply jointly).
      * ``A OR B`` is disallowed only if *both* operands are disallowed
        (the consumer may pick whichever they like).
      * ``A WITH exception`` defers entirely to ``A``.
    """

    tokens: list[tuple[str, str]]
    disallowed: frozenset[str]
    pos: int = 0

    def evaluate(self) -> bool:
        result = self._or()
        if self.pos != len(self.tokens):
            raise InvalidLicenseExpression(
                f"unexpected token: {self.tokens[self.pos]!r}",
            )
        return result

    def _or(self) -> bool:
        left = self._and()
        while self._peek() == ("op", "OR"):
            self.pos += 1
            right = self._and()
            left = left and right
        return left

    def _and(self) -> bool:
        left = self._with()
        while self._peek() == ("op", "AND"):
            self.pos += 1
            right = self._with()
            left = left or right
        return left

    def _with(self) -> bool:
        left = self._atom()
        if self._peek() == ("op", "WITH"):
            self.pos += 1
            self._atom()  # exception identifier — discarded
        return left

    def _atom(self) -> bool:
        tok = self._peek()
        if tok is None:
            raise InvalidLicenseExpression("unexpected end of expression")
        kind, value = tok
        if kind == "lp":
            self.pos += 1
            inner = self._or()
            if self._peek() != ("rp", ")"):
                raise InvalidLicenseExpression("missing closing paren")
            self.pos += 1
            return inner
        if kind == "id":
            self.pos += 1
            return value in self.disallowed
        raise InvalidLicenseExpression(f"unexpected token {value!r}")

    def _peek(self) -> tuple[str, str] | None:
        if self.pos >= len(self.tokens):
            return None
        return self.tokens[self.pos]


def _tokenize(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(expr):
        match = _TOKEN.match(expr, pos)
        if match is None or match.end() == pos:
            raise InvalidLicenseExpression(
                f"cannot tokenize at position {pos}: {expr[pos:]!r}",
            )
        # The regex is built so exactly one named group matches per
        # iteration; ``lastgroup`` is never None here, but ``re``'s type
        # stubs don't know that.
        kind = cast("str", match.lastgroup)
        value = match[kind]
        tokens.append((kind, value.upper() if kind == "op" else value))
        pos = match.end()
    return tokens


def _is_disallowed(expression: str, disallowed: frozenset[str]) -> bool:
    tokens = _tokenize(expression)
    if not tokens:
        raise InvalidLicenseExpression("empty expression")
    return _Parser(tokens=tokens, disallowed=disallowed).evaluate()


def _classify_classifier(
    classifier: str,
    disallowed: frozenset[str],
) -> Status:
    candidates = _CLASSIFIER_CANDIDATES.get(classifier)
    if candidates is None:
        return "unknown"
    if candidates <= disallowed:
        return "disallowed"
    if candidates.isdisjoint(disallowed):
        return "ok"
    return "unknown"


def classify(info: LicenseInfo, disallowed: frozenset[str]) -> Status:
    """
    Decide whether a package's license falls within the disallowed set.

    Returns ``"disallowed"`` only when we are confident the license
    *must* be one of the disallowed identifiers, ``"ok"`` only when
    we are confident it *cannot* be, and ``"unknown"`` whenever the
    available metadata leaves room for either interpretation.
    """
    if info.expression is not None:
        try:
            return (
                "disallowed"
                if _is_disallowed(info.expression, disallowed)
                else "ok"
            )
        except InvalidLicenseExpression:
            return "unknown"

    if info.classifiers:
        # Aggregate the per-classifier verdicts.  We treat a single
        # disallowed classifier as conclusively bad even if other
        # classifiers look fine, since each classifier is itself a
        # license claim made by the author.  ``unknown`` then blocks
        # ``ok`` because we can't say a package is clear when at least
        # one of its claims is illegible to us.
        per = [_classify_classifier(c, disallowed) for c in info.classifiers]
        if "disallowed" in per:
            return "disallowed"
        if "unknown" in per:
            return "unknown"
        return "ok"

    return "unknown"


def _maybe(metadata: PackageMetadata, key: str) -> str | None:
    """
    Get-with-default for :class:`PackageMetadata`.

    The protocol surface doesn't expose ``.get``, so the standard
    one-liner doesn't type-check.
    """
    return metadata[key] if key in metadata else None  # noqa: SIM401


def extract(metadata: PackageMetadata) -> LicenseInfo:
    """
    Read license information from a distribution's ``METADATA`` mapping.

    Pulls the ``License-Expression``, license-related Trove classifiers,
    and the legacy ``License`` field all at once.  Classifiers are kept
    verbatim — we don't coerce ``"BSD License"`` into a particular SPDX
    identifier, because we don't know which one the author meant.
    """
    raw_license = _maybe(metadata, "License")
    # ``License-Expression`` is the PEP 639 home for SPDX, but some
    # older packages place an SPDX expression in the legacy ``License``
    # field instead — we promote it only when it actually parses, so
    # free-text ``License`` values stay as raw text.
    raw_expression = _maybe(metadata, "License-Expression") or raw_license
    canonical: str | None = None
    if raw_expression:
        try:
            canonical = canonicalize_license_expression(raw_expression)
        except InvalidLicenseExpression:
            canonical = None

    classifiers = tuple(
        c
        for c in (metadata.get_all("Classifier") or ())
        if c.startswith("License ::")
    )

    return LicenseInfo(
        expression=canonical,
        classifiers=classifiers,
        raw_license=raw_license,
    )
