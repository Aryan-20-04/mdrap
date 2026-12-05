"""Durable Segmented Write-Ahead IngestLog for MDRAP.

Provides write-ahead event durability with segmented files, length framing,
CRC32 validation, torn-tail detection, segment rotation, configurable fsync
policies, and checkpoint-aware retention.
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass, field
import hashlib
import json
import logging
import os
import struct
import threading
import time
import zlib
from enum import IntEnum
from typing import Any, Iterator

from ._durability import fsync_dir, fsync_fd
from .models import AckStatus, OperationalMode, RawEvent, RecoveryError

__stability__ = "stable"


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (bytes, bytearray)):
        return obj.hex()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


logger = logging.getLogger(__name__)


# Constants & Binary Layout
LOG_MAGIC = b"MDRAPILG"  # 8 bytes
LOG_VERSION_V0 = 0  # Legacy unversioned frame header (v3.0 - v3.1.2)
LOG_VERSION_V1 = 1
LOG_VERSION_V2 = 2
LOG_VERSION = LOG_VERSION_V2  # uint16 (2 bytes)
SUPPORTED_LOG_VERSIONS = (LOG_VERSION_V0, LOG_VERSION_V1, LOG_VERSION_V2)

SEGMENT_HEADER_FORMAT = (
    ">8sHQd6s"  # magic(8), ver(2), start_offset(8), ts(8), res(6) = 32 bytes
)
SEGMENT_HEADER_SIZE = struct.calcsize(SEGMENT_HEADER_FORMAT)  # 32

FRAME_MAGIC = 0xAA55  # uint16 (2 bytes)
FRAME_HEADER_FORMAT = (
    ">HHQdII"  # magic(2), ver(2), offset(8), ts(8), length(4), crc32(4) = 28 bytes
)
FRAME_HEADER_SIZE = struct.calcsize(FRAME_HEADER_FORMAT)  # 28


def compute_frame_crc(
    hdr_prefix: bytes, payload_bytes: bytes, version: int = LOG_VERSION
) -> int:
    """Compute frame CRC32.

    In format version 1, CRC covers payload only.
    In format version 2 (F-06, W-08), CRC covers both 24-byte header prefix and payload,
    guaranteeing any bit-flip in magic, offset, timestamp, or length is detected.
    """
    if version >= 2:
        c = zlib.crc32(hdr_prefix)
        return zlib.crc32(payload_bytes, c) & 0xFFFFFFFF
    return zlib.crc32(payload_bytes) & 0xFFFFFFFF


def pack_frame_header(
    offset: int,
    now: float,
    payload_len: int,
    payload_bytes: bytes,
    version: int = LOG_VERSION,
) -> bytes:
    """Pack 28-byte frame header with CRC32."""
    hdr_prefix = struct.pack(
        ">HHQdI",
        FRAME_MAGIC,
        version,
        offset,
        now,
        payload_len,
    )
    crc = compute_frame_crc(hdr_prefix, payload_bytes, version)
    return hdr_prefix + struct.pack(">I", crc)


# Configurable segment limits (§12, §26)
SEGMENT_LIMIT_LITE = 10 * 1024 * 1024  # 10 MB (Lite / Potato PC profile)
SEGMENT_LIMIT_STANDARD = 64 * 1024 * 1024  # 64 MB (Standard / Workstation profile)
SEGMENT_LIMIT_ULTRA = 256 * 1024 * 1024  # 256 MB (Ultra / Institutional profile)
DEFAULT_MAX_SEGMENT_BYTES = SEGMENT_LIMIT_LITE
MAX_FRAME_PAYLOAD_BYTES = (
    16 * 1024 * 1024
)  # 16 MB boundary ceiling to prevent OOM on corrupted lengths

# Sparse Index binary layout & geometry (Item 4.3 / N-14)
SPARSE_INDEX_MAGIC = b"MDIDX002"
SPARSE_INDEX_HDR_FORMAT = ">8sIIQQI"  # magic(8), interval(4), count(4), file_size(8), last_offset(8), crc(4) = 36 bytes
SPARSE_INDEX_HDR_SIZE = struct.calcsize(SPARSE_INDEX_HDR_FORMAT)  # 36
SPARSE_INDEX_ENTRY_FORMAT = ">QQ"  # offset(8), byte_pos(8) = 16 bytes
SPARSE_INDEX_ENTRY_SIZE = struct.calcsize(SPARSE_INDEX_ENTRY_FORMAT)  # 16
DEFAULT_SPARSE_INDEX_INTERVAL = 1024


def build_sparse_index(
    segment_path: str, interval: int = DEFAULT_SPARSE_INDEX_INTERVAL
) -> list[tuple[int, int]]:
    """Build or rebuild a verified binary sparse index of (offset, byte_pos) for a segment file.

    Fast-forwards past payload lengths without JSON parsing, achieving gigabyte-per-second
    sparse indexing throughput.
    """
    idx_path = os.path.splitext(segment_path)[0] + ".idx"
    entries: list[tuple[int, int]] = []

    if (
        not os.path.isfile(segment_path)
        or os.path.getsize(segment_path) < SEGMENT_HEADER_SIZE
    ):
        return entries

    seg_size = os.path.getsize(segment_path)
    last_offset = -1

    with open(segment_path, "rb") as f:
        hdr = f.read(SEGMENT_HEADER_SIZE)
        if len(hdr) < SEGMENT_HEADER_SIZE:
            return entries

        while True:
            pos = f.tell()
            frame_hdr = f.read(FRAME_HEADER_SIZE)
            if len(frame_hdr) < FRAME_HEADER_SIZE:
                break
            f_magic, f_ver, offset, ts, length, expected_crc = struct.unpack(
                FRAME_HEADER_FORMAT, frame_hdr
            )
            if f_magic != FRAME_MAGIC or length > MAX_FRAME_PAYLOAD_BYTES:
                break

            last_offset = offset
            if offset % interval == 0 or not entries:
                entries.append((offset, pos))

            f.seek(length, os.SEEK_CUR)

    try:
        tmp_idx = idx_path + f".tmp.{os.getpid()}"
        partial_hdr = struct.pack(
            ">8sIIQQ",
            SPARSE_INDEX_MAGIC,
            interval,
            len(entries),
            seg_size,
            last_offset if last_offset >= 0 else 0,
        )
        entries_bytes = b"".join(
            struct.pack(SPARSE_INDEX_ENTRY_FORMAT, off, b_pos) for off, b_pos in entries
        )
        hdr_crc = zlib.crc32(partial_hdr + entries_bytes) & 0xFFFFFFFF
        with open(tmp_idx, "wb") as f_idx:
            f_idx.write(
                struct.pack(
                    SPARSE_INDEX_HDR_FORMAT,
                    SPARSE_INDEX_MAGIC,
                    interval,
                    len(entries),
                    seg_size,
                    last_offset if last_offset >= 0 else 0,
                    hdr_crc,
                )
            )
            f_idx.write(entries_bytes)
        os.replace(tmp_idx, idx_path)
    except Exception as exc:
        logger.debug("Failed writing sparse index file %s: %s", idx_path, exc)

    return entries


def load_sparse_index(
    segment_path: str, interval: int = DEFAULT_SPARSE_INDEX_INTERVAL
) -> list[tuple[int, int]]:
    """Load binary sparse index from disk, or build it on-the-fly if missing, stale, or corrupted."""
    idx_path = os.path.splitext(segment_path)[0] + ".idx"
    if os.path.isfile(idx_path) and os.path.isfile(segment_path):
        try:
            current_seg_size = os.path.getsize(segment_path)
            with open(idx_path, "rb") as f:
                hdr_bytes = f.read(SPARSE_INDEX_HDR_SIZE)
                if len(hdr_bytes) == SPARSE_INDEX_HDR_SIZE:
                    magic, intv, count, bound_size, last_off, exp_crc = struct.unpack(
                        SPARSE_INDEX_HDR_FORMAT, hdr_bytes
                    )
                    partial_hdr = struct.pack(
                        ">8sIIQQ", magic, intv, count, bound_size, last_off
                    )
                    if (
                        magic == SPARSE_INDEX_MAGIC
                        and bound_size == current_seg_size
                        and count > 0
                    ):
                        expected_data_len = count * SPARSE_INDEX_ENTRY_SIZE
                        data = f.read(expected_data_len)
                        if len(data) == expected_data_len:
                            actual_crc = zlib.crc32(partial_hdr + data) & 0xFFFFFFFF
                            if actual_crc == exp_crc:
                                entries = []
                                for i in range(count):
                                    off, b_pos = struct.unpack_from(
                                        SPARSE_INDEX_ENTRY_FORMAT,
                                        data,
                                        i * SPARSE_INDEX_ENTRY_SIZE,
                                    )
                                    if (
                                        b_pos >= current_seg_size
                                        or b_pos < SEGMENT_HEADER_SIZE
                                    ):
                                        entries = []
                                        break
                                    entries.append((off, b_pos))
                                if entries:
                                    return entries
        except Exception:
            pass
    return build_sparse_index(segment_path, interval=interval)


def _verify_candidate_frame(
    f: Any,
    candidate_pos: int,
    expected_offset: int,
    seg_file_size: int,
    default_ver: int = LOG_VERSION,
) -> bool:
    """Verify that candidate_pos points to a valid, uncorrupted frame matching expected_offset."""
    if (
        candidate_pos < SEGMENT_HEADER_SIZE
        or candidate_pos + FRAME_HEADER_SIZE > seg_file_size
    ):
        return False
    saved_pos = f.tell()
    try:
        f.seek(candidate_pos)
        frame_hdr_bytes = f.read(FRAME_HEADER_SIZE)
        if len(frame_hdr_bytes) < FRAME_HEADER_SIZE:
            return False
        f_magic, f_ver, offset, ts, length, expected_crc = struct.unpack(
            FRAME_HEADER_FORMAT, frame_hdr_bytes
        )
        if (
            f_magic != FRAME_MAGIC
            or offset != expected_offset
            or length > MAX_FRAME_PAYLOAD_BYTES
            or candidate_pos + FRAME_HEADER_SIZE + length > seg_file_size
        ):
            return False
        payload_bytes = f.read(length)
        if len(payload_bytes) < length:
            return False
        effective_ver = f_ver if f_ver in SUPPORTED_LOG_VERSIONS else default_ver
        actual_crc = compute_frame_crc(
            frame_hdr_bytes[:24], payload_bytes, version=effective_ver
        )
        return actual_crc == expected_crc
    except Exception:
        return False
    finally:
        f.seek(saved_pos)


GENESIS_HASH = "0" * 64
MANIFEST_FILENAME = "manifest.json"


@dataclass
class SegmentMetadata:
    """Metadata describing a sealed IngestLog segment and its cryptographic integrity."""

    segment_filename: str
    start_offset: int
    end_offset: int
    event_count: int
    file_bytes: int
    sha256: str
    prev_sha256: str
    created_ts: float = 0.0
    closed_ts: float = 0.0
    cumulative_event_count: int = 0
    purged: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SegmentMetadata:
        return cls(
            segment_filename=str(data["segment_filename"]),
            start_offset=int(data["start_offset"]),
            end_offset=int(data["end_offset"]),
            event_count=int(data["event_count"]),
            file_bytes=int(data["file_bytes"]),
            sha256=str(data["sha256"]),
            prev_sha256=str(data["prev_sha256"]),
            created_ts=float(data.get("created_ts", 0.0)),
            closed_ts=float(data.get("closed_ts", 0.0)),
            cumulative_event_count=int(data.get("cumulative_event_count", 0)),
            purged=bool(data.get("purged", False)),
        )


@dataclass
class LogManifest:
    """Cryptographic manifest documenting all sealed segments and tamper-evident hash chain."""

    schema_version: int = 1
    log_dir: str = ""
    manifest_hash: str = ""
    segments: list[SegmentMetadata] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "log_dir": self.log_dir,
            "manifest_hash": self.manifest_hash,
            "segments": [s.to_dict() for s in self.segments],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LogManifest:
        return cls(
            schema_version=int(data.get("schema_version", 1)),
            log_dir=str(data.get("log_dir", "")),
            manifest_hash=str(data.get("manifest_hash", "")),
            segments=[SegmentMetadata.from_dict(s) for s in data.get("segments", [])],
        )


class IngestLogError(Exception):
    """Base exception for IngestLog errors."""


class IngestLogCorruptError(IngestLogError):
    """Raised when an unrecoverable bit-flip or corruption is detected in the log body."""


class IngestLogPoisonedError(IngestLogError):
    """Raised when IngestLog has encountered an unrecoverable disk/IO corruption and must be reopened."""


class IngestLogLockedError(IngestLogError):
    """Raised when IngestLog directory is already locked by another process or instance."""


class IngestLog:
    """Segmented write-ahead log providing strictly framed event persistence."""

    def __init__(
        self,
        log_dir: str,
        fsync_policy: str = "always",
        max_segment_bytes: int = DEFAULT_MAX_SEGMENT_BYTES,
        lock: bool = True,
        sparse_index_interval: int = DEFAULT_SPARSE_INDEX_INTERVAL,
    ):
        self.log_dir = os.path.abspath(log_dir)
        os.makedirs(self.log_dir, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(self.log_dir, 0o700)
            except OSError:
                pass

        raw_policy = fsync_policy.lower()
        POLICY_ALIASES = {
            "every_event": "always",
            "batch": "grouped_by_time",
            "adaptive": "true_group_commit",
        }
        self.fsync_policy = POLICY_ALIASES.get(raw_policy, raw_policy)
        if self.fsync_policy not in (
            "always",
            "grouped_by_time",
            "grouped_by_size",
            "never",
            "true_group_commit",
        ):
            raise ValueError(f"Invalid fsync_policy: {fsync_policy}")

        self.max_segment_bytes = max_segment_bytes
        self.sparse_index_interval = max(1, sparse_index_interval)
        self._lock = threading.RLock()
        self._group_commit_cv = threading.Condition(self._lock)
        self._group_commit_flushing: bool = False
        self._next_offset = 0
        self._synced_offset: int = -1
        self._pending_sync_offset: int = -1
        self._current_file = None
        self._current_filename: str | None = None
        self._current_segment_start_offset = 0
        self._current_segment_bytes: int = 0
        self._bytes_since_flush: int = 0
        self._bytes_since_fsync = 0
        self._last_fsync_ts = time.time()
        self._is_poisoned: bool = False
        self.corrupted_frames_count: int = 0
        self.fsync_errors: int = 0
        self._last_fsync_error: Exception | None = None
        self._lock_file = None

        if lock:
            self._acquire_process_lock()

        try:
            self._recover_and_open()
            self._synced_offset = self._next_offset - 1
            self._pending_sync_offset = self._next_offset - 1
            if self.fsync_policy in ("grouped_by_time", "grouped_by_size"):
                self._flusher_stop = threading.Event()
                self._flusher_thread = threading.Thread(
                    target=self._flusher_loop,
                    name=f"IngestLog-Flusher-{os.path.basename(self.log_dir)}",
                    daemon=True,
                )
                self._flusher_thread.start()
            else:
                self._flusher_stop = None
                self._flusher_thread = None
        except Exception:
            if lock:
                self._release_process_lock()
            raise

    def _acquire_process_lock(self) -> None:
        """Acquire an exclusive advisory lock on the log directory to prevent concurrent writers."""
        lock_path = os.path.join(self.log_dir, ".lock")
        try:
            self._lock_file = open(lock_path, "a+b")
            self._lock_file.seek(0, os.SEEK_END)
            if self._lock_file.tell() == 0:
                self._lock_file.write(b"MDRAP_LOCK\n")
                self._lock_file.flush()
            self._lock_file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, IOError) as exc:
            if self._lock_file is not None:
                try:
                    self._lock_file.close()
                except Exception:
                    pass
                self._lock_file = None
            raise IngestLogLockedError(
                f"IngestLog directory '{self.log_dir}' is locked by another process or instance. "
                "Stop the active writer process or open a read-only reader with lock=False."
            ) from exc

    def _release_process_lock(self) -> None:
        """Release the exclusive advisory lock on the log directory."""
        if self._lock_file is not None and not self._lock_file.closed:
            try:
                self._lock_file.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                self._lock_file.close()
            except Exception:
                pass
            self._lock_file = None

    @property
    def next_offset(self) -> int:
        with self._lock:
            return self._next_offset

    @property
    def current_segment_path(self) -> str | None:
        with self._lock:
            return self._current_filename

    @property
    def is_poisoned(self) -> bool:
        with self._lock:
            return self._is_poisoned

    def _sync_dir(self) -> None:
        """Durable directory sync ensuring newly created or rotated segment files are committed to disk metadata."""
        fsync_dir(self.log_dir)

    def _segment_filename(self, start_offset: int) -> str:
        return os.path.join(self.log_dir, f"segment_{start_offset:012d}.log")

    def _list_segment_files(self) -> list[tuple[int, str]]:
        """List sorted (start_offset, filepath) for all segment files in log_dir."""
        segments = []
        if not os.path.exists(self.log_dir):
            return []
        for fname in os.listdir(self.log_dir):
            if fname.startswith("segment_") and fname.endswith(".log"):
                parts = fname[len("segment_") : -len(".log")]
                try:
                    start_offset = int(parts)
                    segments.append((start_offset, os.path.join(self.log_dir, fname)))
                except ValueError:
                    continue
        segments.sort(key=lambda x: x[0])
        return segments

    def _recover_and_open(self) -> None:
        """Scan existing segments, recover torn tails, and open the active segment."""
        with self._lock:
            segments = self._list_segment_files()
            if not segments:
                self._rotate_to_new_segment(0)
                return

            valid_segments = []
            highest_offset = -1
            for start_off, path in segments:
                highest_in_seg = self._verify_and_repair_segment(path)
                if (
                    os.path.exists(path)
                    and os.path.getsize(path) >= SEGMENT_HEADER_SIZE
                ):
                    valid_segments.append((start_off, path))
                if highest_in_seg > highest_offset:
                    highest_offset = highest_in_seg

            self._next_offset = highest_offset + 1 if highest_offset >= 0 else 0

            if not valid_segments:
                self._rotate_to_new_segment(self._next_offset)
                return

            last_start_offset, last_filepath = valid_segments[-1]
            # Open last segment in append/update mode
            self._current_segment_start_offset = last_start_offset
            self._current_filename = last_filepath
            self._current_file = open(last_filepath, "a+b")
            self._current_file.seek(0, os.SEEK_END)
            self._current_segment_bytes = self._current_file.tell()
            self._bytes_since_flush = 0

    def _verify_and_repair_segment(self, filepath: str) -> int:
        """Verify framing & CRC of a segment. Repair/truncate torn tail if present.

        Returns highest valid offset found in this segment (-1 if empty).
        """
        if not os.path.isfile(filepath):
            return -1

        size = os.path.getsize(filepath)
        if size < SEGMENT_HEADER_SIZE:
            # File smaller than header -> torn header, remove file so it is not reopened headerless
            logger.warning(
                "Segment file %s smaller than header (%d < %d); removing torn segment",
                filepath,
                size,
                SEGMENT_HEADER_SIZE,
            )
            try:
                os.remove(filepath)
            except OSError:
                with open(filepath, "wb") as f:
                    f.truncate(0)
            return -1

        highest_offset = -1
        valid_pos = 0

        with open(filepath, "r+b") as f:
            header_bytes = f.read(SEGMENT_HEADER_SIZE)
            magic, ver, seg_start, ts, res = struct.unpack(
                SEGMENT_HEADER_FORMAT, header_bytes
            )
            if magic != LOG_MAGIC or ver not in SUPPORTED_LOG_VERSIONS:
                raise IngestLogCorruptError(
                    f"Corrupt segment header in {filepath}: magic={magic!r}, ver={ver}"
                )

            if len(res) == 6:
                crc32 = struct.unpack(">I", res[:4])[0]
                if crc32 != 0:
                    expected_crc = zlib.crc32(header_bytes[:26]) & 0xFFFFFFFF
                    if crc32 != expected_crc:
                        raise IngestLogCorruptError(
                            f"Corrupt segment header CRC in {filepath}: expected {expected_crc:#010x}, got {crc32:#010x}"
                        )

            valid_pos = SEGMENT_HEADER_SIZE

            while True:
                pos = f.tell()
                frame_hdr_bytes = f.read(FRAME_HEADER_SIZE)
                if not frame_hdr_bytes:
                    # Clean EOF
                    break
                if len(frame_hdr_bytes) < FRAME_HEADER_SIZE:
                    # Torn tail during frame header write at EOF!
                    logger.warning(
                        "Torn tail detected in %s at pos %d (< frame header); truncating",
                        filepath,
                        pos,
                    )
                    self.corrupted_frames_count += 1
                    f.seek(valid_pos)
                    f.truncate(valid_pos)
                    f.flush()
                    break

                f_magic, f_ver, offset, f_ts, length, expected_crc = struct.unpack(
                    FRAME_HEADER_FORMAT, frame_hdr_bytes
                )
                if f_magic != FRAME_MAGIC:
                    # Check if this is zero-padded tail at EOF (e.g. filesystem block preallocation crash)
                    if frame_hdr_bytes == b"\x00" * FRAME_HEADER_SIZE:
                        f.seek(pos)
                        remaining = f.read()
                        if set(remaining) <= {0}:
                            logger.warning(
                                "Zeroed tail frame detected at pos %d (%d zero bytes) in %s; truncating torn tail",
                                pos,
                                len(remaining),
                                filepath,
                            )
                            f.seek(valid_pos)
                            f.truncate(valid_pos)
                            f.flush()
                            break
                    raise IngestLogCorruptError(
                        f"Invalid frame magic 0x{f_magic:04x} in {filepath} at pos {pos} (offset={offset}): corrupted segment"
                    )

                if length > MAX_FRAME_PAYLOAD_BYTES or length > self.max_segment_bytes:
                    raise IngestLogCorruptError(
                        f"Oversized frame length {length} exceeds maximum {MAX_FRAME_PAYLOAD_BYTES} in {filepath} at pos {pos}"
                    )

                payload_bytes = f.read(length)
                if len(payload_bytes) < length:
                    # Incomplete final frame at EOF!
                    logger.warning(
                        "Incomplete payload (%d < %d) at pos %d in %s; truncating torn frame",
                        len(payload_bytes),
                        length,
                        pos,
                        filepath,
                    )
                    self.corrupted_frames_count += 1
                    f.seek(valid_pos)
                    f.truncate(valid_pos)
                    f.flush()
                    break

                effective_ver = f_ver if f_ver in SUPPORTED_LOG_VERSIONS else ver
                actual_crc = compute_frame_crc(
                    frame_hdr_bytes[:24], payload_bytes, version=effective_ver
                )
                if actual_crc != expected_crc:
                    # CRC corruption!
                    # If this is the last frame before EOF, treat as torn write; if middle of file, corrupt error!
                    f.seek(0, os.SEEK_END)
                    is_at_end = f.tell() == pos + FRAME_HEADER_SIZE + length
                    if is_at_end:
                        logger.warning(
                            "CRC mismatch on final frame in %s; removing torn frame",
                            filepath,
                        )
                        self.corrupted_frames_count += 1
                        f.seek(valid_pos)
                        f.truncate(valid_pos)
                        f.flush()
                        break
                    else:
                        raise IngestLogCorruptError(
                            f"CRC mismatch in middle of {filepath} at offset {offset}: expected {expected_crc:#010x}, got {actual_crc:#010x}"
                        )

                valid_pos = pos + FRAME_HEADER_SIZE + length
                if offset > highest_offset:
                    highest_offset = offset

        if os.path.exists(filepath) and os.path.getsize(filepath) != size:
            idx_path = os.path.splitext(filepath)[0] + ".idx"
            try:
                if os.path.isfile(idx_path):
                    os.remove(idx_path)
            except OSError:
                pass
            try:
                build_sparse_index(filepath, interval=self.sparse_index_interval)
            except Exception:
                pass

        return highest_offset

    def _rotate_to_new_segment(self, start_offset: int) -> None:
        """Create and open a new segment file with a versioned header."""
        if self._current_file:
            try:
                self._current_file.flush()
                fsync_fd(self._current_file.fileno())
                self._current_file.close()
            except Exception as exc:
                self.fsync_errors += 1
                logger.warning("Closing previous segment raised: %s", exc)
            if self._current_filename:
                prev_end = (
                    self._next_offset - 1
                    if self._next_offset > self._current_segment_start_offset
                    else self._current_segment_start_offset - 1
                )
                try:
                    self._record_segment_closure(
                        self._current_filename,
                        self._current_segment_start_offset,
                        prev_end,
                    )
                    build_sparse_index(
                        self._current_filename, interval=self.sparse_index_interval
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed recording segment closure on rotation: %s", exc
                    )

        filename = self._segment_filename(start_offset)
        now_ts = time.time()
        partial_hdr = struct.pack(
            ">8sHQd", LOG_MAGIC, LOG_VERSION, start_offset, now_ts
        )
        hdr_crc = zlib.crc32(partial_hdr) & 0xFFFFFFFF
        hdr_res = struct.pack(">I2s", hdr_crc, b"\x00\x00")
        hdr = struct.pack(
            SEGMENT_HEADER_FORMAT,
            LOG_MAGIC,
            LOG_VERSION,
            start_offset,
            now_ts,
            hdr_res,
        )
        try:
            with open(filename, "wb") as f:
                f.write(hdr)
                f.flush()
                fsync_fd(f.fileno())

            if os.name == "posix":
                try:
                    os.chmod(filename, 0o600)
                except OSError:
                    pass

            # Durable directory sync
            self._sync_dir()

            self._current_filename = filename
            self._current_segment_start_offset = start_offset
            self._current_file = open(filename, "a+b")
            self._current_file.seek(0, os.SEEK_END)
            self._current_segment_bytes = self._current_file.tell()
            self._bytes_since_flush = 0
            self._bytes_since_fsync = 0
        except Exception:
            self._is_poisoned = True
            raise

    def append(self, raw: RawEvent | dict) -> int:
        """Append an event to the log. Returns the assigned offset after durability ACK.

        Never ACK before the configured durability boundary is satisfied!
        """
        with self._lock:
            if self._is_poisoned:
                raise IngestLogPoisonedError(
                    "IngestLog is in a poisoned state due to unrecoverable I/O rollback failure; reopen required"
                )

            if isinstance(raw, RawEvent):
                recv_ts = (
                    raw.receive_timestamp if raw.receive_timestamp else time.time()
                )
                record = {
                    "raw_id": raw.raw_id,
                    "source": raw.source,
                    "payload": raw.payload,
                    "receive_timestamp": recv_ts,
                }
                if getattr(raw, "session_id", None):
                    record["session_id"] = raw.session_id
                if getattr(raw, "wire", None):
                    wire_val = raw.wire
                    if isinstance(wire_val, (bytes, bytearray, memoryview)):
                        record["wire"] = bytes(wire_val).hex()
                    elif isinstance(wire_val, str):
                        record["wire"] = wire_val
            elif isinstance(raw, dict):
                record = dict(raw)
                if not record.get("receive_timestamp"):
                    record["receive_timestamp"] = time.time()
            else:
                raise TypeError(f"Expected RawEvent or dict, got {type(raw).__name__}")

            # Architectural Decision (N5): RFC 3629 forbids UTF-8 encoding of lone surrogates
            # (U+D800..U+DFFF). Using errors="replace" substitutes the Unicode Replacement Character
            # (U+FFFD), preventing serialization crashes and ensuring log append durability.
            try:
                payload_bytes = json.dumps(
                    record, separators=(",", ":"), ensure_ascii=False
                ).encode("utf-8")
            except (TypeError, UnicodeEncodeError):
                payload_bytes = json.dumps(
                    record,
                    separators=(",", ":"),
                    ensure_ascii=False,
                    default=_json_default,
                ).encode("utf-8", errors="replace")
            payload_len = len(payload_bytes)
            offset = self._next_offset
            now = time.time()
            frame_hdr = pack_frame_header(
                offset, now, payload_len, payload_bytes, version=LOG_VERSION
            )

            # Check if active segment exceeds max_segment_bytes
            if self._current_file is None:
                self._rotate_to_new_segment(offset)
            else:
                curr_size = self._current_segment_bytes
                if curr_size + FRAME_HEADER_SIZE + payload_len > self.max_segment_bytes:
                    self._rotate_to_new_segment(offset)

            # Record write position for rollback on IO failure (e.g. disk full)
            write_pos = self._current_segment_bytes
            try:
                # Write frame
                self._current_file.write(frame_hdr)
                self._current_file.write(payload_bytes)
                frame_total_len = FRAME_HEADER_SIZE + payload_len
                self._current_segment_bytes += frame_total_len
                self._bytes_since_flush += frame_total_len
                if self.fsync_policy != "never" or self._bytes_since_flush >= 65536:
                    self._current_file.flush()
                    self._bytes_since_flush = 0
                self._bytes_since_fsync += frame_total_len

                # Advance offset and pending sync
                self._next_offset += 1
                self._pending_sync_offset = offset

                # Durability policy execution before ACK
                if self.fsync_policy == "always":
                    fsync_fd(self._current_file.fileno())
                    self._bytes_since_fsync = 0
                    self._synced_offset = offset
                elif self.fsync_policy == "grouped_by_size":
                    if self._bytes_since_fsync >= 64 * 1024:  # 64 KB threshold
                        fsync_fd(self._current_file.fileno())
                        self._bytes_since_fsync = 0
                        self._synced_offset = offset
                elif self.fsync_policy == "grouped_by_time":
                    now_ts = time.time()
                    if now_ts - self._last_fsync_ts >= 0.05:  # 50 ms
                        fsync_fd(self._current_file.fileno())
                        self._last_fsync_ts = now_ts
                        self._bytes_since_fsync = 0
                        self._synced_offset = offset
                elif self.fsync_policy == "true_group_commit":
                    my_offset = offset
                    while self._synced_offset < my_offset:
                        if self._is_poisoned:
                            raise IngestLogPoisonedError(
                                "IngestLog is in a poisoned state during true group commit"
                            )
                        if not self._group_commit_flushing:
                            self._group_commit_flushing = True
                            target_offset = self._pending_sync_offset
                            fileno = self._current_file.fileno()
                            # Standard portable lock handoff: release self._lock during disk sync
                            self._lock.release()
                            try:
                                fsync_fd(fileno)
                                fsync_err = None
                            except Exception as exc:
                                fsync_err = exc
                            finally:
                                self._lock.acquire()
                                self._group_commit_flushing = False
                                if fsync_err is None:
                                    self._synced_offset = max(
                                        self._synced_offset, target_offset
                                    )
                                    self._bytes_since_fsync = 0
                                    self._group_commit_cv.notify_all()
                                else:
                                    self._is_poisoned = True
                                    self._group_commit_cv.notify_all()
                                    raise fsync_err
                        else:
                            self._group_commit_cv.wait()
            except Exception:
                if self._next_offset == offset + 1:
                    self._next_offset = offset
                try:
                    self._current_file.seek(write_pos)
                    self._current_file.truncate(write_pos)
                    self._current_file.flush()
                    self._current_segment_bytes = write_pos
                    self._bytes_since_flush = 0
                except Exception:
                    self._is_poisoned = True
                raise

            return offset

    def append_batch(self, events: list[RawEvent | dict]) -> list[int]:
        """Atomically append a batch of records with group commit (Audit Phase 3).

        Under fsync_policy='always', performs a single os.fsync() across the entire batch
        rather than fsyncing on every single record, eliminating disk write saturation.
        Guarantees all-or-nothing atomicity across segment boundaries:
        - If a batch cannot fit in the active segment, rotates before writing.
        - Stages all frames in memory before I/O.
        - Assembles batch into a single contiguous buffer written in one call.
        - On any I/O failure, truncates back to exact pre-batch write position,
          leaving zero orphan frames and zero duplicate offsets.
        Returns the list of allocated sequential offsets.
        """
        if not events:
            return []

        with self._lock:
            if self._is_poisoned:
                raise IngestLogPoisonedError(
                    "IngestLog is poisoned due to previous unrecoverable I/O failure. Reopen to recover."
                )

            # Stage 1: Validate and prepare all records in memory
            prepared = []
            now = time.time()
            total_frame_bytes = 0
            for item in events:
                if isinstance(item, RawEvent):
                    rec = {
                        "source": item.source,
                        "payload": item.payload,
                        "receive_timestamp": item.receive_timestamp
                        if item.receive_timestamp
                        else now,
                        "raw_id": item.raw_id,
                    }
                    if getattr(item, "session_id", None):
                        rec["session_id"] = item.session_id
                    if getattr(item, "wire", None):
                        wire_val = item.wire
                        if isinstance(wire_val, (bytes, bytearray, memoryview)):
                            rec["wire"] = bytes(wire_val).hex()
                        elif isinstance(wire_val, str):
                            rec["wire"] = wire_val
                elif isinstance(item, dict):
                    rec = dict(item)
                    if not rec.get("receive_timestamp"):
                        rec["receive_timestamp"] = now
                else:
                    raise TypeError(
                        f"Expected RawEvent or dict, got {type(item).__name__}"
                    )

                try:
                    p_bytes = json.dumps(
                        rec,
                        separators=(",", ":"),
                        ensure_ascii=False,
                    ).encode("utf-8")
                except (TypeError, UnicodeEncodeError):
                    p_bytes = json.dumps(
                        rec,
                        separators=(",", ":"),
                        ensure_ascii=False,
                        default=_json_default,
                    ).encode("utf-8", errors="replace")
                p_len = len(p_bytes)
                total_frame_bytes += FRAME_HEADER_SIZE + p_len
                prepared.append((p_bytes, p_len))

            start_off = self._next_offset

            # Move rotation and write inside transactional try-except (N-01)
            write_pos = None
            try:
                # Rotate before write if active segment cannot fit the entire batch
                if self._current_file is None:
                    self._rotate_to_new_segment(start_off)
                else:
                    curr_size = self._current_segment_bytes
                    if curr_size + total_frame_bytes > self.max_segment_bytes:
                        self._rotate_to_new_segment(start_off)

                # Stage 2: Assemble batch buffer
                batch_buffer = bytearray()
                allocated_offsets: list[int] = []
                for idx, (p_bytes, p_len) in enumerate(prepared):
                    off = start_off + idx
                    frame_hdr = pack_frame_header(
                        off, now, p_len, p_bytes, version=LOG_VERSION
                    )
                    batch_buffer.extend(frame_hdr)
                    batch_buffer.extend(p_bytes)
                    allocated_offsets.append(off)

                # Stage 3: Atomic write and commit
                write_pos = self._current_segment_bytes
                self._current_file.write(batch_buffer)
                batch_len = len(batch_buffer)
                self._current_segment_bytes += batch_len
                self._bytes_since_flush += batch_len
                if self.fsync_policy != "never" or self._bytes_since_flush >= 65536:
                    self._current_file.flush()
                    self._bytes_since_flush = 0

                should_fsync = False
                now_ts = time.time()
                self._bytes_since_fsync += len(batch_buffer)
                if self.fsync_policy == "always":
                    should_fsync = True
                elif self.fsync_policy == "grouped_by_size":
                    if self._bytes_since_fsync >= 64 * 1024:
                        should_fsync = True
                elif self.fsync_policy == "grouped_by_time":
                    if now_ts - self._last_fsync_ts >= 0.05:
                        should_fsync = True
                elif self.fsync_policy == "true_group_commit":
                    should_fsync = True

                if should_fsync:
                    fsync_fd(self._current_file.fileno())
                    self._bytes_since_fsync = 0
                    self._last_fsync_ts = now_ts
                    self._synced_offset = allocated_offsets[-1]
                    self._pending_sync_offset = allocated_offsets[-1]
                    self._group_commit_cv.notify_all()

                self._next_offset = start_off + len(prepared)
            except Exception:
                if (
                    write_pos is not None
                    and self._current_file
                    and not self._current_file.closed
                ):
                    try:
                        self._current_file.seek(write_pos)
                        self._current_file.truncate(write_pos)
                        self._current_file.flush()
                        self._current_segment_bytes = write_pos
                        self._bytes_since_flush = 0
                    except Exception:
                        self._is_poisoned = True
                else:
                    self._is_poisoned = True
                raise

            return allocated_offsets

    def append_raw(self, frame_bytes: bytes) -> int:
        """Directly append raw wire or pre-framed bytes to the active log segment.

        Used by journal replication receivers and low-level streamers to persist
        frames without redundant deserialization and reserialization.
        """
        if not frame_bytes:
            raise ValueError("frame_bytes must not be empty")

        with self._lock:
            if self._is_poisoned:
                raise IngestLogPoisonedError(
                    "IngestLog is in a poisoned state due to unrecoverable I/O rollback failure; reopen required"
                )

            offset = self._next_offset
            now = time.time()
            if (
                len(frame_bytes) >= FRAME_HEADER_SIZE
                and struct.unpack_from(">H", frame_bytes, 0)[0] == FRAME_MAGIC
            ):
                f_magic, f_ver, f_off, f_ts, f_len, f_crc = struct.unpack(
                    FRAME_HEADER_FORMAT, frame_bytes[:FRAME_HEADER_SIZE]
                )
                if len(frame_bytes) == FRAME_HEADER_SIZE + f_len:
                    exp_crc = compute_frame_crc(
                        frame_bytes[:24], frame_bytes[FRAME_HEADER_SIZE:], version=f_ver
                    )
                    if exp_crc != f_crc:
                        raise ValueError(
                            f"Corrupted frame CRC in append_raw: expected {f_crc}, got {exp_crc}"
                        )
                    payload_bytes = frame_bytes[FRAME_HEADER_SIZE:]
                    frame_hdr = pack_frame_header(
                        offset,
                        f_ts if f_ts > 0 else now,
                        f_len,
                        payload_bytes,
                        version=f_ver,
                    )
                else:
                    payload_bytes = frame_bytes
                    frame_hdr = pack_frame_header(
                        offset,
                        now,
                        len(payload_bytes),
                        payload_bytes,
                        version=LOG_VERSION,
                    )
            else:
                payload_bytes = frame_bytes
                frame_hdr = pack_frame_header(
                    offset, now, len(payload_bytes), payload_bytes, version=LOG_VERSION
                )

            payload_len = len(payload_bytes)
            if self._current_file is None:
                self._rotate_to_new_segment(offset)
            else:
                curr_size = self._current_segment_bytes
                if curr_size + FRAME_HEADER_SIZE + payload_len > self.max_segment_bytes:
                    self._rotate_to_new_segment(offset)

            write_pos = self._current_segment_bytes
            try:
                self._current_file.write(frame_hdr)
                self._current_file.write(payload_bytes)
                frame_total_len = FRAME_HEADER_SIZE + payload_len
                self._current_segment_bytes += frame_total_len
                self._bytes_since_flush += frame_total_len
                if self.fsync_policy != "never" or self._bytes_since_flush >= 65536:
                    self._current_file.flush()
                    self._bytes_since_flush = 0
                self._bytes_since_fsync += frame_total_len

                self._next_offset += 1
                self._pending_sync_offset = offset

                if self.fsync_policy == "always":
                    fsync_fd(self._current_file.fileno())
                    self._bytes_since_fsync = 0
                    self._synced_offset = offset
                elif self.fsync_policy in (
                    "grouped_by_size",
                    "grouped_by_time",
                    "true_group_commit",
                ):
                    if self._bytes_since_fsync >= 64 * 1024:
                        fsync_fd(self._current_file.fileno())
                        self._bytes_since_fsync = 0
                        self._synced_offset = offset
            except Exception:
                if self._next_offset == offset + 1:
                    self._next_offset = offset
                try:
                    self._current_file.seek(write_pos)
                    self._current_file.truncate(write_pos)
                    self._current_file.flush()
                    self._current_segment_bytes = write_pos
                    self._bytes_since_flush = 0
                except Exception:
                    self._is_poisoned = True
                raise

            return offset

    def flush(self) -> None:
        """Force flush and fsync of the current active segment."""
        with self._lock:
            if self._last_fsync_error is not None:
                raise self._last_fsync_error
            if self._current_file and not self._current_file.closed:
                self._current_file.flush()
                self._bytes_since_flush = 0
                fsync_fd(self._current_file.fileno())
                self._bytes_since_fsync = 0
                self._last_fsync_ts = time.time()
                self._synced_offset = self._next_offset - 1
                self._pending_sync_offset = self._next_offset - 1
                self._group_commit_cv.notify_all()

    @property
    def synced_offset(self) -> int:
        """Highest offset durably fsynced to disk."""
        with self._lock:
            return self._synced_offset

    @property
    def durability_guarantee(self) -> str:
        """Explicit durability contract specification string."""
        mapping = {
            "always": "PHYSICAL_FSYNC_DURABLE",
            "grouped_by_time": "GROUPED_TIME_FSYNC_DURABLE",
            "grouped_by_size": "GROUPED_SIZE_FSYNC_DURABLE",
            "true_group_commit": "GROUP_COMMIT_FSYNC_DURABLE",
            "never": "OS_BUFFERED_NO_POWER_LOSS_PROTECTION",
        }
        return mapping.get(self.fsync_policy, "UNKNOWN")

    @property
    def earliest_offset(self) -> int:
        """Earliest offset present in on-disk segment files, or 0 if no segments exist."""
        with self._lock:
            segments = self._list_segment_files()
            if not segments:
                return 0
            return segments[0][0]

    def await_synced(self, target_offset: int, timeout: float = 2.0) -> bool:
        """Wait until target_offset has been durably fsynced to disk."""
        with self._lock:
            if self._last_fsync_error is not None:
                raise self._last_fsync_error
            if self._synced_offset >= target_offset:
                return True
            end_time = time.time() + timeout
            while self._synced_offset < target_offset:
                if self._last_fsync_error is not None:
                    raise self._last_fsync_error
                remaining = end_time - time.time()
                if remaining <= 0:
                    return self._synced_offset >= target_offset
                self._group_commit_cv.wait(remaining)
            return self._synced_offset >= target_offset

    def _flusher_loop(self) -> None:
        """Periodic background coordinator for quiet-period fsync in grouped durability modes."""
        while self._flusher_stop and not self._flusher_stop.is_set():
            if self._flusher_stop.wait(0.015):
                break
            with self._lock:
                if self._current_file is None:
                    break
                now_ts = time.time()
                needs_fsync = False
                target_offset = self._next_offset - 1
                if self.fsync_policy == "grouped_by_time":
                    if self._synced_offset < target_offset and (
                        now_ts - self._last_fsync_ts >= 0.045
                    ):
                        needs_fsync = True
                elif self.fsync_policy == "grouped_by_size":
                    if self._synced_offset < target_offset and (
                        now_ts - self._last_fsync_ts >= 0.045
                    ):
                        needs_fsync = True

                if (
                    needs_fsync
                    and self._current_file is not None
                    and not self._current_file.closed
                ):
                    fileno = self._current_file.fileno()
                    try:
                        self._current_file.flush()
                        fsync_fd(fileno)
                        self._last_fsync_ts = now_ts
                        self._bytes_since_fsync = 0
                        self._synced_offset = target_offset
                        self._pending_sync_offset = target_offset
                        self._group_commit_cv.notify_all()
                    except Exception as exc:
                        self.fsync_errors += 1
                        self._last_fsync_error = exc
                        self._is_poisoned = True
                        logger.error("Background WAL fsync failed: %s", exc)
                        self._group_commit_cv.notify_all()

    def close(self) -> None:
        """Close current active segment and release process lock."""
        if hasattr(self, "_flusher_stop") and self._flusher_stop is not None:
            self._flusher_stop.set()
        if hasattr(self, "_flusher_thread") and self._flusher_thread is not None:
            self._flusher_thread.join(timeout=0.5)
            self._flusher_thread = None

        with self._lock:
            if self._current_file and not self._current_file.closed:
                try:
                    self._current_file.flush()
                    self._bytes_since_flush = 0
                    fsync_fd(self._current_file.fileno())
                    self._synced_offset = self._next_offset - 1
                    self._pending_sync_offset = self._next_offset - 1
                    self._group_commit_cv.notify_all()
                except Exception as exc:
                    self.fsync_errors += 1
                    self._last_fsync_error = exc
                    logger.error("IngestLog close fsync failed: %s", exc)
                finally:
                    try:
                        self._current_file.close()
                    except OSError as close_exc:
                        logger.warning(
                            "IngestLog file handle close error: %s", close_exc
                        )
                if self._current_filename and os.path.exists(self._current_filename):
                    prev_end = (
                        self._next_offset - 1
                        if self._next_offset > self._current_segment_start_offset
                        else self._current_segment_start_offset - 1
                    )
                    try:
                        self._record_segment_closure(
                            self._current_filename,
                            self._current_segment_start_offset,
                            prev_end,
                        )
                    except Exception as exc:
                        logger.warning(
                            "Failed recording segment closure on close: %s", exc
                        )
                self._current_file = None
            self._release_process_lock()

    def __enter__(self) -> IngestLog:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    @staticmethod
    def _compute_file_sha256(filepath: str) -> str:
        """Compute SHA-256 hex digest of a file in 64KB chunks."""
        import builtins

        h = hashlib.sha256()
        with builtins.open(filepath, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()

    @property
    def manifest(self) -> LogManifest:
        """Access the current cryptographic manifest of the IngestLog."""
        with self._lock:
            return self._load_manifest_locked()

    def _load_manifest_locked(self) -> LogManifest:
        """Load manifest from disk under lock, or initialize a new LogManifest."""
        manifest_path = os.path.join(self.log_dir, MANIFEST_FILENAME)
        if os.path.exists(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return LogManifest.from_dict(data)
            except Exception as exc:
                logger.warning(
                    "Failed to load existing manifest at %s: %s", manifest_path, exc
                )
        return LogManifest(log_dir=self.log_dir)

    def _save_manifest_locked(self, manifest: LogManifest) -> None:
        """Atomically persist manifest with root hash to disk and sync directory."""
        manifest.segments.sort(key=lambda s: s.start_offset)
        cum = 0
        prev_h = GENESIS_HASH
        for s in manifest.segments:
            s.prev_sha256 = prev_h
            cum += s.event_count
            s.cumulative_event_count = cum
            prev_h = s.sha256

        manifest_body = "".join(
            f"{s.segment_filename}:{s.sha256}:{s.prev_sha256}:{s.cumulative_event_count}"
            for s in manifest.segments
        )
        manifest.manifest_hash = hashlib.sha256(
            manifest_body.encode("utf-8")
        ).hexdigest()
        manifest.log_dir = self.log_dir
        manifest_path = os.path.join(self.log_dir, MANIFEST_FILENAME)
        tmp_path = f"{manifest_path}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(manifest.to_dict(), f, indent=2)
                f.flush()
                fsync_fd(f.fileno())
            os.replace(tmp_path, manifest_path)
            self._sync_dir()
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

    def _record_segment_closure(
        self,
        filepath: str,
        start_offset: int,
        end_offset: int,
        purged: bool = False,
    ) -> SegmentMetadata:
        """Record closure of a segment file in the cryptographic manifest."""
        manifest = self._load_manifest_locked()
        fname = os.path.basename(filepath)
        event_count = max(0, end_offset - start_offset + 1)
        file_bytes = (
            os.path.getsize(filepath)
            if (os.path.exists(filepath) and not purged)
            else 0
        )
        sha256 = (
            self._compute_file_sha256(filepath)
            if (os.path.exists(filepath) and not purged)
            else GENESIS_HASH
        )

        existing_idx = None
        for i, s in enumerate(manifest.segments):
            if s.segment_filename == fname:
                existing_idx = i
                break

        now_ts = time.time()
        if existing_idx is not None:
            seg_meta = SegmentMetadata(
                segment_filename=fname,
                start_offset=start_offset,
                end_offset=end_offset,
                event_count=event_count,
                file_bytes=file_bytes,
                sha256=sha256,
                prev_sha256=manifest.segments[existing_idx].prev_sha256,
                created_ts=manifest.segments[existing_idx].created_ts or now_ts,
                closed_ts=now_ts,
                cumulative_event_count=0,
                purged=purged,
            )
            manifest.segments[existing_idx] = seg_meta
        else:
            seg_meta = SegmentMetadata(
                segment_filename=fname,
                start_offset=start_offset,
                end_offset=end_offset,
                event_count=event_count,
                file_bytes=file_bytes,
                sha256=sha256,
                prev_sha256=GENESIS_HASH,
                created_ts=now_ts,
                closed_ts=now_ts,
                cumulative_event_count=0,
                purged=purged,
            )
            manifest.segments.append(seg_meta)

        self._save_manifest_locked(manifest)
        return seg_meta

    @classmethod
    def verify_manifest(cls, log_dir: str) -> dict[str, Any]:
        """Verify cryptographic manifest and SHA-256 hash chains of all segments.

        Checks:
        1. manifest.json existence and schema integrity.
        2. Hash chain continuity (prev_sha256 matching previous segment sha256).
        3. File existence, size, and SHA-256 checksum match for every unpurged segment.
        4. Cumulative event counts and monotonic offset sequence continuity.
        5. Manifest root hash integrity.
        """
        abs_log_dir = os.path.abspath(log_dir)
        manifest_path = os.path.join(abs_log_dir, MANIFEST_FILENAME)

        report: dict[str, Any] = {
            "wal_path": abs_log_dir,
            "manifest_path": manifest_path,
            "is_valid": True,
            "total_segments": 0,
            "total_events": 0,
            "manifest_hash": "",
            "errors": [],
            "segments": [],
        }

        if not os.path.exists(manifest_path):
            report["is_valid"] = False
            report["errors"].append(f"Manifest not found at {manifest_path}")
            return report

        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            manifest = LogManifest.from_dict(data)
        except Exception as exc:
            report["is_valid"] = False
            report["errors"].append(f"Failed to parse manifest: {exc}")
            return report

        report["manifest_hash"] = manifest.manifest_hash
        report["total_segments"] = len(manifest.segments)

        expected_prev_hash = GENESIS_HASH
        expected_next_offset: int | None = None
        expected_cum_events = 0

        for s in manifest.segments:
            report["segments"].append(s.to_dict())
            seg_path = os.path.join(abs_log_dir, s.segment_filename)

            # 1. Hash chain check
            if s.prev_sha256 != expected_prev_hash:
                report["is_valid"] = False
                report["errors"].append(
                    f"Segment {s.segment_filename} hash chain broken: prev_sha256 '{s.prev_sha256}' != expected '{expected_prev_hash}'"
                )

            # 2. Offset continuity check
            if (
                expected_next_offset is not None
                and s.start_offset != expected_next_offset
            ):
                report["is_valid"] = False
                report["errors"].append(
                    f"Segment {s.segment_filename} offset discontinuity: start_offset {s.start_offset} != expected {expected_next_offset}"
                )

            # 3. Cumulative event count check
            expected_cum_events += s.event_count
            if s.cumulative_event_count != expected_cum_events:
                report["is_valid"] = False
                report["errors"].append(
                    f"Segment {s.segment_filename} cumulative count mismatch: recorded {s.cumulative_event_count} != expected {expected_cum_events}"
                )

            # 4. Physical file check (if not purged)
            if not s.purged:
                if not os.path.exists(seg_path):
                    report["is_valid"] = False
                    report["errors"].append(
                        f"Segment file {s.segment_filename} missing from disk"
                    )
                else:
                    actual_size = os.path.getsize(seg_path)
                    if actual_size != s.file_bytes:
                        report["is_valid"] = False
                        report["errors"].append(
                            f"Segment {s.segment_filename} size mismatch: expected {s.file_bytes} bytes, found {actual_size}"
                        )
                    actual_sha = cls._compute_file_sha256(seg_path)
                    if actual_sha != s.sha256:
                        report["is_valid"] = False
                        report["errors"].append(
                            f"Segment {s.segment_filename} SHA-256 tampered: expected {s.sha256}, got {actual_sha}"
                        )

            expected_prev_hash = s.sha256
            expected_next_offset = s.end_offset + 1

        report["total_events"] = expected_cum_events

        # 5. Manifest hash integrity
        manifest_body = "".join(
            f"{s.segment_filename}:{s.sha256}:{s.prev_sha256}:{s.cumulative_event_count}"
            for s in manifest.segments
        )
        recomputed_manifest_hash = hashlib.sha256(
            manifest_body.encode("utf-8")
        ).hexdigest()
        if recomputed_manifest_hash != manifest.manifest_hash:
            report["is_valid"] = False
            report["errors"].append(
                f"Manifest root hash corrupted: recorded '{manifest.manifest_hash}', recomputed '{recomputed_manifest_hash}'"
            )

        return report

    def iter_from(self, start_offset: int = 0) -> Iterator[tuple[int, RawEvent]]:
        """Iterate all events from start_offset across all segment files in order."""
        if start_offset < 0:
            start_offset = 0
        with self._lock:
            self.flush()
            segments = self._list_segment_files()

        if self.next_offset > 0 and segments and start_offset < segments[0][0]:
            raise RecoveryError(
                f"WAL history incomplete: requested start_offset {start_offset}, "
                f"but earliest available segment starts at {segments[0][0]} "
                f"(offsets {start_offset}..{segments[0][0] - 1} are missing)"
            )

        for idx, (seg_start, path) in enumerate(segments):
            if not os.path.isfile(path) or os.path.getsize(path) < SEGMENT_HEADER_SIZE:
                continue

            # Skip segment entirely if the next segment starts at or before start_offset
            if idx + 1 < len(segments):
                next_start, _ = segments[idx + 1]
                if next_start <= start_offset:
                    continue

            with open(path, "rb") as f:
                hdr_bytes = f.read(SEGMENT_HEADER_SIZE)
                if len(hdr_bytes) < SEGMENT_HEADER_SIZE:
                    continue
                magic, ver, _, _, _ = struct.unpack(SEGMENT_HEADER_FORMAT, hdr_bytes)
                if magic != LOG_MAGIC or ver not in SUPPORTED_LOG_VERSIONS:
                    continue

                sought_from_index = False
                if start_offset > seg_start:
                    sparse_idx = load_sparse_index(
                        path, interval=self.sparse_index_interval
                    )
                    if sparse_idx:
                        offsets = [e[0] for e in sparse_idx]
                        b_idx = bisect.bisect_right(offsets, start_offset) - 1
                        if b_idx >= 0:
                            cand_off, cand_pos = sparse_idx[b_idx]
                            seg_sz = os.path.getsize(path)
                            if _verify_candidate_frame(
                                f, cand_pos, cand_off, seg_sz, ver
                            ):
                                f.seek(cand_pos)
                                sought_from_index = True
                            else:
                                logger.warning(
                                    "Sparse index entry (%d, %d) invalid in %s; falling back to linear scan",
                                    cand_off,
                                    cand_pos,
                                    path,
                                )
                                build_sparse_index(
                                    path, interval=self.sparse_index_interval
                                )
                                f.seek(SEGMENT_HEADER_SIZE)

                yielded_in_seg = False
                while True:
                    frame_hdr_bytes = f.read(FRAME_HEADER_SIZE)
                    if len(frame_hdr_bytes) < FRAME_HEADER_SIZE:
                        break
                    f_magic, f_ver, offset, ts, length, expected_crc = struct.unpack(
                        FRAME_HEADER_FORMAT, frame_hdr_bytes
                    )
                    if f_magic != FRAME_MAGIC:
                        if sought_from_index and not yielded_in_seg:
                            f.seek(SEGMENT_HEADER_SIZE)
                            sought_from_index = False
                            continue
                        break
                    if (
                        length > MAX_FRAME_PAYLOAD_BYTES
                        or length > self.max_segment_bytes
                    ):
                        if sought_from_index and not yielded_in_seg:
                            f.seek(SEGMENT_HEADER_SIZE)
                            sought_from_index = False
                            continue
                        logger.warning(
                            "Oversized frame length %d at offset %d in %s; skipping remaining segment",
                            length,
                            offset,
                            path,
                        )
                        self.corrupted_frames_count += 1
                        break
                    payload_bytes = f.read(length)
                    if len(payload_bytes) < length:
                        if sought_from_index and not yielded_in_seg:
                            f.seek(SEGMENT_HEADER_SIZE)
                            sought_from_index = False
                            continue
                        break
                    effective_ver = f_ver if f_ver in SUPPORTED_LOG_VERSIONS else ver
                    actual_crc = compute_frame_crc(
                        frame_hdr_bytes[:24], payload_bytes, version=effective_ver
                    )
                    if actual_crc != expected_crc:
                        self.corrupted_frames_count += 1
                        logger.warning(
                            "Corrupted CRC at offset %d in %s; skipping frame",
                            offset,
                            path,
                        )
                        continue

                    if offset >= start_offset:
                        try:
                            rec = json.loads(payload_bytes.decode("utf-8"))
                            wire_val = rec.get("wire", "")
                            if (
                                isinstance(wire_val, str)
                                and wire_val
                                and not rec.get("payload")
                            ):
                                try:
                                    wire_val = bytes.fromhex(wire_val)
                                except ValueError:
                                    pass
                            raw_evt = RawEvent(
                                source=rec.get("source", ""),
                                payload=rec.get("payload")
                                if isinstance(rec.get("payload"), dict)
                                else {},
                                receive_timestamp=rec.get("receive_timestamp") or ts,
                                raw_id=rec.get("raw_id"),
                                session_id=rec.get("session_id"),
                                wire=wire_val or "",
                            )
                            yielded_in_seg = True
                            yield offset, raw_evt
                        except Exception as exc:
                            logger.warning(
                                "Failed to decode record at offset %d: %s", offset, exc
                            )

    def seek_record(self, target_offset: int) -> tuple[int, RawEvent] | None:
        """Direct O(log N) point lookup of a single event at target_offset via sparse indexing.

        Returns (offset, RawEvent) if found, or None if offset does not exist in the log.
        """
        if target_offset < 0:
            return None

        with self._lock:
            self.flush()
            segments = self._list_segment_files()

        for idx, (seg_start, path) in enumerate(segments):
            if not os.path.isfile(path) or os.path.getsize(path) < SEGMENT_HEADER_SIZE:
                continue

            if idx + 1 < len(segments):
                next_start, _ = segments[idx + 1]
                if next_start <= target_offset:
                    continue

            with open(path, "rb") as f:
                hdr_bytes = f.read(SEGMENT_HEADER_SIZE)
                if len(hdr_bytes) < SEGMENT_HEADER_SIZE:
                    continue
                magic, ver, _, _, _ = struct.unpack(SEGMENT_HEADER_FORMAT, hdr_bytes)
                if magic != LOG_MAGIC or ver not in SUPPORTED_LOG_VERSIONS:
                    continue

                sought_from_index = False
                if target_offset > seg_start:
                    sparse_idx = load_sparse_index(
                        path, interval=self.sparse_index_interval
                    )
                    if sparse_idx:
                        offsets = [e[0] for e in sparse_idx]
                        b_idx = bisect.bisect_right(offsets, target_offset) - 1
                        if b_idx >= 0:
                            cand_off, cand_pos = sparse_idx[b_idx]
                            seg_sz = os.path.getsize(path)
                            if _verify_candidate_frame(
                                f, cand_pos, cand_off, seg_sz, ver
                            ):
                                f.seek(cand_pos)
                                sought_from_index = True
                            else:
                                logger.warning(
                                    "Sparse index entry (%d, %d) invalid in %s; falling back to linear scan",
                                    cand_off,
                                    cand_pos,
                                    path,
                                )
                                build_sparse_index(
                                    path, interval=self.sparse_index_interval
                                )
                                f.seek(SEGMENT_HEADER_SIZE)

                while True:
                    frame_hdr_bytes = f.read(FRAME_HEADER_SIZE)
                    if len(frame_hdr_bytes) < FRAME_HEADER_SIZE:
                        break
                    f_magic, f_ver, offset, ts, length, expected_crc = struct.unpack(
                        FRAME_HEADER_FORMAT, frame_hdr_bytes
                    )
                    if f_magic != FRAME_MAGIC or length > MAX_FRAME_PAYLOAD_BYTES:
                        if sought_from_index:
                            f.seek(SEGMENT_HEADER_SIZE)
                            sought_from_index = False
                            continue
                        break

                    if offset > target_offset:
                        if sought_from_index:
                            f.seek(SEGMENT_HEADER_SIZE)
                            sought_from_index = False
                            continue
                        return None

                    payload_bytes = f.read(length)
                    if len(payload_bytes) < length:
                        if sought_from_index:
                            f.seek(SEGMENT_HEADER_SIZE)
                            sought_from_index = False
                            continue
                        break

                    if offset == target_offset:
                        effective_ver = (
                            f_ver if f_ver in SUPPORTED_LOG_VERSIONS else ver
                        )
                        actual_crc = compute_frame_crc(
                            frame_hdr_bytes[:24], payload_bytes, version=effective_ver
                        )
                        if actual_crc != expected_crc:
                            logger.warning("Corrupted CRC at target offset %d", offset)
                            return None
                        try:
                            rec = json.loads(payload_bytes.decode("utf-8"))
                            wire_val = rec.get("wire", "")
                            if (
                                isinstance(wire_val, str)
                                and wire_val
                                and not rec.get("payload")
                            ):
                                try:
                                    wire_val = bytes.fromhex(wire_val)
                                except ValueError:
                                    pass
                            raw_evt = RawEvent(
                                source=rec.get("source", ""),
                                payload=rec.get("payload")
                                if isinstance(rec.get("payload"), dict)
                                else {},
                                receive_timestamp=rec.get("receive_timestamp") or ts,
                                raw_id=rec.get("raw_id"),
                                session_id=rec.get("session_id"),
                                wire=wire_val or "",
                            )
                            return (offset, raw_evt)
                        except Exception as exc:
                            logger.warning(
                                "Failed to decode record at offset %d: %s", offset, exc
                            )
                            return None
            break

        return None

    def delete_segments_before(self, checkpoint_offset: int) -> int:
        """Delete obsolete segment files where all records are strictly before checkpoint_offset.

        Never deletes the active (last) segment!
        Returns number of deleted segment files.
        """
        with self._lock:
            segments = self._list_segment_files()
            if len(segments) <= 1:
                return 0  # Cannot delete active segment

            deleted_count = 0
            # Inspect segments except the last one (active segment)
            for i in range(len(segments) - 1):
                seg_start, path = segments[i]
                next_start, _ = segments[i + 1]
                # If all records in this segment are strictly < checkpoint_offset
                if next_start <= checkpoint_offset:
                    try:
                        os.remove(path)
                        idx_file = os.path.splitext(path)[0] + ".idx"
                        if os.path.isfile(idx_file):
                            try:
                                os.remove(idx_file)
                            except OSError:
                                pass
                        deleted_count += 1
                        logger.info(
                            "Purged obsolete segment %s (max offset < %d)",
                            path,
                            checkpoint_offset,
                        )
                        try:
                            self._record_segment_closure(
                                path,
                                seg_start,
                                next_start - 1,
                                purged=True,
                            )
                        except Exception as exc:
                            logger.debug("Failed updating manifest on purge: %s", exc)
                    except OSError as exc:
                        logger.warning("Could not delete segment %s: %s", path, exc)

            return deleted_count

    @classmethod
    def verify(cls, log_dir: str) -> dict[str, Any]:
        """Verify integrity of all segment files in log_dir without modifying files.

        Checks segment headers, frame magic, frame lengths, CRC32 checksums,
        and cryptographic segment manifest hash chains if manifest.json exists.
        Returns a detailed report dictionary.
        """
        abs_log_dir = os.path.abspath(log_dir)
        report: dict[str, Any] = {
            "wal_path": abs_log_dir,
            "total_segments": 0,
            "corrupted_segments": 0,
            "valid_frames": 0,
            "corrupted_frames": 0,
            "manifest_verified": None,
            "is_clean": True,
            "errors": [],
        }
        if not os.path.exists(abs_log_dir):
            report["errors"].append(f"Directory does not exist: {abs_log_dir}")
            report["is_clean"] = False
            return report

        seg_files = []
        for fname in os.listdir(abs_log_dir):
            if fname.startswith("segment_") and fname.endswith(".log"):
                seg_files.append(os.path.join(abs_log_dir, fname))
        seg_files.sort()
        report["total_segments"] = len(seg_files)

        for s_path in seg_files:
            s_name = os.path.basename(s_path)
            s_size = os.path.getsize(s_path)
            if s_size < SEGMENT_HEADER_SIZE:
                report["corrupted_segments"] += 1
                report["is_clean"] = False
                report["errors"].append(
                    f"{s_name}: File size {s_size} < header size {SEGMENT_HEADER_SIZE}"
                )
                continue

            with open(s_path, "rb") as f:
                hdr_bytes = f.read(SEGMENT_HEADER_SIZE)
                if len(hdr_bytes) < SEGMENT_HEADER_SIZE:
                    report["corrupted_segments"] += 1
                    report["is_clean"] = False
                    report["errors"].append(f"{s_name}: Truncated segment header")
                    continue
                magic, ver, seg_start, _, res = struct.unpack(
                    SEGMENT_HEADER_FORMAT, hdr_bytes
                )
                if magic != LOG_MAGIC:
                    report["corrupted_segments"] += 1
                    report["is_clean"] = False
                    report["errors"].append(
                        f"{s_name}: Invalid segment magic {magic:#x}"
                    )
                    continue
                if ver not in SUPPORTED_LOG_VERSIONS:
                    report["corrupted_segments"] += 1
                    report["is_clean"] = False
                    report["errors"].append(
                        f"{s_name}: Unsupported segment version {ver}"
                    )
                    continue
                if len(res) == 6:
                    crc32 = struct.unpack(">I", res[:4])[0]
                    if crc32 != 0:
                        expected_crc = zlib.crc32(hdr_bytes[:26]) & 0xFFFFFFFF
                        if crc32 != expected_crc:
                            report["corrupted_segments"] += 1
                            report["is_clean"] = False
                            report["errors"].append(
                                f"{s_name}: Corrupt segment header CRC"
                            )
                            continue

                seg_corrupt = False
                while True:
                    frame_hdr_bytes = f.read(FRAME_HEADER_SIZE)
                    if not frame_hdr_bytes:
                        break
                    if len(frame_hdr_bytes) < FRAME_HEADER_SIZE:
                        report["corrupted_frames"] += 1
                        seg_corrupt = True
                        report["errors"].append(
                            f"{s_name}: Torn frame header at pos {f.tell()}"
                        )
                        break

                    f_magic, f_ver, offset, _, length, expected_crc = struct.unpack(
                        FRAME_HEADER_FORMAT, frame_hdr_bytes
                    )
                    if f_magic != FRAME_MAGIC:
                        report["corrupted_frames"] += 1
                        seg_corrupt = True
                        report["errors"].append(
                            f"{s_name}: Invalid frame magic {f_magic:#x} at offset {offset}"
                        )
                        break

                    if length > MAX_FRAME_PAYLOAD_BYTES or length > s_size:
                        report["corrupted_frames"] += 1
                        seg_corrupt = True
                        report["errors"].append(
                            f"{s_name}: Oversized frame length {length} at offset {offset}"
                        )
                        break

                    payload_bytes = f.read(length)
                    if len(payload_bytes) < length:
                        report["corrupted_frames"] += 1
                        seg_corrupt = True
                        report["errors"].append(
                            f"{s_name}: Torn payload at offset {offset}"
                        )
                        break

                    effective_ver = f_ver if f_ver in SUPPORTED_LOG_VERSIONS else ver
                    actual_crc = compute_frame_crc(
                        frame_hdr_bytes[:24], payload_bytes, version=effective_ver
                    )
                    if actual_crc != expected_crc:
                        report["corrupted_frames"] += 1
                        seg_corrupt = True
                        report["errors"].append(
                            f"{s_name}: CRC32 mismatch at offset {offset}"
                        )
                        continue

                    report["valid_frames"] += 1

                if seg_corrupt:
                    report["corrupted_segments"] += 1
                    report["is_clean"] = False

        # Verify cryptographic manifest if present
        manifest_path = os.path.join(abs_log_dir, MANIFEST_FILENAME)
        if os.path.exists(manifest_path):
            m_report = cls.verify_manifest(abs_log_dir)
            report["manifest_verified"] = m_report["is_valid"]
            report["manifest"] = m_report
            if not m_report["is_valid"]:
                report["is_clean"] = False
                report["errors"].extend(m_report["errors"])

        return report

    @classmethod
    def salvage(cls, log_dir: str, backup: bool = True) -> dict[str, Any]:
        """Salvage corrupted segments by extracting all recoverable frames.

        Scans segment files in log_dir. If corruption or bit-flips are encountered,
        all valid frames (matching FRAME_MAGIC and valid CRC32) are extracted and
        written into clean segment files.
        Original files are preserved with .bak extensions if backup is True.

        Returns a summary dict with recovery telemetry.
        """
        abs_log_dir = os.path.abspath(log_dir)
        if not os.path.exists(abs_log_dir):
            return {
                "scanned_segments": 0,
                "corrupted_segments": 0,
                "recovered_records": 0,
                "repaired_files": [],
            }

        report: dict[str, Any] = {
            "scanned_segments": 0,
            "corrupted_segments": 0,
            "recovered_records": 0,
            "repaired_files": [],
        }

        seg_files = []
        for fname in os.listdir(abs_log_dir):
            if fname.startswith("segment_") and fname.endswith(".log"):
                seg_files.append(os.path.join(abs_log_dir, fname))
        seg_files.sort()

        for s_path in seg_files:
            report["scanned_segments"] += 1
            s_size = os.path.getsize(s_path)
            is_corrupt = False
            recovered_in_file: list[tuple[bytes, bytes]] = []

            if s_size < SEGMENT_HEADER_SIZE:
                is_corrupt = True
            else:
                with open(s_path, "rb") as f:
                    hdr_bytes = f.read(SEGMENT_HEADER_SIZE)
                    if len(hdr_bytes) < SEGMENT_HEADER_SIZE:
                        is_corrupt = True
                    else:
                        magic, ver, seg_start, ts, _ = struct.unpack(
                            SEGMENT_HEADER_FORMAT, hdr_bytes
                        )
                        if magic != LOG_MAGIC or ver not in SUPPORTED_LOG_VERSIONS:
                            is_corrupt = True

                        while True:
                            pos = f.tell()
                            frame_hdr_bytes = f.read(FRAME_HEADER_SIZE)
                            if not frame_hdr_bytes:
                                break
                            if len(frame_hdr_bytes) < FRAME_HEADER_SIZE:
                                is_corrupt = True
                                break

                            f_magic, f_ver, offset, f_ts, length, expected_crc = (
                                struct.unpack(FRAME_HEADER_FORMAT, frame_hdr_bytes)
                            )
                            if (
                                f_magic != FRAME_MAGIC
                                or length > DEFAULT_MAX_SEGMENT_BYTES
                            ):
                                is_corrupt = True
                                f.seek(pos + 1)
                                while True:
                                    search_byte = f.read(1)
                                    if not search_byte:
                                        break
                                    if search_byte == b"\xaa":
                                        next_byte = f.read(1)
                                        if next_byte == b"\x55":
                                            f.seek(f.tell() - 2)
                                            break
                                        else:
                                            f.seek(f.tell() - 1)
                                continue

                            payload_bytes = f.read(length)
                            if len(payload_bytes) < length:
                                is_corrupt = True
                                break

                            effective_ver = (
                                f_ver if f_ver in SUPPORTED_LOG_VERSIONS else ver
                            )
                            actual_crc = compute_frame_crc(
                                frame_hdr_bytes[:24],
                                payload_bytes,
                                version=effective_ver,
                            )
                            if actual_crc != expected_crc:
                                is_corrupt = True
                                continue

                            recovered_in_file.append((frame_hdr_bytes, payload_bytes))

            if is_corrupt:
                report["corrupted_segments"] += 1
                if backup:
                    import shutil

                    bak_path = s_path + f".bak.{int(time.time())}"
                    try:
                        shutil.copy2(s_path, bak_path)
                    except Exception as exc:
                        logger.warning("Could not create backup %s: %s", bak_path, exc)

                if recovered_in_file:
                    first_hdr = recovered_in_file[0][0]
                    _, _, start_off, first_ts, _, _ = struct.unpack(
                        FRAME_HEADER_FORMAT, first_hdr
                    )
                    clean_ts = first_ts if first_ts else time.time()
                    seg_ver = ver if ver in SUPPORTED_LOG_VERSIONS else LOG_VERSION
                    partial = struct.pack(
                        ">8sHQd", LOG_MAGIC, seg_ver, start_off, clean_ts
                    )
                    clean_crc = zlib.crc32(partial) & 0xFFFFFFFF
                    clean_res = struct.pack(">I2s", clean_crc, b"\x00\x00")
                    clean_hdr = struct.pack(
                        SEGMENT_HEADER_FORMAT,
                        LOG_MAGIC,
                        seg_ver,
                        start_off,
                        clean_ts,
                        clean_res,
                    )
                    with open(s_path, "wb") as f_out:
                        f_out.write(clean_hdr)
                        for f_hdr, p_bytes in recovered_in_file:
                            f_out.write(f_hdr)
                            f_out.write(p_bytes)
                        f_out.flush()
                        fsync_fd(f_out.fileno())
                    report["repaired_files"].append(s_path)
                    report["recovered_records"] += len(recovered_in_file)
                    idx_path = os.path.splitext(s_path)[0] + ".idx"
                    try:
                        if os.path.isfile(idx_path):
                            os.remove(idx_path)
                    except OSError:
                        pass
                    try:
                        build_sparse_index(s_path)
                    except Exception:
                        pass
                else:
                    try:
                        os.remove(s_path)
                    except OSError:
                        pass
                    idx_path = os.path.splitext(s_path)[0] + ".idx"
                    try:
                        if os.path.isfile(idx_path):
                            os.remove(idx_path)
                    except OSError:
                        pass
            else:
                report["recovered_records"] += len(recovered_in_file)

        return report
