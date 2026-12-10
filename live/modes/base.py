"""The interface every mode implements (docs/build/02-architecture.md, "Mode interface").

A mode owns its own rules and state; the Session owns the battle loop and calls into the mode.
Modes never touch input hooks: to apply a chaos effect they return it as a request and the app
passes it to the chaos engine.

Lifecycle:
    mode = Cls(rules, options)          # options already checked against setup_schema()
    mode.before_battle(n)               # battle n is about to start
    mode.after_battle(battle)           # battle (dict with result fields) has been recorded
    mode.action(name, payload)          # dashboard / hotkey actions (tick square, pass stage, ...)
    mode.snapshot()                     # what the overlay widget and intermission show
    mode.finished(battles_done)         # end condition
    mode.summary()                      # end screen
    mode.to_dict() / Cls.from_dict()    # persistence (state.json)
"""

from __future__ import annotations

from typing import ClassVar


class Mode:
    id: ClassVar[str] = ""
    name: ClassVar[str] = ""

    def __init__(self, rules: dict, options: dict | None = None):
        self.rules = dict(rules)
        self.options = dict(options or {})

    # -- setup ----------------------------------------------------------------------------------
    @classmethod
    def setup_schema(cls, rules: dict) -> list[dict]:
        """Form fields for the dashboard: [{key, label, type: int|choice|bool, default, ...}]."""
        return []

    @classmethod
    def check_options(cls, rules: dict, options: dict) -> dict:
        """Validate and fill in defaults; raise ValueError with a readable message."""
        out = {}
        for f in cls.setup_schema(rules):
            value = options.get(f["key"], f["default"])
            if f["type"] == "int":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{f['label']} must be a whole number") from None
                if not f.get("min", 0) <= value <= f.get("max", 10**6):
                    raise ValueError(f"{f['label']} must be between {f.get('min', 0)} and {f.get('max')}")
            elif f["type"] == "choice" and value not in [c["value"] for c in f["choices"]]:
                raise ValueError(f"{f['label']}: pick one of the options")
            elif f["type"] == "bool":
                value = bool(value)
            out[f["key"]] = value
        return out

    # -- battle hooks ---------------------------------------------------------------------------
    def before_battle(self, number: int) -> None:
        pass

    def after_battle(self, battle: dict) -> None:
        pass

    def action(self, name: str, payload: dict) -> None:
        raise LookupError(f"{self.name} has no action {name!r}")

    # -- state ----------------------------------------------------------------------------------
    def battle_limit(self) -> int:
        """0 = no limit."""
        return 0

    def finished(self, battles_done: int) -> bool:
        limit = self.battle_limit()
        return bool(limit) and battles_done >= limit

    def snapshot(self) -> dict:
        return {}

    def summary(self, battles: list[dict]) -> dict:
        return {}

    def to_dict(self) -> dict:
        return {"options": self.options}

    @classmethod
    def from_dict(cls, rules: dict, data: dict) -> Mode:
        return cls(rules, data.get("options"))
