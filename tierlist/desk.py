"""One active project shared by the operator, OBS and optional chat."""

import json
import threading
from collections import Counter
from copy import deepcopy
from pathlib import Path

from streamui.hub import OverlayHub

from .catalogue import SANTA_TITLE

TIERS = "SABCDF"
LABELS = [
    "Christmas saved",
    "Delighted",
    "Happy with that",
    "Could be worse",
    "Rather have the coal",
    "Oh dear",
]
DEFAULTS = ["Outstanding", "Excellent", "Good", "Fine", "Disappointing", "No thanks"]


def project(items, labels=None):
    return dict(items=items, labels=labels or DEFAULTS, current=items[0][0], ranks={}, results={}, undo=[])


def winners(votes):
    totals = Counter(votes.values())
    return [t for t in TIERS if totals[t] and totals[t] == max(totals.values())]


class Desk:
    def __init__(self, folder: Path, templates, cards, log):
        self.lock = threading.RLock()
        self.hub = OverlayHub()
        self.path = folder / "boards.json"
        folder.mkdir(parents=True, exist_ok=True)
        self.log, self.cards, self.templates = log, cards, templates
        first = next(iter(templates))
        self.data = (
            json.loads(self.path.read_text(encoding="utf8"))
            if self.path.exists()
            else dict(active=first, boards={first: project(templates[first], LABELS)})
        )
        old_titles = ("2026 Santa Crate Reward Ships Tier List", "Santa crates 2026")
        boards = self.data["boards"]
        old_title = next((name for name in old_titles if name in boards), None)
        if old_title and SANTA_TITLE not in boards:
            boards[SANTA_TITLE] = boards.pop(old_title)
            if self.data["active"] == old_title:
                self.data["active"] = SANTA_TITLE
            self._save(self.data)
        self.votes = {}
        self.focus = None
        self.page = 0
        self.poll = self.reveal = self.final = False
        self.status = "connecting"
        self.version = 0
        self.publish()
        self.event("start")

    def _save(self, data):
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        temp.replace(self.path)
        self.data = data

    @property
    def board(self):
        return self.data["boards"][self.data["active"]]

    def event(self, action, **details):
        self.log(dict(tool="tierlist", type="tier_" + action, project=self.data["active"], **details))

    def publish(self):
        board = {k: v for k, v in self.board.items() if k != "undo"}
        self.hub.set_state(
            dict(
                **deepcopy(board),
                canUndo=bool(self.board["undo"]),
                version=self.version,
                active=self.data["active"],
                projects=list(self.data["boards"]),
                poll=self.poll,
                votes=dict(Counter(self.votes.values())),
                reveal=self.reveal,
                winners=winners(self.votes),
                status=self.status,
                final=self.final,
                focus=self.focus,
                page=self.page,
                order=list(self.board["ranks"]),
            )
        )

    def connection(self, status):
        with self.lock:
            self.status = status.split(" (")[0]
            self.publish()

    def chat(self, message):
        tier = message.text.strip().upper().removeprefix("!")
        with self.lock:
            if self.poll and tier in set(TIERS) and message.user_id:
                self.votes[message.user_key] = tier
                self.publish()

    def command(self, req):
        with self.lock:
            if req.get("version") != self.version:
                raise ValueError("Board changed. Check the current item and try again.")
            action = req["action"]
            data = deepcopy(self.data)
            b = data["boards"][data["active"]]
            current = b["current"]
            key = req.get("key", current)
            ids = [item[0] for item in b["items"]]
            if key is not None and key not in ids:
                raise ValueError("Unknown item")
            details = {"item": self.cards.get(key, {}).get("name", key), "key": key}
            end_poll = False
            if action == "create":
                title = req["title"].strip()
                if not title or len(title) > 80 or title in data["boards"]:
                    raise ValueError("Choose a new board name (1–80 characters).")
                template = req["template"]
                if template == "custom":
                    names = [n.strip() for n in req["names"].splitlines() if n.strip()]
                    by_name = {c["name"].replace("\xa0", " ").casefold(): k for k, c in self.cards.items()}
                    items = [[by_name.get(n.casefold(), n), "Custom"] for n in names]
                else:
                    items = self.templates[template]
                if not 1 <= len(items) <= 300 or any(len(i[0]) > 80 for i in items):
                    raise ValueError("Use 1–300 entries of at most 80 characters.")
                if len({i[0].casefold() for i in items}) != len(items):
                    raise ValueError("Remove duplicate entries.")
                data["boards"][title] = project(
                    items, LABELS if template == SANTA_TITLE else DEFAULTS
                )
                data["active"] = title
                end_poll = True
            elif action == "switch" and req["title"] in data["boards"]:
                data["active"] = req["title"]
                end_poll = True
            elif action == "labels":
                labels = req["labels"]
                if len(labels) != 6 or any(not isinstance(x, str) or len(x) > 40 for x in labels):
                    raise ValueError("Use six labels of up to 40 characters.")
                b["labels"] = labels
            elif action == "select" and key:
                b["current"] = key
                end_poll = key != current
            elif action == "rank" and key and req["tier"] in set(TIERS):
                tier = req["tier"]
                pos = list(b["ranks"]).index(key) if key in b["ranks"] else None
                old = b["ranks"].pop(key, None)
                b["undo"].append([key, old, b["results"].get(key), pos])
                b["ranks"][key] = tier
                if key == current:
                    if self.votes:
                        b["results"][key] = winners(self.votes)
                        details["votes"] = dict(Counter(self.votes.values()))
                    remaining = ids[ids.index(key) + 1 :] + ids[: ids.index(key)]
                    b["current"] = next((i for i in remaining if i not in b["ranks"]), None)
                    end_poll = True
                details.update(tier=tier, previous=old, chat=b["results"].get(key))
            elif action == "undo" and b["undo"]:
                key, old, result, *position = b["undo"].pop()
                for field, value in [("ranks", old), ("results", result)]:
                    if value:
                        b[field][key] = value
                    else:
                        b[field].pop(key, None)
                if old and position:
                    b["ranks"].pop(key)
                    entries = list(b["ranks"].items())
                    entries.insert(position[0], (key, old))
                    b["ranks"] = dict(entries)
                b["current"] = key
                details = dict(key=key, item=self.cards.get(key, {}).get("name", key), restored=old)
                end_poll = True
            elif action == "vote" and current and not self.final:
                if self.poll:
                    self.poll, self.reveal = False, True
                    details["votes"] = dict(Counter(self.votes.values()))
                    action = "reveal"
                else:
                    self.votes = {}
                    self.poll, self.reveal = True, False
            elif action == "final":
                self.focus = None
                self.final = not self.final
                details["visible"] = self.final
            elif action == "focus" and req["tier"] in set(TIERS):
                tier = req["tier"]
                count = list(b["ranks"].values()).count(tier)
                page = int(req.get("page", 0))
                if not 0 <= page * 18 < count:
                    raise ValueError("No entries on this page")
                self.focus, self.page, self.final = tier, page, False
                details.update(tier=tier, page=page + 1)
            elif action != "marker":
                raise ValueError("Action unavailable")
            if data != self.data or list(b["ranks"]) != list(self.board["ranks"]):
                self._save(data)
            if action in {"rank", "select", "vote", "undo", "switch", "create"}:
                self.focus = None
            if end_poll:
                self.poll = self.reveal = self.final = False
                self.votes = {}
            self.version += 1
            self.publish()
            self.event(action, **details)
