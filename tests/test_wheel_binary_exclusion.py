"""
Adversarial test verifying PEP 427 pure Python wheel compliance (VULN-03).
Asserts that built pure-Python wheels do not bundle platform-specific compiled binaries.
"""

import os
import pathlib
import subprocess
import sys
import zipfile
from email.parser import Parser


def test_pure_wheel_contains_no_compiled_binaries(tmp_path):
    """Build and inspect a fresh universal wheel in the test's isolated temp dir."""
    repo_root = pathlib.Path(__file__).resolve().parents[1]
    wheel_dir = tmp_path / "wheelhouse"
    wheel_dir.mkdir()
    env = dict(os.environ)
    env["MDRAP_PURE_WHEEL"] = "1"
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--outdir",
            str(wheel_dir),
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"build --wheel failed with exit code {res.returncode}.\n"
            f"Working directory: {repo_root}\n"
            f"Python executable: {sys.executable}\n"
            f"--- BUILD STDOUT ---\n{res.stdout}\n"
            f"--- BUILD STDERR ---\n{res.stderr}"
        )

    from mdrap._version import __version__

    wheels = sorted(wheel_dir.glob("mdrap_core-*.whl"))
    assert len(wheels) == 1, f"Expected one fresh core wheel, found {wheels}"
    latest_wheel = wheels[0]
    assert latest_wheel.name == f"mdrap_core-{__version__}-py3-none-any.whl"
    leaked_binaries = []

    with zipfile.ZipFile(latest_wheel, "r") as z:
        metadata_path = f"mdrap_core-{__version__}.dist-info/METADATA"
        wheel_path = f"mdrap_core-{__version__}.dist-info/WHEEL"
        metadata = Parser().parsestr(z.read(metadata_path).decode("utf-8"))
        wheel_metadata = z.read(wheel_path).decode("utf-8")
        assert metadata["Version"] == __version__
        assert "Tag: py3-none-any" in wheel_metadata
        for name in z.namelist():
            if name.lower().endswith((".dll", ".so", ".pyd", ".dylib")):
                leaked_binaries.append(name)

    assert len(leaked_binaries) == 0, (
        f"PEP 427 violation: Pure-Python wheel '{latest_wheel}' contains compiled binaries: {leaked_binaries}"
    )


def test_native_wheel_bundles_compiled_binaries(tmp_path):
    """When MDRAP_PURE_WHEEL is unset and a compiler exists, built wheel bundles native C libs."""
    import shutil

    if not (shutil.which("gcc") or shutil.which("clang") or shutil.which("cl")):
        raise RuntimeError("No C compiler available to build native wheel")

    repo_root = pathlib.Path(__file__).resolve().parents[1]
    wheel_dir = tmp_path / "native_wheelhouse"
    wheel_dir.mkdir()
    env = dict(os.environ)
    env.pop("MDRAP_PURE_WHEEL", None)
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(wheel_dir),
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"Native wheel build failed:\n{res.stdout}\n{res.stderr}")

    wheels = sorted(wheel_dir.glob("*.whl"))
    assert len(wheels) == 1
    wheel_path = wheels[0]
    assert not wheel_path.name.endswith("-py3-none-any.whl"), (
        f"Native wheel must carry platform tag, got {wheel_path.name}"
    )
    with zipfile.ZipFile(wheel_path, "r") as z:
        names = z.namelist()
    native_libs = [n for n in names if "_fastpath_native." in n or "_fastpath_c" in n]
    assert native_libs, f"Native wheel missing compiled fastpath libs: {names}"
