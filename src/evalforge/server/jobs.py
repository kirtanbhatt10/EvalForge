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
from collections.abc import Awaitable, Callable
from typing import Any

from evalforge.utils.logging import get_logger

log = get_logger("jobs")


class JobManager:
    """Must be created inside the server's running event loop (e.g. in ``lifespan``).

    ``submit`` is safe to call from sync route handlers, which FastAPI runs in a worker
    thread: the task is handed to the server loop thread-safely.
    """

    def __init__(self, max_concurrent: int = 4) -> None:
        self._loop = asyncio.get_running_loop()
        self._sem = asyncio.Semaphore(max_concurrent)
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def submit(self, job_id: str, factory: Callable[[], Awaitable[Any]]) -> None:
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
        task.add_done_callback(lambda _t: self._tasks.pop(job_id, None))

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
