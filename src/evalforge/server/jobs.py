"""In-process background job manager.

Design choice: EvalForge starts as a modular monolith. Long-running experiments and
security scans run as asyncio tasks inside the API process, with all progress persisted
to the database (so the UI shows real progress and restarts never lose results).
A bounded number of jobs run at once; the rest wait in order.

For multi-process / multi-node deployments, the job entry points (``ExperimentService
.execute`` and ``SecurityService.execute``) are plain coroutines keyed by id, so they can
be moved to a Redis-backed worker (e.g. ARQ) without changing the API. That worker is
not implemented yet; see docs/deployment.md.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from typing import Any

from evalforge.errors import ConflictError
from evalforge.utils.logging import get_logger

log = get_logger("jobs")


class JobQueueFull(ConflictError):
    """Raised when the bounded job queue is full (HTTP 409 via ConflictError)."""


class JobManager:
    """Must be created inside the server's running event loop (e.g. in ``lifespan``).

    ``submit`` is safe to call from sync route handlers, which FastAPI runs in a worker
    thread: the task is handed to the server loop thread-safely.
    """

    def __init__(self, max_concurrent: int = 4, max_pending: int = 100) -> None:
        self._loop = asyncio.get_running_loop()
        self.max_pending = max_pending
        # Counted at submit time (thread-safe) so the limit holds even before tasks start.
        self._pending = 0
        self._lock = threading.Lock()
        self._sem = asyncio.Semaphore(max_concurrent)
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def submit(self, job_id: str, factory: Callable[[], Awaitable[Any]]) -> None:
        with self._lock:
            if self._pending >= self.max_pending:
                raise JobQueueFull(f"too many queued jobs ({self.max_pending}); try again later")
            self._pending += 1
        try:
            in_loop = asyncio.get_running_loop() is self._loop
        except RuntimeError:
            in_loop = False
        if in_loop:
            self._start(job_id, factory)
        else:
            self._loop.call_soon_threadsafe(self._start, job_id, factory)

    def _start(self, job_id: str, factory: Callable[[], Awaitable[Any]]) -> None:
        async def runner() -> None:
            async with self._sem:
                try:
                    await factory()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("background job failed", extra={"job_id": job_id})

        task = asyncio.create_task(runner(), name=f"evalforge-job-{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t: self._finish(job_id))

    def _finish(self, job_id: str) -> None:
        self._tasks.pop(job_id, None)
        with self._lock:
            self._pending -= 1

    def running(self) -> list[str]:
        return list(self._tasks)

    async def wait(self, job_id: str, timeout: float | None = None) -> None:
        task = self._tasks.get(job_id)
        if task is not None:
            await asyncio.wait_for(asyncio.shield(task), timeout)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
