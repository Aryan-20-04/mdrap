"""Tests for mdrap quickstart, mdrap doctor upgrades, and CLI error hints."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def _run_cli(
    *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    run_env = os.environ.copy()
    run_env.setdefault("NO_COLOR", "1")
    if env:
        run_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "mdrap.cli", *args],
        capture_output=True,
        text=True,
        timeout=30,
        env=run_env,
    )


def test_quickstart_json_and_wal_persistence(tmp_path: Path) -> None:
    wal_dir = tmp_path / "wal"
    proc = _run_cli("quickstart", "--json", "--wal-dir", str(wal_dir))
    assert proc.returncode == 0, proc.stderr + proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["status"] == "OK"
    assert payload["events_processed"] == 100
    assert payload["counts"] == {"VALID": 98, "SUSPICIOUS": 1, "INVALID": 1}
    assert payload["wal_recovered_records"] == 100
    anomalies = {
        (a["instrument"], a["seq"]): a["reasons"] for a in payload["anomalies"]
    }
    assert anomalies[("BTC/USD", 16)] == ["SEQUENCE_GAP"]
    assert anomalies[("AAPL", 25)] == ["CROSSED_QUOTE"]
    assert wal_dir.is_dir() and any(wal_dir.iterdir())


def test_quickstart_alias_qs(tmp_path: Path) -> None:
    proc = _run_cli("qs", "--json", "--wal-dir", str(tmp_path / "wal_alias"))
    assert proc.returncode == 0, proc.stderr + proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["events_processed"] == 100


def test_doctor_json_probes_and_os_lib_name() -> None:
    proc = _run_cli("doctor", "--json")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["status"] in ("HEALTHY", "DEGRADED")
    assert isinstance(payload["degraded_reasons"], list)

    accel = payload["acceleration"]
    if sys.platform == "win32":
        assert accel["native_lib_name"] == "_fastpath_native.dll"
    elif sys.platform == "darwin":
        assert accel["native_lib_name"] == "_fastpath_native.dylib"
    else:
        assert accel["native_lib_name"] == "_fastpath_native.so"

    probe = accel["shm_roundtrip_probe"]
    assert probe["ok"] is True
    assert probe["error"] is None
    assert probe["latency_us"] >= 0.0

    durability = payload["storage_io"]["durability_primitive"]
    assert durability in ("os.fsync", "F_FULLFSYNC")


def test_doctor_degraded_when_fastpath_disabled() -> None:
    proc = _run_cli("doctor", "--json", env={"MDRAP_DISABLE_FASTPATH": "1"})
    assert proc.returncode == 0, proc.stderr + proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["status"] in ("HEALTHY", "DEGRADED")
    assert any(
        d.get("component") == "native_fastpath" and d.get("fix")
        for d in payload["degraded_reasons"]
    )
    assert payload["acceleration"]["has_native_fastpath"] is False


def test_cli_error_hints_for_active_commands() -> None:
    proc = _run_cli("quickstart", "--bogus-flag")
    assert proc.returncode == 2
    assert "mdrap quickstart" in proc.stderr

    proc_doc = _run_cli("doctor", "--bogus-flag")
    assert proc_doc.returncode == 2
    assert "mdrap doctor" in proc_doc.stderr

    proc_live = _run_cli("live", "BTC/USD", "--bogus-flag")
    assert proc_live.returncode == 2
    assert "mdrap live" in proc_live.stderr

    proc_depth = _run_cli("depth", "BTC/USD", "--bogus-flag")
    assert proc_depth.returncode == 2
    assert "mdrap depth" in proc_depth.stderr

    proc_typo = _run_cli("quickstarrt", "--json")
    assert proc_typo.returncode == 0, proc_typo.stderr
    assert "Auto-correcting 'quickstarrt' -> 'quickstart'" in proc_typo.stderr
    assert json.loads(proc_typo.stdout)["events_processed"] == 100
