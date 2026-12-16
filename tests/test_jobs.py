"""The in-memory job registry: finished jobs are evicted, running ones never."""

import threading

import pytest

from jobwait import WAIT
from azimut import jobs


def test_start_evicts_old_finished_jobs_but_keeps_running_ones(monkeypatch):
    registry = {}
    monkeypatch.setattr(jobs, "_jobs", registry)
    monkeypatch.setattr(jobs, "MAX_FINISHED", 3)

    for i in range(5):
        registry[f"done{i}"] = {"id": f"done{i}", "kind": "t", "status": "done", "progress": {}}
    registry["busy"] = {"id": "busy", "kind": "t", "status": "running", "progress": {}}

    finished = threading.Event()
    job_id = jobs.start("t", lambda set_progress: finished.set())
    assert finished.wait(timeout=WAIT)

    # the two oldest finished jobs were dropped; running and recent ones stay
    assert "done0" not in registry and "done1" not in registry
    assert all(key in registry for key in ("done2", "done3", "done4", "busy", job_id))


def test_get_reports_completion(monkeypatch):
    monkeypatch.setattr(jobs, "_jobs", {})
    finished = threading.Event()

    def work(set_progress):
        set_progress({"percent": 50})
        finished.set()
        return {"answer": 42}

    job_id = jobs.start("t", work)
    assert finished.wait(timeout=WAIT)
    for _ in range(200):  # the runner thread updates status after `finished`
        job = jobs.get(job_id)
        if job["status"] == "done":
            break
        threading.Event().wait(0.01)
    assert job["status"] == "done"
    assert job["result"] == {"answer": 42}


def test_one_heavy_job_at_a_time_asked_at_once_from_many_threads():
    import threading
    import time

    release = threading.Event()
    started: list[str] = []
    refused: list[str] = []
    barrier = threading.Barrier(8)

    def work(set_progress, stopping):
        release.wait(5)
        return {"ok": True}

    def ask(n: int) -> None:
        barrier.wait()
        try:
            started.append(jobs.start_heavy("test-heavy", f"job {n}", work))
        except jobs.Busy as exc:
            refused.append(str(exc))

    threads = [threading.Thread(target=ask, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(started) == 1 and len(refused) == 7
    assert all(reason.endswith("is running: wait for it, or stop it.") for reason in refused)
    with pytest.raises(jobs.Busy):
        with jobs.heavy("a measure"):
            pass
    release.set()
    deadline = time.monotonic() + 5
    while jobs.get(started[0])["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    # given back once it ended, and after a failure too
    with jobs.heavy("a measure"):
        pass

    def failing(set_progress, stopping):
        raise ValueError("no")

    failed = jobs.start_heavy("test-heavy", "a failing job", failing)
    while jobs.get(failed)["status"] == "running":
        time.sleep(0.01)
    assert jobs.told(failed, "test-heavy")["status"] == "failed"
    with jobs.heavy("a measure"):
        pass
