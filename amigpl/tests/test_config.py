"""
Tests for ``amigpl._config``.
"""

from textwrap import dedent

import pytest

from amigpl import _config


def _write(tmp_path, text):
    path = tmp_path / "pyproject.toml"
    path.write_text(text)
    return path


class TestLoad:
    def test_no_tool_section(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [project]
                name = "x"
            """),
        )
        assert _config.load(path) == _config.Config()

    def test_full_section(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [tool.amigpl]
                disallow-license = ["LGPL"]
                allow-license = ["AGPL-3.0-only"]
                ignore = ["some-package"]
                ignore-unknown = true
            """),
        )
        config = _config.load(path)
        assert config.disallow == ("LGPL",)
        assert config.allow == ("AGPL-3.0-only",)
        assert config.ignore == ("some-package",)
        assert config.ignore_unknown is True

    def test_unknown_key(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [tool.amigpl]
                bogus = 1
            """),
        )
        with pytest.raises(_config.InvalidConfig, match="bogus"):
            _config.load(path)

    def test_non_table_section(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [tool]
                amigpl = "oops"
            """),
        )
        with pytest.raises(_config.InvalidConfig, match="must be a table"):
            _config.load(path)

    def test_disallow_not_a_list(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [tool.amigpl]
                disallow-license = "GPL"
            """),
        )
        with pytest.raises(_config.InvalidConfig, match="list of strings"):
            _config.load(path)

    def test_disallow_non_string_items(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [tool.amigpl]
                disallow-license = [1, 2]
            """),
        )
        with pytest.raises(_config.InvalidConfig, match="list of strings"):
            _config.load(path)

    def test_ignore_unknown_must_be_bool(self, tmp_path):
        path = _write(
            tmp_path,
            dedent("""
                [tool.amigpl]
                ignore-unknown = "yes"
            """),
        )
        with pytest.raises(_config.InvalidConfig, match="must be a boolean"):
            _config.load(path)


class TestDiscover:
    def test_finds_in_start_directory(self, tmp_path):
        path = _write(tmp_path, "")
        assert _config.discover(tmp_path) == path

    def test_walks_upward(self, tmp_path):
        path = _write(tmp_path, "")
        nested = tmp_path / "a" / "b"
        nested.mkdir(parents=True)
        assert _config.discover(nested) == path

    def test_returns_none_when_absent(self, tmp_path):
        nested = tmp_path / "empty"
        nested.mkdir()
        assert _config.discover(nested) is None
