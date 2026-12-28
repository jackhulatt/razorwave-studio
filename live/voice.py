"""The voice that reads messages out: Kokoro's George, or the Windows George if Kokoro fails.

Kokoro runs in a process of its own (``python -m live.voice``), below normal priority and on two threads, so
it gives way to the game, and a crash or a hang in it never reaches the stream app. Nothing leaves the PC.
Its two files go in ``data/voice/`` (docs/build/15-read-aloud.md says where they come from).
"""

from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path

FOLDER = Path("data") / "voice"
MODEL, VOICES = "kokoro-v1.0.onnx", "voices-v1.0.bin"
VOICE, SPEED = "bm_george", 1.0
THREADS = 2
LIMIT = 20.0                       # seconds for one message, starting Kokoro included
LOUD, PEAK = 0.1, 0.89             # as loud as the samples Jack picked it from
WINDOWS = r"""
$ErrorActionPreference = 'Stop'
$text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadLine()))
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media,ContentType=WindowsRuntime]
[void][Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime]
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Op($op, $type) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }
$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$v = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices |
  Where-Object { $_.DisplayName -like '*George*' } | Select-Object -First 1
if ($v) { $s.Voice = $v }
$st = Wait-Op ($s.SynthesizeTextToStreamAsync($text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
$r = New-Object Windows.Storage.Streams.DataReader($st.GetInputStreamAt(0))
[void](Wait-Op ($r.LoadAsync([uint32]$st.Size)) ([uint32]))
$b = New-Object byte[] $st.Size; $r.ReadBytes($b); [Console]::Out.Write([Convert]::ToBase64String($b))
"""


def as_wav(sound, rate: int) -> bytes:
    """A WAV with the silence trimmed off both ends, at the same loudness whoever made it."""
    import numpy as np

    a = np.asarray(sound, dtype=np.float32).reshape(-1)
    heard = np.flatnonzero(np.abs(a) > .01)
    if not len(heard):
        raise ValueError("the voice said nothing")
    a = a[max(0, heard[0] - int(.03 * rate)):heard[-1] + int(.12 * rate)]
    n = int(.05 * rate)
    level = np.sqrt(np.convolve(a * a, np.ones(n) / n, "same"))
    speech = level > level.max() * .15             # the pauses don't count
    a = a * (LOUD / np.sqrt(np.mean(a[speech] ** 2)))
    if (peak := np.abs(a).max()) > PEAK:
        a = a * (PEAK / peak)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((a * 32767).astype("<i2").tobytes())
    return out.getvalue()


def seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as w:
        return w.getnframes() / w.getframerate()


class Take:
    """One message being turned into sound."""

    def __init__(self):
        self.done = threading.Event()
        self.wav: bytes | None = None
        self.seconds = 0.0


class Voice:
    def __init__(self, folder: Path = FOLDER, log: Callable[[dict], None] = lambda e: None):
        self.folder, self.log = folder, log
        self.problem = ""                          # for the dashboard
        self._lock = threading.Lock()              # one at a time
        self._kokoro: subprocess.Popen | None = None
        self._closed = False

    def ask(self, text: str) -> Take:
        """Starts making it, and returns at once."""
        take = Take()
        threading.Thread(target=self._make, args=(text, take), name="voice", daemon=True).start()
        return take

    def _make(self, text: str, take: Take) -> None:
        try:
            with self._lock:
                began, problem, used = time.monotonic(), "", None
                for by, make in (("kokoro", self._by_kokoro), ("windows", self._by_windows)):
                    if self._closed:
                        return
                    try:
                        wav = make(text)
                        take.seconds, take.wav, used = seconds(wav), wav, by
                        break
                    except Exception as exc:       # whatever went wrong, try the next one
                        problem = problem or f"{type(exc).__name__}: {exc}"[:200]
                self.problem = "" if not problem else "The voice isn't working." if used is None \
                    else "Kokoro isn't working, so this is the Windows voice."
                # never the words: only how long it took, to see how it does beside a game
                self.log({"tool": "live", "type": "voice", "by": used, "problem": problem,
                          "took": round(time.monotonic() - began, 2), "lasts": round(take.seconds, 2)})
        finally:
            take.done.set()

    def _by_kokoro(self, text: str) -> bytes:
        if not all((self.folder / name).is_file() for name in (MODEL, VOICES)):
            raise FileNotFoundError(f"{MODEL} and {VOICES} aren't in {self.folder}")
        p = self._kokoro
        if p is None or p.poll() is not None:
            p = self._kokoro = subprocess.Popen(
                [sys.executable, "-m", "live.voice", str(self.folder.resolve())],
                cwd=Path(__file__).parents[1],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0))
        late = threading.Timer(LIMIT, p.kill)
        late.start()
        try:
            p.stdin.write(json.dumps({"text": text}).encode() + b"\n")
            p.stdin.flush()
            head = json.loads(p.stdout.readline() or b'{"error": "it stopped"}')
            if head.get("error"):
                raise RuntimeError(head["error"])
            wav = p.stdout.read(head["bytes"])
            if len(wav) != head["bytes"]:
                raise RuntimeError("it stopped")
            return wav
        except Exception:
            p.kill()                               # a fresh one next time
            raise
        finally:
            late.cancel()

    def _by_windows(self, text: str) -> bytes:
        import numpy as np

        if sys.platform != "win32":
            raise RuntimeError("no Windows voice here")
        script = base64.b64encode(WINDOWS.encode("utf-16-le")).decode()
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                              input=base64.b64encode(text.encode()) + b"\n", capture_output=True,
                              timeout=LIMIT, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        with wave.open(io.BytesIO(base64.b64decode(done.stdout))) as w:
            return as_wav(np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768, w.getframerate())

    def close(self) -> None:
        self._closed = True
        if self._kokoro is not None:
            self._kokoro.kill()


def main(folder: str) -> None:
    """Kokoro's own process: a line of JSON in, a line of JSON and then the WAV out, until the app closes."""
    import os

    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)                                  # anything a library prints goes elsewhere
    kokoro, model, voices = None, str(Path(folder) / MODEL), str(Path(folder) / VOICES)
    for line in sys.stdin.buffer:
        try:
            if kokoro is None:
                import onnxruntime as ort
                from kokoro_onnx import Kokoro
                o = ort.SessionOptions()
                o.intra_op_num_threads, o.inter_op_num_threads = THREADS, 1
                o.add_session_config_entry("session.intra_op.allow_spinning", "0")
                session = ort.InferenceSession(model, o, providers=["CPUExecutionProvider"])
                kokoro = Kokoro.from_session(session, voices)
            text = json.loads(line)["text"]
            wav, error = as_wav(*kokoro.create(text, voice=VOICE, speed=SPEED, lang="en-gb")), ""
        except Exception as exc:
            wav, error = b"", type(exc).__name__   # only that: the rest could quote the message
        out.write(json.dumps({"bytes": len(wav), "error": error}).encode() + b"\n" + wav)
        out.flush()


if __name__ == "__main__":
    main(sys.argv[1])
