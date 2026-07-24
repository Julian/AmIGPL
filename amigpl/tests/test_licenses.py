"""
Tests for ``amigpl._licenses``.
"""

from email.message import Message

from packaging.licenses import InvalidLicenseExpression
import pytest

from amigpl._licenses import (
    DEFAULT_DISALLOWED,
    LicenseInfo,
    UnknownLicense,
    _is_disallowed,
    classify,
    expand_aliases,
    extract,
)


class TestExpandAliases:
    def test_family_alias_expands(self):
        result = expand_aliases(["GPL"])
        assert "GPL-3.0-only" in result
        assert "GPL-2.0-or-later" in result
        assert "LGPL-3.0-only" not in result

    def test_family_alias_case_insensitive(self):
        assert expand_aliases(["gpl"]) == expand_aliases(["GPL"])

    def test_spdx_identifier_passes_through(self):
        assert expand_aliases(["MIT"]) == frozenset({"MIT"})

    def test_mixed(self):
        result = expand_aliases(["LGPL", "MIT"])
        assert "MIT" in result
        assert "LGPL-3.0-only" in result

    def test_unknown_raises(self):
        with pytest.raises(UnknownLicense) as info:
            expand_aliases(["totally-fake-license"])
        assert info.value.name == "totally-fake-license"
        assert "totally-fake-license" in str(info.value)

    def test_empty(self):
        assert expand_aliases([]) == frozenset()


class TestIsDisallowed:
    """
    Exercises the boolean evaluator for SPDX expressions directly.
    """

    def test_single_disallowed(self):
        assert _is_disallowed("GPL-3.0-only", DEFAULT_DISALLOWED)

    def test_single_permitted(self):
        assert not _is_disallowed("MIT", DEFAULT_DISALLOWED)

    def test_or_with_permissive_alternative(self):
        assert not _is_disallowed(
            "MIT OR GPL-3.0-only",
            DEFAULT_DISALLOWED,
        )

    def test_or_all_disallowed(self):
        assert _is_disallowed(
            "GPL-3.0-only OR AGPL-3.0-only",
            DEFAULT_DISALLOWED,
        )

    def test_and_disallowed_operand_taints(self):
        assert _is_disallowed(
            "MIT AND GPL-3.0-only",
            DEFAULT_DISALLOWED,
        )

    def test_and_all_permissive(self):
        assert not _is_disallowed(
            "MIT AND Apache-2.0",
            DEFAULT_DISALLOWED,
        )

    def test_nested_parentheses(self):
        assert _is_disallowed(
            "(MIT OR Apache-2.0) AND GPL-3.0-only",
            DEFAULT_DISALLOWED,
        )
        assert not _is_disallowed(
            "(MIT OR Apache-2.0) AND BSD-3-Clause",
            DEFAULT_DISALLOWED,
        )

    def test_with_exception_defers_to_left(self):
        assert _is_disallowed(
            "GPL-3.0-only WITH Classpath-exception-2.0",
            DEFAULT_DISALLOWED,
        )
        assert not _is_disallowed(
            "MIT WITH Classpath-exception-2.0",
            DEFAULT_DISALLOWED,
        )

    def test_empty_expression(self):
        with pytest.raises(InvalidLicenseExpression):
            _is_disallowed("", DEFAULT_DISALLOWED)

    def test_unclosed_paren(self):
        with pytest.raises(InvalidLicenseExpression):
            _is_disallowed("(MIT", DEFAULT_DISALLOWED)

    def test_unexpected_operator(self):
        with pytest.raises(InvalidLicenseExpression):
            _is_disallowed("AND MIT", DEFAULT_DISALLOWED)

    def test_dangling_or(self):
        with pytest.raises(InvalidLicenseExpression):
            _is_disallowed("MIT OR", DEFAULT_DISALLOWED)

    def test_trailing_garbage(self):
        with pytest.raises(InvalidLicenseExpression):
            _is_disallowed("MIT )", DEFAULT_DISALLOWED)

    def test_untokenizable_input(self):
        with pytest.raises(InvalidLicenseExpression):
            _is_disallowed("MIT $ Apache-2.0", DEFAULT_DISALLOWED)

    def test_and_binds_tighter_than_or(self):
        """
        ``A OR B AND C`` must parse as ``A OR (B AND C)`` — AND has
        higher precedence than OR in SPDX expressions.
        """
        # (GPL AND AGPL) is disallowed (joint application),
        # so MIT OR (disallowed) lets the consumer pick MIT.
        assert not _is_disallowed(
            "MIT OR GPL-3.0-only AND AGPL-3.0-only",
            DEFAULT_DISALLOWED,
        )
        # Compare with the explicit-parens form for sanity.
        assert not _is_disallowed(
            "MIT OR (GPL-3.0-only AND AGPL-3.0-only)",
            DEFAULT_DISALLOWED,
        )
        # And the other grouping really is disallowed.
        assert _is_disallowed(
            "(MIT OR GPL-3.0-only) AND AGPL-3.0-only",
            DEFAULT_DISALLOWED,
        )

    @pytest.mark.parametrize(
        "deprecated",
        [
            "GPL-1.0",
            "GPL-1.0+",
            "GPL-2.0",
            "GPL-2.0+",
            "GPL-3.0",
            "GPL-3.0+",
            "AGPL-1.0",
            "AGPL-3.0",
        ],
    )
    def test_deprecated_spdx_forms_still_flagged(self, deprecated):
        """
        Packages still publishing the deprecated SPDX spellings must
        not slip through the default disallow set.
        """
        assert _is_disallowed(deprecated, DEFAULT_DISALLOWED)

    @pytest.mark.parametrize(
        "deprecated_lgpl",
        [
            "LGPL-2.0",
            "LGPL-2.0+",
            "LGPL-2.1",
            "LGPL-2.1+",
            "LGPL-3.0",
            "LGPL-3.0+",
        ],
    )
    def test_deprecated_lgpl_caught_when_user_disallows_lgpl(
        self,
        deprecated_lgpl,
    ):
        disallowed = DEFAULT_DISALLOWED | expand_aliases(["LGPL"])
        assert _is_disallowed(deprecated_lgpl, disallowed)


