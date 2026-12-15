# Scarlett Solo mic filters

Built for OBS 32.1.1 on Windows x64 at 48 kHz stereo. Both filters collapse stereo to
mono for the single mic. Leave the instrument channel unused. Each stage adds 768
samples of delay. The 75 Hz low cut stays active at zero keyboard reduction.
The keyboard profile consists of 385 power values compiled into the DLL.

The live dashboard under Settings reads the OBS meter and checks the filter settings.
Gentle and Studio use both native filters. Built-in removes them and uses the OBS
compressor, expander and limiter. Restore original reinstates the saved switches,
settings and order from `data/audio-lab/before-native.json`. Keep this backup.
The dashboard never starts an OBS output. Close any old Audio Lab bridge first.

## Local build

From the project root with the matching OBS source headers and a keyboard-only
interval in a mono 48 kHz calibration WAV, run the following in PowerShell.
Skip the first two commands if the dependencies are already present.

```powershell
uv pip install --target data/audio-lab/toolchain ziglang==0.14.1
git clone --depth 1 --branch 32.1.1 https://github.com/obsproject/obs-studio.git data/audio-lab/obs-sdk
uv run python -m audio_studio path/to/Close.wav --start 5 --end 11
uv run python native/mic/build.py
```

The build creates `mic-test.dll` and `speech-test.dll` for isolated DSP tests.
With OBS closed, install `razorwave-mic.dll` and `razorwave-speech.dll` in separate
`%ProgramData%\obs-studio\plugins\<module>\bin\64bit` folders named after each DLL
without its extension. Keep a sibling `<module>\data` directory and include
`obs-sdk/plugins/obs-filters/rnnoise/COPYING` in the speech module's data folder.
Reopen OBS and verify the modules in the log.
Restore the original chain before uninstalling the plug-in.

## Speech gate

The Speech presets add the gate to Gentle after expansion so that the detector
hears levels similar to the approved recording. Keep the limiter last. The dry
path is time-aligned with RNNoise. The mix slider affects only the audio blend.
Threshold zero bypasses gating. A closed level of −100 dB gives digital silence.
Changing lookahead changes the delay, so adjust that slider between sessions.
Total gate delay is 10 ms plus lookahead. The 50 ms setting recreates D's original
envelope. The 30 ms default opens over 10 ms to protect the beginning of words.
The dashboard reads a session-local probability and heartbeat for one gate instance.
No audio passes through Studio.
