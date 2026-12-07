"""Small stderr progress displays; no inference content or credentials are shown."""
from __future__ import annotations

from contextlib import contextmanager
import sys
from threading import Event, Lock, Thread
from time import monotonic


INTERVAL_SECONDS = 15.0


def message(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _elapsed(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:d}h{minutes:02d}m{seconds:02d}s" if hours else f"{minutes:d}m{seconds:02d}s"


def terminal(record: dict) -> bool:
    """A retained valid judgement, including a valid unscorable judgement."""
    return (record.get("generation_status") == "succeeded"
            and record.get("judge_status") in {"succeeded", "unscorable"}
            and isinstance(record.get("judgement"), dict)
            and isinstance(record.get("score"), dict))


class Progress:
    """Report cell completion counts at bounded intervals, also while waiting."""

    def __init__(self, label: str, total: int, records=(), *, interval: float | None = None,
                 clock=None):
        self.label, self.total = label, total
        self.interval = INTERVAL_SECONDS if interval is None else interval
        self.clock = clock or monotonic
        self.started = self.clock()
        self.last_time = self.started
        self.records = {r["question_id"]: r for r in records}
        self.resumed = sum(terminal(r) for r in self.records.values())
        self.last_done = self.resumed
        self.every = 1 if total <= 20 else 10
        self.lock = Lock()

    def update(self, record: dict) -> None:
        with self.lock:
            self.records[record["question_id"]] = record

    def emit(self, *, active: int = 0, force: bool = False, waiting: bool = False) -> None:
        with self.lock:
            now = self.clock()
            complete = sum(terminal(r) for r in self.records.values())
            failed = sum("failed" in (r.get("generation_status"), r.get("judge_status"))
                         for r in self.records.values())
            unscorable = sum(r.get("judge_status") == "unscorable" for r in self.records.values())
            if not force and complete - self.last_done < self.every and now - self.last_time < self.interval:
                return
            suffix = " | waiting for responses" if waiting and active else ""
            message(f"[{self.label}] completed {complete}/{self.total} | resumed {self.resumed}"
                    f" | failed {failed} | unscorable {unscorable} | active {active}"
                    f" | elapsed {_elapsed(now - self.started)}{suffix}")
            self.last_time, self.last_done = now, complete


@contextmanager
def activity(label: str, *, interval: float | None = None):
    """A heartbeat for one long synchronous seed/optimizer request."""
    period = INTERVAL_SECONDS if interval is None else interval
    started, stop = monotonic(), Event()
    message(label)

    def heartbeat():
        while not stop.wait(period):
            message(f"{label} | waiting for response | elapsed {_elapsed(monotonic() - started)}")

    thread = Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
