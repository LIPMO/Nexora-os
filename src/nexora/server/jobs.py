"""Background jobs with progress reporting (store installs, backups, updates…)."""
from __future__ import annotations

import collections
import itertools
import threading
import time
import traceback
from typing import Any
from collections.abc import Callable


class Job:
    _ids = itertools.count(1)

    def __init__(self, kind: str, title: str, meta: dict | None = None):
        self.id = next(self._ids)
        self.kind = kind
        self.title = title
        self.meta = meta or {}
        self.status = "queued"
        self.progress = 0
        self.message = "En attente"
        self.result: Any = None
        self.error: str | None = None
        self.created = time.time()
        self.finished: float | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "meta": self.meta, "status": self.status,
                "progress": self.progress, "message": self.message, "result": self.result, "error": self.error,
                "created": self.created, "finished": self.finished}


class JobManager:
    """Runs jobs sequentially per queue so that package operations never overlap."""

    def __init__(self, notify: Callable[[str, str, str], None] | None = None):
        self.jobs: collections.OrderedDict[int, Job] = collections.OrderedDict()
        self.lock = threading.Lock()
        self.queues: dict[str, threading.Semaphore] = collections.defaultdict(lambda: threading.Semaphore(1))
        self.notify = notify or (lambda level, title, msg: None)

    def submit(self, kind: str, title: str, fn: Callable[[Callable[[int, str], None]], Any],
               meta: dict | None = None, queue: str = "system",
               on_done: Callable[[Job], None] | None = None) -> Job:
        job = Job(kind, title, meta)
        with self.lock:
            self.jobs[job.id] = job
            while len(self.jobs) > 100:
                self.jobs.popitem(last=False)

        def progress(pct: int, msg: str) -> None:
            job.progress = max(job.progress, min(100, int(pct)))
            if msg:
                job.message = msg

        def run() -> None:
            with self.queues[queue]:
                job.status = "running"
                job.message = "Démarrage"
                try:
                    job.result = fn(progress)
                    job.status, job.progress = "done", 100
                    job.message = "Terminé"
                    self.notify("success", title, "Opération terminée")
                except Exception as e:  # noqa: BLE001
                    job.status, job.error = "failed", str(e) or e.__class__.__name__
                    job.message = job.error
                    self.notify("error", title, job.error)
                    traceback.print_exc()
                finally:
                    job.finished = time.time()
                    if on_done:
                        try:
                            on_done(job)
                        except Exception:  # noqa: BLE001
                            traceback.print_exc()

        threading.Thread(target=run, daemon=True, name=f"job-{job.id}").start()
        return job

    def get(self, job_id: int) -> Job | None:
        return self.jobs.get(job_id)

    def list(self, kind: str | None = None) -> list[dict]:
        return [j.to_dict() for j in reversed(self.jobs.values()) if kind is None or j.kind == kind]

    def active(self) -> list[dict]:
        return [j.to_dict() for j in self.jobs.values() if j.status in ("queued", "running")]
