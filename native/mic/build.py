"""Build from the repo root with the matching OBS source tree and a local Zig compiler."""

import os
import subprocess
from pathlib import Path

import numpy as np

root = Path("data/audio-lab").resolve()
here = Path(__file__).resolve().parent
zig = root / "toolchain/ziglang/zig.exe"
os.environ.update(ZIG_GLOBAL_CACHE_DIR=str(root / "zig-cache"), ZIG_LOCAL_CACHE_DIR=str(root / "zig-local"))
ref = np.load(root / "studio-keys.npy", allow_pickle=False)
if ref.shape != (385,) or not np.isfinite(ref).all() or ref.min() <= 0:
    raise ValueError("Invalid keyboard calibration")
(root / "calibration.h").write_text(
    "static const float profile[385]={" + ",".join(f"{x:.9e}f" for x in ref) + "};\n"
)
(root / "obsconfig.h").write_text("#define OBS_BETA 0\n#define OBS_RELEASE_CANDIDATE 0\n")
subprocess.run(
    [zig, "dlltool", "-m", "i386:x86-64", "-d", here / "obs.def", "-l", root / "libobs.a"], check=True
)
for source, output, extra in [("test.c", "mic-test", []), ("plugin.c", "razorwave-mic", [root / "libobs.a"])]:
    subprocess.run(
        [
            zig,
            "cc",
            "-O3",
            "-shared",
            "-Wall",
            "-Wextra",
            "-I",
            root / "obs-sdk/libobs",
            "-I",
            root,
            here / source,
            *extra,
            "-o",
            root / (output + ".dll"),
        ],
        check=True,
    )

rn = root / "obs-sdk/plugins/obs-filters/rnnoise"
for source, output, extra in [
    ("test_gate.c", "speech-test", []),
    ("speech.c", "razorwave-speech", [root / "libobs.a"]),
]:
    subprocess.run(
        [
            zig,
            "cc",
            "-O3",
            "-shared",
            "-Wall",
            "-DCOMPILE_OPUS",
            "-Wno-null-dereference",
            "-I",
            root / "obs-sdk/libobs",
            "-I",
            root,
            "-I",
            rn / "include",
            here / source,
            *sorted((rn / "src").glob("*.c")),
            *extra,
            "-o",
            root / (output + ".dll"),
        ],
        check=True,
    )
