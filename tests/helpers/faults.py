"""MDRAP platform-independent fault injection helpers for universal testing."""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import threading
from typing import Callable
from unittest import mock

_FSYNC_FD_MODULES = (
    "mdrap._durability",
    "mdrap.archive",
    "mdrap.engine",
    "mdrap.facade",
    "mdrap.ingestlog",
    "mdrap.journal",
    "mdrap.pipeline",
    "mdrap.provenance",
    "mdrap.storage_audit",
)


@contextlib.contextmanager
def intercept_fsync(
    handler: BaseException | Callable[[int, Callable[[int], None]], None],
):
    """Intercept platform durability syncs across os.fsync and fsync_fd (including macOS F_FULLFSYNC).

    ``handler`` may be an exception instance raised on every sync, or a callable
    ``(fd, real_sync) -> None`` receiving the file descriptor and unpatched sync helper.
    """
    from mdrap import _durability

    modules = [importlib.import_module(name) for name in _FSYNC_FD_MODULES]
    real_fsync = os.fsync
    real_fsync_fd = _durability.fsync_fd
    state = threading.local()

    def _invoke(fd: int, real_sync: Callable[[int], None]) -> None:
        if getattr(state, "active", False):
            real_sync(fd)
            return
        state.active = True
        try:
            if isinstance(handler, BaseException):
                raise handler
            handler(fd, real_sync)
        finally:
            state.active = False

    def _wrapped_fsync_fd(fd: int) -> None:
        _invoke(fd, real_fsync_fd)

    def _wrapped_os_fsync(fd: int) -> None:
        _invoke(fd, real_fsync)

    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch("os.fsync", _wrapped_os_fsync))
        for mod in modules:
            if hasattr(mod, "fsync_fd"):
                stack.enter_context(
                    mock.patch.object(mod, "fsync_fd", _wrapped_fsync_fd)
                )
        yield


@contextlib.contextmanager
def fail_commit_fsync(exc: Exception | None = None):
    """Context manager that injects an I/O fault specifically at the commit fsync of append_batch.

    Targeting is invariant across POSIX and Windows because directory sync
    and rotation syncs are bypassed; only when the immediate caller is 'append_batch'
    does this hook trigger the fault.
    """
    if exc is None:
        exc = OSError(5, "EIO injected at batch commit boundary")

    skip = (
        "_caller_name",
        "hook",
        "_invoke",
        "_wrapped_fsync_fd",
        "_wrapped_os_fsync",
        "_execute_mock_call",
        "_mock_call",
        "__call__",
        "fail_commit_fsync",
        "fsync_fd",
    )

    def _caller_name() -> str:
        frame = sys._getframe(1)
        while frame and frame.f_code.co_name in skip:
            frame = frame.f_back
        return frame.f_code.co_name if frame else ""

    def hook(fd: int, real_sync: Callable[[int], None]) -> None:
        if _caller_name() == "append_batch":
            raise exc
        real_sync(fd)

    with intercept_fsync(hook):
        yield
