"""The production World: the domain's objects held in memory, rebuilt at start by replaying the
action log (data/log.jsonl), and every input appended to it as it is applied. The alley's set-up
(the Alley, its lanes, staff and devices) is seeded from config/alley.json into an empty log,
as system-level adds, so the log alone rebuilds everything."""
from __future__ import annotations

import json
import threading
import types
from pathlib import Path
from typing import Any, Callable

import domain
from domain.alley.models import Alley, Device, DeviceKind, Lane, User
from object_cases import Refused, World
from object_cases.log import write


def program() -> types.ModuleType:
    """Every entity of every domain package as one program, for the replay."""
    module = types.ModuleType("domain")
    module.__path__ = []
    module.__dict__.update(domain.by_name())
    return module


def seed(world: World, config: dict) -> None:
    """The alley as configured: lanes numbered from 1, a scoring screen and a pinsetter at each,
    the registration tablets and the desk staff."""
    alley = world.add(Alley(**config["alley"]))
    for n in range(1, config["lanes"] + 1):
        lane = world.add(Lane(alley=alley, number=n))
        world.add(Device(alley=alley, kind=DeviceKind.scoring, lane=lane))
        world.add(Device(alley=alley, kind=DeviceKind.pinsetter, lane=lane))
    for _ in range(config.get("registration_tablets", 1)):
        world.add(Device(alley=alley, kind=DeviceKind.registration))
    for staff in config.get("staff", []):
        world.add(User(alley=alley, **staff))


class Store:
    """One World behind a lock; ``act`` runs one input and appends what it logged. ``version`` is
    the log's length; each of ``listeners`` is called after an input that moved it."""

    def __init__(self, log_path: Path, config_path: Path) -> None:
        self.path = Path(log_path)
        self.lock = threading.Lock()
        if self.path.exists() and self.path.read_text().strip():
            self.world = World.load(self.path, program())
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.world = World()
            seed(self.world, json.loads(Path(config_path).read_text()))
            write(self.world.log, self.path)
        self._saved = len(self.world.log)
        self.listeners: set[Callable[[], None]] = set()

    @property
    def version(self) -> int:
        return self._saved

    def _append(self) -> None:
        new = self.world.log[self._saved:]
        if new:
            with self.path.open("a") as f:
                f.writelines(e.to_json() + "\n" for e in new)
            self._saved = len(self.world.log)

    def act(self, change: Callable[[World], Any]) -> Any:
        """Apply one input; a refusal is logged too (the replay checks it refuses again) and
        raised for the caller to report."""
        with self.lock:
            before = self._saved
            try:
                return change(self.world)
            finally:
                self._append()
                if self._saved != before:
                    for listener in list(self.listeners):
                        listener()

    def read(self, view: Callable[[World], Any]) -> Any:
        with self.lock:
            return view(self.world)
