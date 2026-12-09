import time

from quantumchem_tus.jobs import Busy, JobManager


def _wait(job, timeout=60):
    t0 = time.time()
    while job.status == "running" and time.time() - t0 < timeout:
        time.sleep(0.05)
    return job


def test_crash_becomes_error():
    jm = JobManager(lambda job, out: out)
    job = jm.start("_crash", {"symbols": [], "coords": [], "settings": {}}, 1)
    _wait(job)
    assert job.status == "error"
    assert job.error["code"] == "worker_died"
    assert "、" not in job.error["message"]


def test_exception_becomes_error_with_message():
    jm = JobManager(lambda job, out: out)
    job = jm.start("nonsense", {"symbols": [], "coords": [], "settings": {}}, 1)
    _wait(job)
    assert job.status == "error" and job.error["message"]
    assert "unknown job kind" in job.error["detail"]


def test_busy_and_cancel():
    jm = JobManager(lambda job, out: out)
    job = jm.start("_sleep", {"symbols": [], "coords": [], "settings": {}, "seconds": 30}, 1)
    try:
        jm.start("_sleep", {"symbols": [], "coords": [], "settings": {}, "seconds": 1}, 1)
        raise AssertionError("second job started")
    except Busy:
        pass
    time.sleep(1.0)
    t0 = time.time()
    jm.cancel(job.id)
    assert job.status == "cancelled"
    assert time.time() - t0 < 5
    assert not job.proc.is_alive()
    assert not jm.busy()
