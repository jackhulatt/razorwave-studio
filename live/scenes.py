"""Which game Jack is on, from the OBS scene he's on (docs/build/14-world-of-tanks.md).

`SceneWatcher` asks OBS for its current scene about once a second, on its own connection, and only
reads. `SceneFollower` decides on the main loop: a scene counts once it has stayed up for SETTLE
seconds, only when it *changed* (or is the first one seen), and never when the app itself switched to it.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from .obs import ObsConnection

POLL_SECONDS = 1.0
RETRY_SECONDS = 5.0              # OBS closed or refusing: ask less often
SETTLE = 2.0
OWN_SECONDS = 10.0               # how long a scene the app asked for may take to appear


class SceneFollower:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.scene: str | None = None        # the scene OBS was last seen on
        self.since = 0.0
        self.waiting = False                 # changed, not settled yet
        self.own: tuple[str, float] | None = None

    def switching(self, scene: str) -> None:
        """The app is about to ask OBS for this scene."""
        self.own = (scene, self.clock() + OWN_SECONDS)

    def settle(self) -> None:
        """Jack chose on the dashboard: the scene that's up now no longer decides."""
        self.waiting = False

    def see(self, scene: str | None) -> str | None:
        """What OBS shows now. Returns the scene once, when it has settled after a change."""
        now = self.clock()
        if not scene:
            return None
        if scene != self.scene:
            self.scene, self.since = scene, now
            own, self.own = self.own, None
            self.waiting = not (own and own[0] == scene and now <= own[1])
        if not self.waiting or now - self.since < SETTLE:
            return None
        self.waiting = False
        return scene


class SceneWatcher(threading.Thread):
    """Posts OBS's current scene to the main loop. `address()` gives (host, port), or None when there's
    nothing to follow. OBS being closed is normal: it just tries again later."""

    def __init__(self, address: Callable[[], tuple[str, int] | None], password: str,
                 post: Callable[[str], None],
                 connect: Callable[[str, int, str], ObsConnection] = ObsConnection):
        super().__init__(name="live-scenes", daemon=True)
        self.address, self.password, self.post, self.connect = address, password, post, connect
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        connection = target = None
        wait = POLL_SECONDS
        while not self._halt.wait(wait):
            wait = POLL_SECONDS
            address = self.address()
            if connection is not None and address != target:
                connection.close()
                connection = None
            if address is None:
                continue
            try:
                if connection is None:
                    target = address
                    connection = self.connect(*address, self.password)
                scene = connection.request("GetCurrentProgramScene").get("currentProgramSceneName")
            except Exception:
                if connection is not None:
                    connection.close()
                    connection = None
                wait = RETRY_SECONDS
                continue
            if scene:
                self.post(str(scene))
        if connection is not None:
            connection.close()
