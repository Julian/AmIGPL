"""
Tests for ``amigpl._pypi``.
"""

from pathlib import Path

import pytest

from amigpl import _pypi


def _payload(
    *,
    name="example",
    version="1.0",
    license_expression=None,
    license_field=None,
    classifiers=(),
):
    """
    Build a PyPI JSON response shaped like ``pypi.org/pypi/.../json``.
    """
    info = {"name": name, "version": version, "classifiers": list(classifiers)}
    if license_expression is not None:
        info["license_expression"] = license_expression
    if license_field is not None:
        info["license"] = license_field
    return {"info": info}


class _RecordingGetter:
    """
    A stand-in HTTP getter that records each call and returns a fixed dict.
    """

    def __init__(self, payload):
        self.payload = payload
        self.calls: list[str] = []

    def __call__(self, url, *, timeout):
        self.calls.append(url)
        return self.payload


class TestFetch:
    def test_license_expression_wins(self):
        getter = _RecordingGetter(
            _payload(license_expression="MIT"),
        )
        info = _pypi.fetch("a", "1.0", cache_dir=None, http_get=getter)
        assert info.expression == "MIT"

    def test_classifiers_collected(self):
        getter = _RecordingGetter(
            _payload(
                classifiers=[
                    "License :: OSI Approved :: MIT License",
                    "Programming Language :: Python :: 3",
                ],
            ),
        )
        info = _pypi.fetch("a", "1.0", cache_dir=None, http_get=getter)
        assert info.classifiers == ("License :: OSI Approved :: MIT License",)

    def test_legacy_license_field(self):
        getter = _RecordingGetter(
            _payload(license_field="See LICENSE.txt"),
        )
        info = _pypi.fetch("a", "1.0", cache_dir=None, http_get=getter)
        assert info.raw_license == "See LICENSE.txt"
        assert info.expression is None

    def test_url_is_quoted(self):
        # Package names like "foo.bar" or versions with quotes must end
        # up properly URL-encoded.
        getter = _RecordingGetter(_payload())
        _pypi.fetch("foo.bar", "1.0+local", cache_dir=None, http_get=getter)
        assert getter.calls == [
            "https://pypi.org/pypi/foo.bar/1.0%2Blocal/json",
        ]

    def test_cache_round_trip(self, tmp_path):
        getter = _RecordingGetter(_payload(license_expression="MIT"))

        first = _pypi.fetch("a", "1.0", cache_dir=tmp_path, http_get=getter)
        second = _pypi.fetch("a", "1.0", cache_dir=tmp_path, http_get=getter)

        assert first == second
        # Second call must come from disk, not the network.
        assert len(getter.calls) == 1

    def test_corrupt_cache_entry_is_refetched(self, tmp_path):
        # Drop a non-JSON file at the expected cache path; fetch should
        # treat it as a miss and refresh.
        cache_path = tmp_path / "a-1.0.json"
        cache_path.write_text("not json")
        getter = _RecordingGetter(_payload(license_expression="MIT"))
        info = _pypi.fetch("a", "1.0", cache_dir=tmp_path, http_get=getter)
        assert info.expression == "MIT"
        assert len(getter.calls) == 1


class TestDefaultCacheDir:
    def test_falls_back_to_dot_cache(self):
        path = _pypi.default_cache_dir(env={})
        assert path == Path.home() / ".cache" / "amigpl" / "pypi"

    def test_honors_xdg_cache_home(self, tmp_path):
        path = _pypi.default_cache_dir(env={"XDG_CACHE_HOME": str(tmp_path)})
        assert path == tmp_path / "amigpl" / "pypi"


class TestErrors:
    def test_pypi_error_is_raised(self):
        def boom(url, *, timeout):
            raise _pypi.PyPIError("nope")

        with pytest.raises(_pypi.PyPIError, match="nope"):
            _pypi.fetch("a", "1", cache_dir=None, http_get=boom)


class TestSparsePayload:
    """
    Ensure ``_to_metadata`` tolerates PyPI responses with missing
    optional fields.  PyPI shouldn't omit ``name`` or ``version`` in
    practice, but downstream code shouldn't crash if a fixture or proxy
    does.
    """

    def test_payload_missing_name(self):
        getter = _RecordingGetter({"info": {"version": "1.0"}})
        info = _pypi.fetch("a", "1", cache_dir=None, http_get=getter)
        assert info.expression is None

    def test_payload_missing_version(self):
        getter = _RecordingGetter({"info": {"name": "x"}})
        info = _pypi.fetch("a", "1", cache_dir=None, http_get=getter)
        assert info.expression is None

    def test_payload_missing_info_entirely(self):
        getter = _RecordingGetter({})
        info = _pypi.fetch("a", "1", cache_dir=None, http_get=getter)
        assert info.expression is None
        assert info.classifiers == ()
