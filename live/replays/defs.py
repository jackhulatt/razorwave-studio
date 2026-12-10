"""The game's entity definitions (`.def` XML), read as data to decode the packets in a replay.

Jack extracts them with the wows-toolkit Resource Unpacker into `wows-defs/res/` after every patch.
They are Wargaming's files: `wows-defs/` is git-ignored and never committed. Our own decoder; no
third-party code runs.

Gotchas (from the spike, 9–10 Dec 2026):
- client methods and client properties are numbered in order of their payload size (stable sort);
  a variable-length method counts as 0xFFFF + its VariableLengthHeaderSize
- entities are numbered from 1 in the order of `entities.xml`
"""

from __future__ import annotations

import io
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

INF = 0xFFFF
SIMPLE = {"INT8": "b", "UINT8": "B", "INT16": "h", "UINT16": "H", "INT32": "i", "UINT32": "I",
          "INT64": "q", "UINT64": "Q", "FLOAT": "f", "FLOAT32": "f", "FLOAT64": "d"}
VEC = {"VECTOR2": 2, "VECTOR3": 3, "VECTOR4": 4}
BLOBS = ("STRING", "UNICODE_STRING", "BLOB", "PYTHON")
CLIENT_FLAGS = {"ALL_CLIENTS", "OTHER_CLIENTS", "OWN_CLIENT", "CELL_PUBLIC_AND_OWN", "BASE_AND_CLIENT"}


class DefsError(ValueError):
    pass


def _xml(path: Path) -> ET.Element:
    try:
        return ET.fromstring(path.read_bytes().decode("utf-8", "replace"))
    except OSError as exc:
        raise DefsError(f"missing {path.name}: {exc.strerror or exc}") from None
    except ET.ParseError as exc:
        raise DefsError(f"{path.name} isn't readable XML: {exc}") from None


def _read(s: io.BytesIO, n: int) -> bytes:
    data = s.read(n)
    if len(data) < n:
        raise EOFError("payload cut short")
    return data


class T:
    """One type from the definitions: knows its fixed size (or INF) and how to read itself."""

    def __init__(self, kind: str, **kw):
        self.kind = kind
        self.__dict__.update(kw)

    def size(self) -> int:
        k = self.kind
        if k in SIMPLE:
            return struct.calcsize(SIMPLE[k])
        if k in VEC:
            return 4 * VEC[k]
        if k == "FIXED_DICT":
            return INF if self.allow_none else min(INF, sum(t.size() for t in self.attrs.values()))
        if k == "ARRAY":
            return min(INF, self.of.size() * self.n) if self.n is not None else INF
        return INF

    def read(self, s: io.BytesIO):
        k = self.kind
        if k in SIMPLE:
            f = SIMPLE[k]
            return struct.unpack(f, _read(s, struct.calcsize(f)))[0]
        if k in VEC:
            return struct.unpack("f" * VEC[k], _read(s, 4 * VEC[k]))
        if k in BLOBS:
            n = _read(s, 1)[0]
            if n == 0xFF:
                a, b, c = _read(s, 3)
                n = a | b << 8 | c << 16
            data = _read(s, n)
            if k in ("STRING", "UNICODE_STRING"):
                try:
                    return data.decode("utf-8")
                except UnicodeDecodeError:
                    return data
            return data
        if k == "FIXED_DICT":
            if self.allow_none:
                flag = s.read(1)
                if flag == b"\x00":
                    return None
                if flag != b"\x01":
                    s.seek(-len(flag), 1)
            return {name: t.read(s) for name, t in self.attrs.items()}
        if k == "ARRAY":
            n = self.n if self.n is not None else _read(s, 1)[0]
            return [self.of.read(s) for _ in range(n)]
        if k == "USER_TYPE":
            if self.inner.kind != "BLOB":
                _read(s, 1)
            return self.inner.read(s)
        if k == "MAILBOX":
            return _read(s, 6)
        raise DefsError(f"can't read type {k}")


class Defs:
    """`Defs(Path('wows-defs/res/scripts'))`. Raises DefsError if the folder is missing or broken."""

    def __init__(self, scripts_dir: Path):
        self.base = Path(scripts_dir)
        self.alias = {c.tag: c for c in _xml(self.base / "entity_defs" / "alias.xml")}
        root = _xml(self.base / "entities.xml")
        cse = root.find("ClientServerEntities")
        names = [c.tag for c in (cse if cse is not None else root)]
        self.entities: dict[str, dict] = {}
        self.by_index: dict[int, dict] = {}
        for i, name in enumerate(names):
            ent = {"name": name, "props": [], "client_methods": []}
            self._section(ent, _xml(self.base / "entity_defs" / f"{name}.def"))
            ent["methods"] = sorted(ent["client_methods"], key=lambda m: m["size"])
            ent["props_client"] = sorted((p for p in ent["props"] if p["flags"] in CLIENT_FLAGS),
                                         key=lambda p: p["size"])
            self.entities[name] = ent
            self.by_index[i + 1] = ent

    def type_of(self, sec: ET.Element) -> T:
        name = (sec.text or "").strip()
        if name in self.alias:
            return self.type_of(self.alias[name])
        if name in SIMPLE or name in VEC or name in BLOBS or name == "MAILBOX":
            return T(name)
        if name == "FIXED_DICT":
            attrs = {p.tag: self.type_of(p.find("Type")) for p in sec.find("Properties")}
            none = sec.find("AllowNone")
            return T("FIXED_DICT", attrs=attrs, allow_none=none is not None and none.text.strip() == "true")
        if name in ("ARRAY", "TUPLE"):
            size = sec.find("size")
            return T("ARRAY", of=self.type_of(sec.find("of")), n=int(size.text) if size is not None else None)
        if name == "USER_TYPE":
            inner = sec.find("Type")
            return T("USER_TYPE", inner=self.type_of(inner) if inner is not None else T("BLOB"))
        raise DefsError(f"unknown type {name!r}")

    def _section(self, ent: dict, sec: ET.Element) -> None:
        imp = sec.find("Implements")
        if imp is not None:
            for it in imp:
                self._section(ent, _xml(self.base / "entity_defs" / "interfaces" / f"{it.text.strip()}.def"))
        props = sec.find("Properties")
        if props is not None:
            for p in props:
                t = self.type_of(p.find("Type"))
                ent["props"] = [x for x in ent["props"] if x["name"] != p.tag]
                ent["props"].append({"name": p.tag, "type": t, "flags": p.find("Flags").text.strip(),
                                     "size": min(t.size(), INF)})
        methods = sec.find("ClientMethods")
        if methods is not None:
            seen = {m["name"] for m in ent["client_methods"]}
            for m in methods:
                if m.tag in seen:
                    continue
                args_sec = m.find("Args")
                if args_sec is not None:
                    args = [(a.tag, self.type_of(a)) for a in args_sec]
                else:
                    args = [(None, self.type_of(a)) for a in m.findall("Arg")]
                total = sum(t.size() for _, t in args)
                header = m.find("VariableLengthHeaderSize")
                try:
                    head = int((header.text or "").strip())
                except (ValueError, AttributeError):
                    head = 1
                size = INF + head if total >= INF else total + head
                ent["client_methods"].append({"name": m.tag, "args": args, "size": size})


def decode_args(method: dict, payload: bytes) -> list:
    """A method call's arguments, in order. Raises EOFError/DefsError/struct.error if they don't fit."""
    s = io.BytesIO(payload)
    return [t.read(s) for _, t in method["args"]]
