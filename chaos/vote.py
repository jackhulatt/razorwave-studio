"""Chat votes between a few effects. Pure Python.

Chat types 1, 2 or 3 (also "!vote 2"). One vote per person; changing your mind replaces your vote.
When the vote closes:
- at least ``min_voters`` different people voted → the winner is drawn in proportion to the votes
  (6 of 10 votes for an option = 60% chance), so chat steers the odds without fixing the outcome;
- fewer voters → a random pick between the options, using the effects' own weights.
So a stream with zero chatters behaves exactly like random mode.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

from .config import EffectDef

BALLOT = re.compile(r"^\s*!?(?:vote\s*)?#?([1-9])\s*$", re.IGNORECASE)


@dataclass
class Vote:
    options: list[EffectDef]
    ends_at: float
    min_voters: int
    source: str = "timer"
    ballots: dict[str, int] = field(default_factory=dict)      # user key → option index

    def cast(self, user: str, text: str) -> int | None:
        """Record a ballot if the message is one; returns the option index or None."""
        m = BALLOT.match(text or "")
        if not m:
            return None
        index = int(m.group(1)) - 1
        if index >= len(self.options):
            return None
        self.ballots[user] = index
        return index

    def counts(self) -> list[int]:
        counts = [0] * len(self.options)
        for i in self.ballots.values():
            counts[i] += 1
        return counts

    @property
    def voters(self) -> int:
        return len(self.ballots)

    @property
    def chat_decides(self) -> bool:
        return self.voters >= self.min_voters

    def decide(self, rng: random.Random) -> tuple[int, str]:
        """(winning index, 'chat' or 'random')."""
        if self.chat_decides:
            return rng.choices(range(len(self.options)), weights=self.counts(), k=1)[0], "chat"
        weights = [o.weight for o in self.options]
        return rng.choices(range(len(self.options)), weights=weights, k=1)[0], "random"

    def odds(self) -> list[float]:
        """Current chance of each option, as shown on the overlay."""
        counts = self.counts()
        total = sum(counts)
        if total and self.chat_decides:
            return [c / total for c in counts]
        weights = [o.weight for o in self.options]
        return [w / sum(weights) for w in weights]
