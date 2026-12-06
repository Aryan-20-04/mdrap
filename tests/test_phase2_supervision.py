"""
Phase 2 Supervision & Failure Recovery Tests (Workstream C).

Verifies:
1. Normal worker lifecycle under RuntimeSupervisor.
2. Transient crashes trigger bounded restart with backoff.
3. FatalWorkerError bypasses restart attempts and immediately escalates.
4. Repeated crashes exceeding restart budget escalate to fatal.
5. Clean cooperative shutdown stops all worker threads without leaving zombies.
"""

import threading
import time
import pytest

from mdrap.supervisor import (
    FatalWorkerError,
    RuntimeSupervisor,
    WorkerSpec,
    WorkerState,
)


def test_supervisor_normal_worker_lifecycle():
    """Verify clean start, status tracking, and graceful stop for healthy worker."""
    run_counter = 0

    def healthy_worker(stop_event: threading.Event):
        nonlocal run_counter
        while not stop_event.is_set():
            run_counter += 1
            time.sleep(0.01)

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(
        WorkerSpec(name="healthy", target=healthy_worker, is_critical=True)
    )

    supervisor.start()
    time.sleep(0.05)

    status = supervisor.get_status()
    assert status["running"] is True
    assert status["healthy"] is True
    assert status["workers"]["healthy"]["state"] == WorkerState.RUNNING.value
    assert status["workers"]["healthy"]["alive"] is True
    assert run_counter > 0

    supervisor.stop(timeout_s=1.0)
    time.sleep(0.05)

    status_stopped = supervisor.get_status()
    assert status_stopped["running"] is False
    assert status_stopped["workers"]["healthy"]["alive"] is False


def test_supervisor_transient_crash_restart():
    """Verify that a worker that crashes transiently is restarted by supervisor."""
    crashes = 0
    started_count = 0

    def flaky_worker(stop_event: threading.Event):
        nonlocal crashes, started_count
        started_count += 1
        if crashes < 2:
            crashes += 1
            raise RuntimeError(f"Transient crash #{crashes}")
        # After 2 crashes, stay alive
        while not stop_event.is_set():
            time.sleep(0.01)

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(
        WorkerSpec(
            name="flaky",
            target=flaky_worker,
            is_critical=True,
            max_retries=5,
            retry_window_s=5.0,
            restart_delay_base_s=0.05,
        )
    )

    supervisor.start()
    # Deterministically await supervisor to restart the flaky worker twice into healthy RUNNING state
    assert (
        supervisor.wait_for_worker_state(
            "flaky", WorkerState.RUNNING, min_restarts=2, timeout_s=3.0
        )
        is True
    )

    status = supervisor.get_status()
    assert supervisor.is_healthy() is True
    assert status["workers"]["flaky"]["total_restarts"] == 2
    assert status["workers"]["flaky"]["state"] == WorkerState.RUNNING.value

    supervisor.stop(timeout_s=1.0)


def test_supervisor_fatal_worker_error_escalation():
    """Verify FatalWorkerError immediately escalates without retrying."""
    fatal_calls = []

    def fatal_callback(worker_name: str, reason: str):
        fatal_calls.append((worker_name, reason))

    def fatal_worker(stop_event: threading.Event):
        raise FatalWorkerError("Corrupt database file detected")

    supervisor = RuntimeSupervisor(on_fatal_failure=fatal_callback)
    supervisor.register_worker(
        WorkerSpec(
            name="fatal_service",
            target=fatal_worker,
            is_critical=True,
            max_retries=5,
        )
    )

    supervisor.start()
    time.sleep(0.1)

    assert supervisor.is_healthy() is False
    status = supervisor.get_status()
    assert status["workers"]["fatal_service"]["state"] == WorkerState.FAILED_FATAL.value
    assert status["workers"]["fatal_service"]["total_restarts"] == 0
    assert len(fatal_calls) == 1
    assert fatal_calls[0][0] == "fatal_service"
    assert "Corrupt database" in fatal_calls[0][1]

    supervisor.stop(timeout_s=1.0)


def test_supervisor_exhausted_retries_escalation():
    """Verify worker exceeding max retries in window is marked FAILED_FATAL."""
    fatal_calls = []

    def fatal_callback(worker_name: str, reason: str):
        fatal_calls.append((worker_name, reason))

    def crashing_worker(stop_event: threading.Event):
        raise ValueError("Continuous crash")

    supervisor = RuntimeSupervisor(on_fatal_failure=fatal_callback)
    supervisor.register_worker(
        WorkerSpec(
            name="crash_loop",
            target=crashing_worker,
            is_critical=True,
            max_retries=2,
            retry_window_s=5.0,
            restart_delay_base_s=0.02,
        )
    )

    supervisor.start()
    # Deterministic synchronization: wait for worker to exhaust retries and enter FAILED_FATAL
    assert (
        supervisor.wait_for_worker_state(
            "crash_loop", WorkerState.FAILED_FATAL, timeout_s=3.0
        )
        is True
    )

    assert supervisor.is_healthy() is False
    status = supervisor.get_status()
    assert status["workers"]["crash_loop"]["state"] == WorkerState.FAILED_FATAL.value
    assert len(fatal_calls) == 1

    supervisor.stop(timeout_s=1.0)


