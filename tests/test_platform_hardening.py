"""Tests for Phase 1 platform hardening: F_FULLFSYNC, SHM limits, C-API bounds, security, fallback warnings."""

from __future__ import annotations

import errno
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from mdrap import _durability
from mdrap.client import Client, AsyncClient
from mdrap.live import LiveConnector
from mdrap.shm import normalize_shm_name


def test_fsync_fd_uses_f_fullfsync_on_darwin() -> None:
    """On macOS (darwin), fsync_fd must call fcntl(F_FULLFSYNC) before falling back."""
    fake_fcntl = mock.MagicMock()
    fake_fcntl.F_FULLFSYNC = 51
    with (
        mock.patch.object(_durability.sys, "platform", "darwin"),
        mock.patch.object(_durability, "fcntl", fake_fcntl),
        mock.patch.object(_durability.os, "fsync") as mock_fsync,
    ):
        _durability.fsync_fd(99)
        fake_fcntl.fcntl.assert_called_once_with(99, 51)
        mock_fsync.assert_not_called()


def test_fsync_fd_darwin_enotsup_falls_back_to_os_fsync() -> None:
    """ENOTSUP on macOS virtual/non-local mounts falls back to os.fsync()."""
    fake_fcntl = mock.MagicMock()
    fake_fcntl.F_FULLFSYNC = 51
    fake_fcntl.fcntl.side_effect = OSError(errno.ENOTSUP, "Operation not supported")
    with (
        mock.patch.object(_durability.sys, "platform", "darwin"),
        mock.patch.object(_durability, "fcntl", fake_fcntl),
        mock.patch.object(_durability.os, "fsync") as mock_fsync,
    ):
        _durability.fsync_fd(77)
        mock_fsync.assert_called_once_with(77)


def test_fsync_fd_darwin_real_io_error_propagates() -> None:
    """Real EIO failures from F_FULLFSYNC must propagate loudly and not silently pass."""
    fake_fcntl = mock.MagicMock()
    fake_fcntl.F_FULLFSYNC = 51
    fake_fcntl.fcntl.side_effect = OSError(errno.EIO, "I/O error")
    with (
        mock.patch.object(_durability.sys, "platform", "darwin"),
        mock.patch.object(_durability, "fcntl", fake_fcntl),
        pytest.raises(OSError, match="I/O error"),
    ):
        _durability.fsync_fd(88)


def test_normalize_shm_name_darwin_29_char_limit_and_traversal() -> None:
    """Bare SHM names must stay <= 29 chars ('/' + 29 + NUL <= 31B) and reject dots/slashes."""
    exact_29 = "a" * 29
    assert normalize_shm_name(exact_29) == exact_29
    over_30 = "b" * 30
    hashed = normalize_shm_name(over_30)
    assert len(hashed) <= 29
    assert len("/" + hashed + "\x00") <= 31

    for bad in (".", "..", "/..", "foo/bar", "foo\\bar", "bad\x00name"):
        with pytest.raises(ValueError, match="Invalid shared memory name"):
            normalize_shm_name(bad)


def test_fastpath_c_api_bounds_and_error_guards() -> None:
    """Verify _fastpath_c rejects tiny/unaligned SHM buffers and overflowing integers cleanly."""
    try:
        from mdrap import _fastpath_c
    except ImportError:
        pytest.skip("_fastpath_c extension not compiled")

    with pytest.raises(ValueError, match=">= 64 bytes"):
        _fastpath_c.shm_head_v3(b"x")
    with pytest.raises(ValueError, match=">= 64 bytes"):
        _fastpath_c.shm_epoch_v3(bytearray(32))

    buf = bytearray(128)
    unaligned = memoryview(buf)[1:]
    with pytest.raises(ValueError, match="8-byte aligned"):
        _fastpath_c.shm_head_v3(unaligned)

    with pytest.raises((OverflowError, TypeError)):
        _fastpath_c.shm_read_slot_v3(buf, -1, 0)


def test_http_client_and_live_reject_non_http_schemes() -> None:
    """URLs using file:// or non-HTTP schemes must be rejected before urlopen."""
    c = Client(base_url="file:///etc/passwd")
    with pytest.raises(ValueError, match="only http and https"):
        c.health()

    ac = AsyncClient(base_url="file:///etc/passwd")
    with pytest.raises(ValueError, match="only http and https"):
        ac._request_sync("GET", "")

    live = LiveConnector()
    with pytest.raises(ValueError, match="only http and https"):
        live._get_json("file:///etc/passwd")


def test_columnar_partition_by_rejects_sql_injection(tmp_path: Path) -> None:
    """ColumnarDuckDB.export_parquet must reject invalid partition_by columns before SQL execution."""
    try:
        from mdrap.columnar import ColumnarStore
    except ImportError:
        pytest.skip("columnar module unavailable")
    try:
        store = ColumnarStore(str(tmp_path / "col.duckdb"))
    except ImportError:
        pytest.skip("duckdb not installed")
    try:
        with pytest.raises(ValueError, match="Unsupported partition_by"):
            store.export_parquet(
                str(tmp_path / "out"),
                partition_by=["date); DROP TABLE canonical_ticks; --"],
            )
    finally:
        store.close()


def test_pure_python_fallback_emits_clear_warning() -> None:
    """When native library cannot load without MDRAP_DISABLE_FASTPATH, fastpath warns cleanly."""
    env = dict(os.environ)
    env.pop("MDRAP_DISABLE_FASTPATH", None)
    code = (
        "import importlib, os, sys, warnings, unittest.mock as m\n"
        "import mdrap\n"
        "import mdrap.fastpath as fp\n"
        "if hasattr(mdrap, '_fastpath_c'):\n"
        "    delattr(mdrap, '_fastpath_c')\n"
        "orig_isfile = os.path.isfile\n"
        "def fake_isfile(p):\n"
        "    if '_fastpath_native' in str(p) or 'fastpath.' in str(p):\n"
        "        return False\n"
        "    return orig_isfile(p)\n"
        "with warnings.catch_warnings(record=True) as w:\n"
        "    warnings.simplefilter('always')\n"
        "    with m.patch.dict(sys.modules, {'mdrap._fastpath_c': None}):\n"
        "        with m.patch.object(os.path, 'isfile', side_effect=fake_isfile):\n"
        "            importlib.reload(fp)\n"
        "msgs = [str(x.message) for x in w if issubclass(x.category, UserWarning)]\n"
        "assert any('pure-Python fallback' in msg for msg in msgs), msgs\n"
        "assert fp.FALLBACK_REASON is not None\n"
    )
    res = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert res.returncode == 0
