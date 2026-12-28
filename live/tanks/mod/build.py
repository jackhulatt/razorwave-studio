"""Builds the Razorwave XP mod: `uv run python -m live.tanks.mod.build` (Windows, with the game installed).

World of Tanks runs mods as Python 2.7 bytecode. The game comes with exactly that Python, so this borrows
its `python27.dll` to compile the mod, in a process of its own. Nothing in the game folder is changed: the
finished `.wotmod` goes in `data/live/mod/`, laid out as Aslain's custom mods folder wants it.
"""

from __future__ import annotations

import ctypes
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from ..watcher import find_game

SOURCE = Path(__file__).with_name("mod_razorwave_xp.py")
INSIDE = "res/scripts/client/gui/mods/mod_razorwave_xp.pyc"
MAGIC = b"\x03\xf3\r\n"                       # Python 2.7
STAMP = (2026, 12, 27, 0, 0, 0)               # the same source gives the same file
OUT = Path(__file__).resolve().parents[3] / "data" / "live" / "mod"

COMPILE = """
import imp, marshal
source = open({source!r}, 'rb').read().replace('\\r\\n', '\\n')
code = compile(source, 'mod_razorwave_xp.py', 'exec')
out = open({out!r}, 'wb')
out.write(imp.get_magic() + '\\0\\0\\0\\0' + marshal.dumps(code))
out.close()
"""


def version() -> str:
    return re.search(r'^VERSION = "([\d.]+)"', SOURCE.read_text(encoding="utf-8"), re.M)[1]


def run_python2(dll: Path, script: str) -> int:
    """Run a script in the game's Python. Call it in a throwaway process: it can only be started once."""
    py = ctypes.CDLL(str(dll))
    for flag in ("Py_NoSiteFlag", "Py_IgnoreEnvironmentFlag", "Py_DontWriteBytecodeFlag"):
        ctypes.c_int.in_dll(py, flag).value = 1
    home = ctypes.c_char_p(b"none")           # it has no library folder, and needs none for this
    py.Py_SetPythonHome(home)
    py.Py_Initialize()
    return py.PyRun_SimpleStringFlags(script.encode("ascii"), None)


def compile_mod(game: Path, out: Path) -> bytes:
    dll = game / "win64" / "python27.dll"
    if not dll.is_file():
        raise SystemExit(f"The game's Python isn't at {dll}")
    out.unlink(missing_ok=True)
    done = subprocess.run([sys.executable, "-m", "live.tanks.mod.build", "--compile", str(dll), str(out)],
                          capture_output=True, text=True, timeout=60, cwd=SOURCE.parents[3])
    code = out.read_bytes() if out.exists() else b""
    if done.returncode or not code.startswith(MAGIC):
        raise SystemExit(f"The mod didn't compile: {done.stderr.strip()[-500:]}")
    return code


def pack(code: bytes, path: Path) -> None:
    """A .wotmod is a zip without compression, with an entry for every folder."""
    meta = (f"<root>\n  <id>razorwave.xp</id>\n  <version>{version()}</version>\n"
            "  <name>Razorwave XP</name>\n"
            "  <description>Saves the XP and builds on your own tanks to a file, for the Razorwave Live app."
            "</description>\n</root>\n").encode()
    folders = [INSIDE[:m.end()] for m in re.finditer("/", INSIDE)]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name, data in [("meta.xml", meta), *((f, b"") for f in folders), (INSIDE, code)]:
            info = zipfile.ZipInfo(name, STAMP)
            info.external_attr = 0x10 if name.endswith("/") else 0x20
            z.writestr(info, data)


def build(game: Path, out: Path = OUT) -> Path:
    folder = out / "mods" / "version"         # Aslain puts the game's version in place of "version"
    folder.mkdir(parents=True, exist_ok=True)
    temp = out / "mod_razorwave_xp.pyc"
    code = compile_mod(game, temp)
    temp.unlink()
    for old in folder.glob("razorwave.xp_*.wotmod"):
        old.unlink()
    path = folder / f"razorwave.xp_{version()}.wotmod"
    pack(code, path)
    return path


def main(args: list[str]) -> int:
    if args[:1] == ["--compile"]:
        return run_python2(Path(args[1]), COMPILE.format(source=str(SOURCE), out=args[2]))
    game = Path(args[0]) if args else find_game()
    if game is None:
        raise SystemExit("World of Tanks wasn't found. Give its folder after the command.")
    print(f"Built {build(game)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
