"""Long work, run on a thread the page can watch and cancel.

Nothing long happens inside a request: building an image, hashing one,
or running a tool all start a job and return, and the page polls.
"""

from __future__ import annotations

import threading
import time
import traceback
import uuid

JOBS: dict[str, "Job"] = {}
_LOCK = threading.Lock()


class Cancelled(Exception):
    pass


class Job:
    def __init__(self, kind: str, title: str):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.state = "running"
        self.stage = "starting"
        self.fraction = 0.0
        self.result = None
        self.error = ""
        self.started = time.time()
        self.finished = None
        self._cancel = threading.Event()
        self.proc = None                    # a running tool, to stop on cancel

    def update(self, stage: str | None = None, fraction: float | None = None):
        if stage is not None:
            self.stage = stage
        if fraction is not None:
            self.fraction = max(0.0, min(1.0, fraction))
        if self._cancel.is_set():
            raise Cancelled()

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self):
        self._cancel.set()
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def view(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title,
                "state": self.state, "stage": self.stage,
                "fraction": round(self.fraction, 4), "error": self.error,
                "result": self.result,
                "seconds": round((self.finished or time.time()) - self.started, 1)}


def start(kind: str, title: str, work) -> Job:
    """Run `work(job)` on a thread; its return value becomes job.result."""
    job = Job(kind, title)
    with _LOCK:
        JOBS[job.id] = job

    def body():
        try:
            job.result = work(job)
            job.state = "done"
            job.fraction = 1.0
        except (Cancelled, InterruptedError):
            job.state = "cancelled"
            job.error = "canceled"
        except Exception as exc:  # noqa: BLE001 - shown to the examiner
            job.state = "failed"
            job.error = str(exc) or exc.__class__.__name__
            job.trace = traceback.format_exc()
        finally:
            job.finished = time.time()

    threading.Thread(target=body, name=f"ftv-{kind}", daemon=True).start()
    return job


def get(job_id: str) -> Job | None:
    return JOBS.get(job_id)


def running() -> list[dict]:
    return [j.view() for j in JOBS.values() if j.state == "running"]
