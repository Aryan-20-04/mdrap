"""Setuptools build configuration supporting native platform wheels and pure-Python wheels."""

from __future__ import annotations

import os
import shutil
import sys
from setuptools import Extension, setup

PURE_WHEEL = os.environ.get("MDRAP_PURE_WHEEL", "").lower() in ("1", "true", "yes")


def _build_ext_modules() -> list[Extension]:
    if PURE_WHEEL:
        return []
    if not (shutil.which("gcc") or shutil.which("clang") or shutil.which("cl")):
        return []

    extra_compile_args: list[str] = []
    extra_link_args: list[str] = []
    if sys.platform != "win32":
        extra_compile_args = ["-O3", "-std=c11", "-fPIC"]
        if sys.platform == "linux":
            extra_link_args = ["-lm", "-lpthread"]
        else:
            extra_link_args = ["-lm"]

    return [
        Extension(
            "mdrap._fastpath_c",
            sources=["src/mdrap/_fastpath_c.c"],
            include_dirs=["src/mdrap"],
            extra_compile_args=extra_compile_args,
            extra_link_args=extra_link_args,
        )
    ]


setup(ext_modules=_build_ext_modules())
