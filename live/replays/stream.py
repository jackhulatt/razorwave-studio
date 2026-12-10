"""The packet stream inside a finished `.wowsreplay`.

Layout after the header blocks: u32 decompressed size, u32 compressed size, then the stream:
Blowfish ECB with the public community key, each 8-byte block XORed with the previous plain block,
then zlib. Packets: u32 size, u32 type, f32 battle clock, payload.

The live `temp.wowsreplay` is the same packet stream with no header, encryption or compression.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Iterator
from pathlib import Path

from cryptography.hazmat.decrepit.ciphers.algorithms import Blowfish
from cryptography.hazmat.primitives.ciphers import Cipher, modes

from live.replays.header import REPLAY_MAGIC, HeaderError

KEY = bytes([0x29, 0xB7, 0xC9, 0x09, 0x38, 0x3F, 0x84, 0x88,
             0xFA, 0x98, 0xEC, 0x4E, 0x13, 0x19, 0x79, 0xFB])
MAX_FILE = 256 * 1024 * 1024        # a long battle is ~10 MB; refuse anything absurd
MAX_STREAM = 512 * 1024 * 1024


def read_replay(path: Path) -> tuple[dict, bytes]:
    """A finished replay → (raw header JSON, decrypted packet stream). Raises HeaderError."""
    import json

    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_FILE + 1)
    except OSError as exc:
        raise HeaderError(f"couldn't read {path.name}: {exc.strerror or exc}") from None
    if len(data) > MAX_FILE:
        raise HeaderError(f"{path.name} is too big to be a replay")
    try:
        magic, count = struct.unpack_from("<II", data, 0)
        if magic != REPLAY_MAGIC:
            raise HeaderError(f"{path.name} isn't a WoWS replay")
        off, blocks = 8, []
        for _ in range(count):
            (size,) = struct.unpack_from("<I", data, off)
            blocks.append(data[off + 4:off + 4 + size])
            off += 4 + size
        expected, size = struct.unpack_from("<II", data, off)
    except struct.error:
        raise HeaderError(f"{path.name} is cut short") from None
    payload = data[off + 8:off + 8 + size]
    if len(payload) < size:
        raise HeaderError(f"{path.name} is cut short")
    try:
        header = json.loads(blocks[0].decode("utf-8"))
    except (IndexError, UnicodeDecodeError, ValueError):
        raise HeaderError(f"{path.name} has a broken header") from None
    stream = decrypt(payload, min(expected, MAX_STREAM))
    return header, stream


def decrypt(payload: bytes, limit: int = MAX_STREAM) -> bytes:
    n = len(payload) // 8 * 8
    raw = Cipher(Blowfish(KEY), modes.ECB()).decryptor().update(payload[:n])
    out = bytearray(n)
    prev = 0
    for i in range(0, n, 8):
        (v,) = struct.unpack_from("<Q", raw, i)
        v ^= prev
        prev = v
        struct.pack_into("<Q", out, i, v)
    z = zlib.decompressobj()
    try:
        data = z.decompress(bytes(out), limit + 1)
    except zlib.error:
        raise HeaderError("the replay's battle data is damaged") from None
    if len(data) > limit:
        raise HeaderError("the replay's battle data is too big")
    return data


def packets(data: bytes, start: int = 0) -> Iterator[tuple[int, float, bytes]]:
    """(type, battle clock, payload) for every whole packet. A cut-off last packet is skipped."""
    off = start
    while off + 12 <= len(data):
        size, ptype, clock = struct.unpack_from("<IIf", data, off)
        if off + 12 + size > len(data):
            return
        yield ptype, clock, data[off + 12:off + 12 + size]
        off += 12 + size