def test_supervisor_transient_crashes_recovery():
    """Verify worker with multiple transient crashes that recovers is healthy."""
    crash_count = [0]

    def flaky_worker(stop_event: threading.Event):
        if crash_count[0] < 2:
            crash_count[0] += 1
            raise RuntimeError(f"Flaky crash #{crash_count[0]}")
        while not stop_event.is_set():
            time.sleep(0.01)

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(
        WorkerSpec(
            name="flaky",
            target=flaky_worker,
            is_critical=True,
            max_retries=5,
            retry_window_s=5.0,
            restart_delay_base_s=0.02,
        )
    )
    supervisor.start()

    # Wait until it has restarted twice and reached RUNNING in recovered mode
    assert (
        supervisor.wait_for_worker_state(
            "flaky", WorkerState.RUNNING, min_restarts=2, timeout_s=3.0
        )
        is True
    )
    assert supervisor.is_healthy() is True
    status = supervisor.get_status()
    assert status["workers"]["flaky"]["total_restarts"] == 2
    assert status["healthy"] is True

    supervisor.stop(timeout_s=1.0)


def test_supervisor_multi_worker_partial_failure():
    """Verify supervisor health accurately reflects when one critical worker fails while another succeeds."""

    def good_worker(stop_event: threading.Event):
        while not stop_event.is_set():
            time.sleep(0.01)

    def bad_worker(stop_event: threading.Event):
        raise ValueError("Bad worker failure")

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(
        WorkerSpec(
            name="good",
            target=good_worker,
            is_critical=True,
        )
    )
    supervisor.register_worker(
        WorkerSpec(
            name="bad",
            target=bad_worker,
            is_critical=True,
            max_retries=1,
            retry_window_s=5.0,
            restart_delay_base_s=0.02,
        )
    )
    supervisor.start()

    # Wait for bad worker to exhaust its single retry and fail fatal
    assert (
        supervisor.wait_for_worker_state("bad", WorkerState.FAILED_FATAL, timeout_s=3.0)
        is True
    )
    # Good worker is still running, but overall supervisor is not healthy because a critical worker failed
    assert supervisor.is_healthy() is False
    status = supervisor.get_status()
    assert status["workers"]["good"]["state"] == WorkerState.RUNNING.value
    assert status["workers"]["bad"]["state"] == WorkerState.FAILED_FATAL.value

    supervisor.stop(timeout_s=1.0)


def test_supervisor_repeated_status_queries_during_transitions():
    """Verify rapid concurrent status queries during worker crashes do not deadlock or raise."""

    def unstable_worker(stop_event: threading.Event):
        raise RuntimeError("Unstable jitter")

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(
        WorkerSpec(
            name="unstable",
            target=unstable_worker,
            is_critical=False,
            max_retries=3,
            retry_window_s=5.0,
            restart_delay_base_s=0.01,
        )
    )
    supervisor.start()

    for _ in range(50):
        status = supervisor.get_status()
        assert isinstance(status, dict)
        assert "workers" in status
        _ = supervisor.is_healthy()
        time.sleep(0.002)

    supervisor.stop(timeout_s=1.0)


def test_supervisor_deterministic_state_waiting():
    """Verify wait_for_worker_state handles rapid transitions, timeouts, and clean shutdowns."""

    def fast_worker(stop_event: threading.Event):
        while not stop_event.is_set():
            time.sleep(0.01)

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(WorkerSpec(name="fast", target=fast_worker))
    supervisor.start()

    # Worker immediately reaches RUNNING
    assert (
        supervisor.wait_for_worker_state("fast", WorkerState.RUNNING, timeout_s=1.0)
        is True
    )

    # Non-existent state times out cleanly
    assert (
        supervisor.wait_for_worker_state("fast", WorkerState.CRASHED, timeout_s=0.05)
        is False
    )

    # Stop transitions to STOPPED
    supervisor.stop(timeout_s=1.0)
    assert (
        supervisor.wait_for_worker_state("fast", WorkerState.STOPPED, timeout_s=1.0)
        is True
    )


def _run_supervisor_shutdown_during_restart_delay() -> float:
    """Shut down supervisor during RESTARTING backoff, assert STOPPED transition, and return stop duration."""

    def crash_worker(stop_event: threading.Event):
        raise RuntimeError("Crash immediately")

    supervisor = RuntimeSupervisor()
    supervisor.register_worker(
        WorkerSpec(
            name="delayed_restart",
            target=crash_worker,
            max_retries=5,
            restart_delay_base_s=1.0,
        )
    )
    supervisor.start()

    assert (
        supervisor.wait_for_worker_state(
            "delayed_restart", WorkerState.RESTARTING, timeout_s=2.0
        )
        is True
    )

    t0 = time.time()
    supervisor.stop(timeout_s=2.0)
    elapsed_s = time.time() - t0
    assert (
        supervisor.wait_for_worker_state(
            "delayed_restart", WorkerState.STOPPED, timeout_s=1.0
        )
        is True
    )
    return elapsed_s


def test_supervisor_shutdown_during_restart_delay():
    """Verify shutting down supervisor while worker is in RESTARTING backoff reaches STOPPED cleanly."""
    elapsed_s = _run_supervisor_shutdown_during_restart_delay()
    assert elapsed_s >= 0.0


@pytest.mark.timing
def test_supervisor_shutdown_during_restart_delay_timing():
    """Verify shutdown during 1.0s restart backoff completes in under 1.0s."""
    elapsed_s = _run_supervisor_shutdown_during_restart_delay()
    assert elapsed_s < 1.0
