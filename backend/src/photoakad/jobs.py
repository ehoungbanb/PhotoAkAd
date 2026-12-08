"""File de traitement en tâche de fond (sans Redis : tout tourne dans le serveur)."""

from __future__ import annotations

import os
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Callable

WORKERS = max(2, (os.cpu_count() or 4) // 2)


@dataclass
class Job:
    id: str
    kind: str
    label: str
    total: int = 0
    done: int = 0
    failed: int = 0
    status: str = "en_cours"  # en_cours | termine | erreur
    message: str = ""
    result: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class JobManager:
    def __init__(self) -> None:
        self.pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="photoakad")
        self._runner = ThreadPoolExecutor(max_workers=4, thread_name_prefix="jobs")
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def get(self, jid: str) -> Job | None:
        return self.jobs.get(jid)

    def start(self, kind: str, label: str, fn: Callable[[Job], None]) -> Job:
        job = Job(id=uuid.uuid4().hex[:10], kind=kind, label=label)
        self.jobs[job.id] = job

        def run() -> None:
            try:
                fn(job)
                job.status = "termine"
            except Exception as exc:  # pragma: no cover - remonté à l'interface
                job.status = "erreur"
                job.message = str(exc)
                traceback.print_exc()

        self._runner.submit(run)
        return job

    def map(self, job: Job, items: list, fn: Callable) -> list:
        """Traite `items` en parallèle et met la progression à jour."""
        job.total = len(items)
        results: list = [None] * len(items)

        def one(i: int) -> None:
            try:
                results[i] = fn(items[i])
            except Exception as exc:
                with self._lock:
                    job.failed += 1
                    job.errors.append(f"{items[i]} : {exc}")
            finally:
                with self._lock:
                    job.done += 1

        list(self.pool.map(one, range(len(items))))
        return results

    def wait(self, jid: str, timeout: float = 120) -> Job:
        """Pour les tests : attend la fin d'une tâche."""
        import time

        end = time.time() + timeout
        job = self.jobs[jid]
        while job.status == "en_cours" and time.time() < end:
            time.sleep(0.05)
        return job
