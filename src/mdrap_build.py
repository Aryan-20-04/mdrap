"""Setuptools commands for producing reproducible MDRAP package contents."""

from __future__ import annotations

import os
import shutil
import sys
from setuptools.command.build_ext import build_ext
from setuptools.command.build_py import build_py

_CORE_MODULES = {
    "__init__",
    "_version",
    "analytics",
    "archive",
    "audit_format",
    "bbo",
    "client",
    "config",
    "fastpath",
    "gateway",
    "metrics",
    "models",
    "pipeline",
    "plugins",
    "protocol",
    "protocols",
    "quality",
    "quarantine",
    "reconciliation",
    "rules",
    "sbe",
    "security",
    "shm",
    "symbology",
    "watchdog",
}


class CleanBuildPy(build_py):
    """Build package contents cleanly for either pure-Python or native platform wheels."""

    def run(self) -> None:
        shutil.rmtree(self.build_lib, ignore_errors=True)
        super().run()
        pure_wheel = os.environ.get("MDRAP_PURE_WHEEL", "").lower() in (
            "1",
            "true",
            "yes",
        )
        if pure_wheel:
            # Strip compiled binaries when explicitly building a universal PEP 427 pure wheel.
            for root, _, files in os.walk(self.build_lib):
                for file in files:
                    if (
                        file.endswith((".dll", ".so", ".pyd", ".dylib", ".exe"))
                        or file == "mdrap-core"
                    ):
                        try:
                            os.remove(os.path.join(root, file))
                        except OSError:
                            pass
            return

        # For native platform wheels, ensure compiled shared library / core binary are bundled alongside Python modules.
        src_pkg = os.path.abspath(os.path.join(os.path.dirname(__file__), "mdrap"))
        dst_pkg = os.path.join(self.build_lib, "mdrap")
        os.makedirs(dst_pkg, exist_ok=True)
        native_candidates = (
            ["_fastpath_native.dll", "mdrap-core.exe"]
            if sys.platform == "win32"
            else (
                ["_fastpath_native.dylib", "_fastpath_native.so", "mdrap-core"]
                if sys.platform == "darwin"
                else ["_fastpath_native.so", "mdrap-core"]
            )
        )
        missing_native = not any(
            os.path.isfile(os.path.join(src_pkg, name))
            for name in native_candidates
            if name.startswith("_fastpath_native")
        )
        if missing_native:
            try:
                src_root = os.path.dirname(os.path.abspath(__file__))
                if src_root not in sys.path:
                    sys.path.insert(0, src_root)
                from mdrap import build_fastpath

                build_fastpath.build(target_dir=src_pkg, quiet=True)
            except Exception:
                pass
        for name in native_candidates:
            src_file = os.path.join(src_pkg, name)
            if os.path.isfile(src_file):
                shutil.copy2(src_file, os.path.join(dst_pkg, name))


class FastpathBuildExt(build_ext):
    """Compile _fastpath_c cleanly using setuptools or build_fastpath MinGW fallback on Windows."""

    def _run_mingw_fallback(self) -> None:
        src_root = os.path.dirname(os.path.abspath(__file__))
        if src_root not in sys.path:
            sys.path.insert(0, src_root)
        from mdrap import build_fastpath

        ext_path = self.get_ext_fullpath("mdrap._fastpath_c")
        target_dir = os.path.dirname(os.path.abspath(ext_path))
        os.makedirs(target_dir, exist_ok=True)
        if not build_fastpath.build_extension(target_dir=target_dir, quiet=False):
            raise RuntimeError("build_fastpath.build_extension() failed")

    def run(self) -> None:
        if sys.platform == "win32" and not shutil.which("cl") and shutil.which("gcc"):
            self._run_mingw_fallback()
            return
        try:
            super().run()
        except Exception:
            if sys.platform == "win32" and shutil.which("gcc"):
                self._run_mingw_fallback()
            else:
                raise