class TestExtract:
    def _msg(self, **fields):
        msg = Message()
        for key, value in fields.items():
            header = key.replace("_", "-")
            if isinstance(value, list):
                for item in value:
                    msg[header] = item
            else:
                msg[header] = value
        return msg

    def test_license_expression(self):
        info = extract(self._msg(License_Expression="MIT"))
        assert info.expression == "MIT"
        assert info.classifiers == ()

    def test_license_expression_canonicalized(self):
        info = extract(self._msg(License_Expression="mit OR apache-2.0"))
        assert info.expression == "MIT OR Apache-2.0"

    def test_invalid_license_expression_falls_back(self):
        info = extract(self._msg(License_Expression="not a real license"))
        assert info.expression is None
        # No License field either, so display falls back to the placeholder.
        assert info.display() == "(no license metadata)"

    def test_classifiers_collected(self):
        info = extract(
            self._msg(
                Classifier=[
                    "License :: OSI Approved :: MIT License",
                    "Programming Language :: Python :: 3",
                ]
            )
        )
        assert info.expression is None
        assert info.classifiers == ("License :: OSI Approved :: MIT License",)

    def test_legacy_license_promoted_if_valid_spdx(self):
        info = extract(self._msg(License="MIT"))
        assert info.expression == "MIT"
        assert info.raw_license == "MIT"

    def test_legacy_license_left_raw_if_unparseable(self):
        info = extract(self._msg(License="See LICENSE.txt"))
        assert info.expression is None
        assert info.raw_license == "See LICENSE.txt"

    def test_no_license_info(self):
        info = extract(self._msg())
        assert info.expression is None
        assert info.classifiers == ()
        assert info.raw_license is None
        assert info.display() == "(no license metadata)"


