import threading
import time

from live.console import BackgroundStdout


class PausedConsole:
    """A console in select mode: write() waits until released."""

    def __init__(self):
        self.release = threading.Event()
        self.text = []

    def write(self, text):
        self.release.wait()
        self.text.append(text)

    def flush(self):
        pass


def test_printing_never_waits_for_a_paused_console():
    console = PausedConsole()
    out = BackgroundStdout(console)
    t0 = time.monotonic()
    for i in range(50):
        print(f"battle {i} started", file=out, flush=True)
    assert time.monotonic() - t0 < 0.5          # the app carried on
    console.release.set()
    out.drain(2)
    assert "".join(console.text).count("started") == 50
