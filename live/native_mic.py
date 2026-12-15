"""Manage only the named Mic/Aux chain on the local Scarlett. Never start an OBS output."""

import copy
import json
from pathlib import Path

from audio_obs import MIC, PRESET, idle

BACKUP = Path("data/audio-lab/before-native.json")
KEYS = "razorwave_keys"
DEESS = "razorwave_deess"
SPEECH = "razorwave_speech"
GATE = "noise_gate_filter"
EXTRA = {
    KEYS: "Razorwave keys and low cut",
    DEESS: "Razorwave de-esser",
    SPEECH: "Razorwave speech gate",
    GATE: "Typing gate",
}
ORDER = [
    "noise_suppress_filter",
    KEYS,
    "compressor_filter",
    DEESS,
    "expander_filter",
    SPEECH,
    GATE,
    "limiter_filter",
]
BLENDS = {f"speech{mix}": mix for mix in (30, 55, 80, 100)}
BLENDS["typing"] = 30
MODES = ("gentle", "studio", "basic", *BLENDS)


def current(obs):
    device = obs.request("GetInputSettings", {"inputName": MIC})["inputSettings"].get("device_id")
    choices = obs.request(
        "GetInputPropertiesListPropertyItems", {"inputName": MIC, "propertyName": "device_id"}
    )
    if not any(
        i["itemValue"] == device and i["itemEnabled"] and i["itemName"] == "Microphone (Scarlett Solo USB)"
        for i in choices["propertyItems"]
    ):
        raise ValueError("Mic/Aux must use the Scarlett Solo. Restore any cable route first.")
    for name, expected in [("SampleRate", "48000"), ("ChannelSetup", "Stereo")]:
        p = obs.request("GetProfileParameter", dict(parameterCategory="Audio", parameterName=name))
        if (p.get("parameterValue") or p.get("defaultParameterValue")) != expected:
            raise ValueError("Studio mic requires OBS at 48 kHz stereo.")
    rows = obs.request("GetSourceFilterList", {"sourceName": MIC})["filters"]
    filters = {}
    for r in sorted(rows, key=lambda r: r["filterIndex"]):
        k = r["filterKind"].removesuffix("_v2")
        if k in filters or k not in ORDER or (k in EXTRA and r["filterName"] != EXTRA[k]):
            raise ValueError("Unexpected Mic/Aux filters. Check OBS before applying.")
        filters[k] = dict(name=r["filterName"], settings=r["filterSettings"], enabled=r["filterEnabled"])
    if not PRESET.keys() <= filters.keys():
        raise ValueError("Expected the four original Mic/Aux filters.")
    return dict(
        device=device,
        collection=obs.request("GetSceneCollectionList")["currentSceneCollectionName"],
        filters=filters,
    )


def target(base, preset):
    if preset not in MODES:
        raise ValueError("Unknown mic preset.")
    state = copy.deepcopy(base)
    chain = state["filters"]
    for k, f in chain.items():
        f["enabled"] = k != "noise_suppress_filter"
    gentle = preset != "studio"
    chain["compressor_filter"]["settings"].update(
        ratio=2.0 if gentle else 3.0,
        threshold=-32.0,
        attack_time=5,
        release_time=150,
        output_gain=16.5 if gentle else 17.5,
    )
    chain["expander_filter"]["settings"].update(
        presets="expander",
        ratio=3.0,
        threshold=-44.0,
        attack_time=5,
        release_time=200,
        output_gain=0.0,
        detector="RMS",
    )
    chain["limiter_filter"]["settings"].update(threshold=-2.0, release_time=90)
    if preset != "basic":
        for k, name in EXTRA.items():
            settings = {"strength": 50.0 if k == DEESS and preset == "typing" else 100.0}
            if k == GATE:
                if preset != "typing":
                    continue
                settings = dict(
                    open_threshold=-24.0,
                    close_threshold=-44.0,
                    attack_time=2,
                    hold_time=200,
                    release_time=180,
                )
            elif k == SPEECH:
                if preset not in BLENDS:
                    continue
                settings = dict(
                    mix=BLENDS[preset], threshold=45, lookahead=30, hold=50, fade=100, floor_db=-100
                )
                if preset == "typing":
                    # Keep quiet endings audible while the second gate is still open.
                    settings.update(hold=120, fade=180)
            chain[k] = dict(name=name, settings=settings, enabled=True)
    state["filters"] = {k: chain[k] for k in ORDER if k in chain}
    return state


def same(a, b):
    return a == b and list(a["filters"]) == list(b["filters"])


def validate(actual, base):
    if any(actual[k] != base[k] for k in ("collection", "device")) or any(
        actual["filters"][k]["name"] != f["name"] for k, f in base["filters"].items()
    ):
        raise ValueError("Mic/Aux or the scene collection changed. Check the saved backup.")


def write(obs, state):
    idle(obs)
    old = current(obs)
    chain = state["filters"]
    validate(old, {**state, "filters": {k: f for k, f in chain.items() if k not in EXTRA}})
    for k, f in old["filters"].items():
        if k in EXTRA and k not in chain:
            obs.request("RemoveSourceFilter", dict(sourceName=MIC, filterName=f["name"]))
    for i, (k, f) in enumerate(chain.items()):
        key = dict(sourceName=MIC, filterName=f["name"])
        if k not in old["filters"]:
            obs.request("CreateSourceFilter", dict(**key, filterKind=k, filterSettings=f["settings"]))
        elif old["filters"][k]["settings"] != f["settings"]:
            obs.request("SetSourceFilterSettings", dict(**key, filterSettings=f["settings"], overlay=False))
        obs.request("SetSourceFilterIndex", dict(**key, filterIndex=i))
        obs.request("SetSourceFilterEnabled", dict(**key, filterEnabled=f["enabled"]))
    actual = current(obs)
    if not same(actual, state):
        diff = [k for k in chain if chain[k] != actual["filters"].get(k)]
        raise RuntimeError(f"OBS did not confirm {diff or 'filter order'}.")


def change(obs, preset, path=BACKUP):
    idle(obs)
    previous = current(obs)
    if path.exists():
        base = json.loads(path.read_text(encoding="utf8"))
        validate(previous, base)
    else:
        if preset == "restore" or EXTRA.keys() & previous["filters"].keys():
            raise ValueError("No original OBS backup available.")
        base = previous
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf8") as file:
            json.dump(base, file, indent=2)
    desired = base if preset == "restore" else target(base, preset)
    if not same(previous, desired):
        try:
            write(obs, desired)
        except Exception as exc:
            try:
                write(obs, previous)
            except Exception as recovery:
                raise RuntimeError(f"{exc} Check Mic/Aux. Restoration failed. {recovery}") from exc
            raise
    return desired