class TestLicenseInfoDisplay:
    def test_prefers_expression(self):
        info = LicenseInfo(
            expression="MIT",
            classifiers=("License :: OSI Approved :: MIT License",),
            raw_license="MIT",
        )
        assert info.display() == "MIT"

    def test_falls_back_to_classifiers(self):
        info = LicenseInfo(
            expression=None,
            classifiers=(
                "License :: OSI Approved :: MIT License",
                "License :: OSI Approved :: BSD License",
            ),
            raw_license=None,
        )
        assert "MIT License" in info.display()
        assert "BSD License" in info.display()

    def test_falls_back_to_raw(self):
        info = LicenseInfo(
            expression=None,
            classifiers=(),
            raw_license="some custom license",
        )
        assert info.display() == "some custom license"


class TestClassify:
    def test_disallowed_via_expression(self):
        info = LicenseInfo(
            expression="GPL-3.0-only",
            classifiers=(),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "disallowed"

    def test_ok_via_expression(self):
        info = LicenseInfo(
            expression="MIT",
            classifiers=(),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "ok"

    def test_expression_evaluation_error_falls_to_unknown(self):
        # Construct an info with an unparseable expression (bypass extract).
        info = LicenseInfo(
            expression="MIT $ Apache-2.0",
            classifiers=(),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "unknown"

    def test_classifier_disallowed(self):
        info = LicenseInfo(
            expression=None,
            classifiers=(
                (
                    "License :: OSI Approved :: "
                    "GNU General Public License v3 (GPLv3)"
                ),
            ),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "disallowed"

    def test_classifier_permissive(self):
        info = LicenseInfo(
            expression=None,
            classifiers=("License :: OSI Approved :: MIT License",),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "ok"

    def test_classifier_unrecognized(self):
        info = LicenseInfo(
            expression=None,
            classifiers=("License :: Made Up :: Some License",),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "unknown"

    def test_classifier_ambiguous_partial_overlap(self):
        # User disallows BSD-3-Clause specifically; a "BSD License"
        # classifier is genuinely ambiguous and should surface unknown.
        info = LicenseInfo(
            expression=None,
            classifiers=("License :: OSI Approved :: BSD License",),
            raw_license=None,
        )
        assert classify(info, frozenset({"BSD-3-Clause"})) == "unknown"

    def test_mixed_classifiers_disallowed_wins(self):
        info = LicenseInfo(
            expression=None,
            classifiers=(
                "License :: OSI Approved :: MIT License",
                (
                    "License :: OSI Approved :: "
                    "GNU General Public License v3 (GPLv3)"
                ),
            ),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "disallowed"

    def test_mixed_classifiers_unknown_blocks_ok(self):
        info = LicenseInfo(
            expression=None,
            classifiers=(
                "License :: OSI Approved :: MIT License",
                "License :: Made Up :: Some License",
            ),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "unknown"

    def test_no_metadata_is_unknown(self):
        info = LicenseInfo(
            expression=None,
            classifiers=(),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "unknown"

    def test_expression_wins_over_classifier(self):
        """
        ``License-Expression`` is authoritative; classifiers don't
        override it even if they disagree.
        """
        info = LicenseInfo(
            expression="MIT",
            classifiers=(
                (
                    "License :: OSI Approved :: "
                    "GNU General Public License v3 (GPLv3)"
                ),
            ),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "ok"

    def test_user_disallows_lgpl(self):
        # LGPL is permissive by default but flag-able by users.
        info = LicenseInfo(
            expression="LGPL-3.0-only",
            classifiers=(),
            raw_license=None,
        )
        assert classify(info, DEFAULT_DISALLOWED) == "ok"
        disallowed = expand_aliases(["LGPL"]) | DEFAULT_DISALLOWED
        assert classify(info, disallowed) == "disallowed"
