"""Free play: no rules, no score. Battles are logged with their results (the M1 placeholder mode)."""

from __future__ import annotations

from .base import Mode


class FreePlay(Mode):
    id = "freeplay"
    name = "Free play"

    @classmethod
    def setup_schema(cls, rules: dict) -> list[dict]:
        return [{"key": "battles", "label": "Battles (0 = no limit)", "type": "int",
                 "default": int(rules.get("battles", 0)), "min": 0, "max": 50}]

    def battle_limit(self) -> int:
        return int(self.options.get("battles", 0))

    def snapshot(self) -> dict:
        return {"kind": "freeplay", "battles": self.battle_limit()}

    def summary(self, battles: list[dict]) -> dict:
        done = [b for b in battles if b.get("outcome")]
        return {
            "battles": len(done),
            "wins": sum(b["outcome"] == "win" for b in done),
            "losses": sum(b["outcome"] == "loss" for b in done),
            "draws": sum(b["outcome"] == "draw" for b in done),
            "survived": sum(bool(b.get("survived")) for b in done),
        }
