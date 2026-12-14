"""One cancellable async worker per operation. No polling or event loop at idle."""
import asyncio
import threading

from PySide6.QtCore import QObject, Signal

from src.ai.provider import friendly


class Job(QObject):
    chunk = Signal(str)
    progress = Signal(str)
    finished = Signal(object, str)

    def __init__(self, name, operation):
        super().__init__()
        self.name = name
        self.operation = operation
        self.cancelled = threading.Event()
        self.loop = self.task = None

    def start(self):
        threading.Thread(target=self._worker, daemon=True).start()

    def cancel(self):
        self.cancelled.set()
        task, loop = self.task, self.loop
        if task and loop:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass

    async def _run(self):
        self.loop, self.task = asyncio.get_running_loop(), asyncio.current_task()
        if not self.cancelled.is_set():
            return await self.operation(self.chunk.emit)

    def _worker(self):
        result, error = None, ""
        try:
            result = asyncio.run(self._run())
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            error = friendly(exc, self.name)
        finally:
            self.operation = self.task = self.loop = None
        if not self.cancelled.is_set():
            try:
                self.finished.emit(result, error)
            except RuntimeError:
                pass
