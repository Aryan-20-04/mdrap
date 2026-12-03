"""Cross-platform durability helpers (POSIX fsync / macOS F_FULLFSYNC)."""

from __future__ import annotations

import errno
import logging
import os
import sys

try:
    import fcntl
except ImportError:
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger("mdrap.durability")

__stability__ = "stable"


def fsync_fd(fd: int) -> None:
    """Flush OS file buffers to physical durable storage.

    On macOS (``darwin``), standard ``os.fsync()`` flushes only to the drive
    controller's volatile write cache. ``fcntl.fcntl(fd, fcntl.F_FULLFSYNC)``
    issues the physical hardware barrier required to survive power loss,
    falling back to ``os.fsync(fd)`` only when the underlying filesystem does
    not support ``F_FULLFSYNC`` (``ENOTSUP``, ``EINVAL``, ``ENOTTY``).
    """
    if sys.platform == "darwin" and fcntl is not None and hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError as exc:
            if exc.errno not in (errno.ENOTSUP, errno.EINVAL, errno.ENOTTY):
                raise
    os.fsync(fd)


def fsync_dir(dirpath: str) -> None:
    """Fsync parent directory on POSIX platforms for atomic rename/unlink durability."""
    if os.name == "nt":
        return
    try:
        dir_fd = os.open(dirpath, os.O_RDONLY)
    except OSError as exc:
        logger.warning(
            "[durability] Cannot open directory %s for fsync: %s", dirpath, exc
        )
        return
    try:
        try:
            fsync_fd(dir_fd)
        except OSError as exc:
            if exc.errno in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
                logger.debug(
                    "[durability] Directory fsync unsupported on %s: %s", dirpath, exc
                )
            else:
                logger.warning(
                    "[durability] Directory fsync failed on %s: %s", dirpath, exc
                )
                raise
    finally:
        os.close(dir_fd)
