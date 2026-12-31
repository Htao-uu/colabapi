"""Runtime resource stream sampler, independent from the graphical toolkit."""
from __future__ import annotations
import threading
from typing import Callable, Optional
from . import monitor

class Sampler:
    """A live feed of one session's vitals.

    Not a poller. Polling meant a fresh `colab exec` per reading, and connecting
    costs ~4s against a real runtime -- so "every second" was never achievable
    that way, however short the interval. Instead one long-lived exec runs
    `monitor.STREAM_SNIPPET` on the VM and prints a block every second; this
    reads those blocks as they arrive. The runtime's own clock sets the cadence,
    so the graphs move once a second because the machine says so.

    The stream is re-established if it dies (the runtime went away, the network
    blinked), with a pause so a genuinely dead session is not hammered.
    """

    def __init__(self, open_stream: Callable[[str], object],
                 on_sample: Callable[[Optional[dict], str], None],
                 retry: float = 5.0):
        # open_stream(session) -> a Popen whose stdout yields the blocks.
        # Injected rather than built here so the GUI supplies the ColabCLI its
        # buttons already drive, and tests can supply a fake.
        self._open_stream = open_stream
        self._on_sample = on_sample
        self.retry = retry
        self._session: Optional[str] = None
        self._proc = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._changed = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="colabapi-sampler",
                                            daemon=True)
            self._thread.start()

    def watch(self, session: Optional[str]) -> None:
        """Point the feed at a session (or None to idle). Takes effect now."""
        with self._lock:
            if session == self._session:
                return
            self._session = session
        self._changed.set()
        self._kill()          # drop the old stream; the loop opens the new one

    def stop(self) -> None:
        self._stop.set()
        self._changed.set()
        self._kill()

    def _kill(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass

    def _loop(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                session = self._session
            if session is None:
                self._on_sample(None, "")
                self._changed.wait(0.5)
                self._changed.clear()
                continue
            try:
                self._stream(session)
            except Exception as exc:  # noqa: BLE001 -- a dead runtime is news, not a crash
                self._on_sample(None, _reason(exc))
            if self._stop.is_set():
                return
            # The stream ended. If the user just switched sessions that is
            # expected and we go straight round; otherwise wait, so a runtime
            # that is really gone is not reconnected to on a tight loop.
            if not self._changed.is_set():
                self._changed.wait(self.retry)
            self._changed.clear()

    def _stream(self, session: str) -> None:
        proc = self._open_stream(session)
        self._proc = proc
        block: list = []
        errors: list = []
        try:
            for line in proc.stdout:            # blocks until the VM speaks
                if self._stop.is_set() or self._session != session:
                    return
                line = line.rstrip("\n")
                if line == "END":
                    self._on_sample(monitor.parse_block(block), "")
                    block = []
                    errors = []
                elif line.startswith(("CPU ", "MEM ", "GPU ")):
                    block.append(line)
                elif line.strip():
                    # Anything else is the CLI or the runtime complaining. Keep
                    # the last few lines: if the stream then dies, this is the
                    # only explanation the user will ever get.
                    errors.append(line.strip())
                    del errors[:-3]
        finally:
            self._kill()
        if self._stop.is_set() or self._session != session:
            return
        code = proc.poll()
        why = " · ".join(errors) if errors else (
            tr('the stats feed ended (exit {0})', code) if code else tr('the stats feed ended'))
        self._on_sample(None, why[:120])


def _reason(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    first = text[0] if text else exc.__class__.__name__
    return first[:120]


