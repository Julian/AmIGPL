"""
Tests for ``amigpl._lockfile``.
"""

from textwrap import dedent

import pytest

from amigpl import _lockfile


def _write(tmp_path, name, contents):
    path = tmp_path / name
    path.write_text(contents)
    return path


class TestParseUVLock:
    def test_collects_pinned_packages(self, tmp_path):
        path = _write(
            tmp_path,
            "uv.lock",
            dedent("""
                version = 1

                [[package]]
                name = "click"
                version = "8.3.3"

                [[package]]
                name = "rich"
                version = "13.7.0"
            """),
        )
        assert _lockfile.parse(path) == [
            _lockfile.Locked(name="click", version="8.3.3"),
            _lockfile.Locked(name="rich", version="13.7.0"),
        ]

    def test_skips_editable_project_without_version(self, tmp_path):
        path = _write(
            tmp_path,
            "uv.lock",
            dedent("""
                [[package]]
                name = "amigpl"
                source = { editable = "." }

                [[package]]
                name = "click"
                version = "8.3.3"
            """),
        )
        assert _lockfile.parse(path) == [
            _lockfile.Locked(name="click", version="8.3.3"),
        ]

    def test_dedupes_marker_split_entries(self, tmp_path):
        # uv.lock can list the same package multiple times under
        # different markers — we want one Locked per (name, version).
        path = _write(
            tmp_path,
            "uv.lock",
            dedent("""
                [[package]]
                name = "colorama"
                version = "0.4.6"

                [[package]]
                name = "colorama"
                version = "0.4.6"
            """),
        )
        assert _lockfile.parse(path) == [
            _lockfile.Locked(name="colorama", version="0.4.6"),
        ]

    def test_sorts_output(self, tmp_path):
        path = _write(
            tmp_path,
            "uv.lock",
            dedent("""
                [[package]]
                name = "zeta"
                version = "1"

                [[package]]
                name = "alpha"
                version = "1"
            """),
        )
        assert [p.name for p in _lockfile.parse(path)] == ["alpha", "zeta"]

    def test_invalid_toml(self, tmp_path):
        path = _write(tmp_path, "uv.lock", "not = valid = toml")
        with pytest.raises(_lockfile.InvalidLockfile, match="not valid TOML"):
            _lockfile.parse(path)

    def test_package_must_be_array(self, tmp_path):
        path = _write(tmp_path, "uv.lock", 'package = "oops"\n')
        with pytest.raises(
            _lockfile.InvalidLockfile, match="must be an array"
        ):
            _lockfile.parse(path)

    def test_entry_must_be_table(self, tmp_path):
        path = _write(tmp_path, "uv.lock", "package = [1, 2, 3]\n")
        with pytest.raises(_lockfile.InvalidLockfile, match="must be a table"):
            _lockfile.parse(path)

    def test_entry_must_have_name(self, tmp_path):
        path = _write(
            tmp_path,
            "uv.lock",
            dedent("""
                [[package]]
                version = "1.0"
            """),
        )
        with pytest.raises(
            _lockfile.InvalidLockfile, match="missing a string"
        ):
            _lockfile.parse(path)


class TestParsePep751:
    def test_collects_pinned_packages(self, tmp_path):
        # PEP 751 uses [[packages]] and the file is pylock.toml (or
        # pylock.<name>.toml).
        path = _write(
            tmp_path,
            "pylock.toml",
            dedent("""
                lock-version = "1.0"

                [[packages]]
                name = "requests"
                version = "2.32.5"

                [[packages]]
                name = "urllib3"
                version = "2.5.0"
            """),
        )
        assert _lockfile.parse(path) == [
            _lockfile.Locked(name="requests", version="2.32.5"),
            _lockfile.Locked(name="urllib3", version="2.5.0"),
        ]

    def test_named_variant(self, tmp_path):
        path = _write(
            tmp_path,
            "pylock.dev.toml",
            dedent("""
                [[packages]]
                name = "pytest"
                version = "9.0.0"
            """),
        )
        assert _lockfile.parse(path) == [
            _lockfile.Locked(name="pytest", version="9.0.0"),
        ]

    def test_skips_versionless_entries(self, tmp_path):
        # PEP 751 allows packages without a version field (e.g. VCS
        # checkouts) — they have nothing to look up.
        path = _write(
            tmp_path,
            "pylock.toml",
            dedent("""
                [[packages]]
                name = "vcs-only"
                vcs = { type = "git", url = "https://example/x.git" }

                [[packages]]
                name = "click"
                version = "8.3.3"
            """),
        )
        assert _lockfile.parse(path) == [
            _lockfile.Locked(name="click", version="8.3.3"),
        ]

    def test_packages_must_be_array(self, tmp_path):
        path = _write(tmp_path, "pylock.toml", "packages = 1\n")
        with pytest.raises(
            _lockfile.InvalidLockfile, match="must be an array"
        ):
            _lockfile.parse(path)


def test_unknown_filename(tmp_path):
    path = _write(tmp_path, "requirements.txt", "click==8\n")
    with pytest.raises(
        _lockfile.UnknownLockfileFormat,
        match="requirements.txt",
    ):
        _lockfile.parse(path)
