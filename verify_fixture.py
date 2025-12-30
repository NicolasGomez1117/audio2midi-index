#!/usr/bin/env python3
"""
Minimal regression check using the bundled fixture.
- Runs the CLI on fixtures/fixture.mp3.
- Emits JSON and compares to fixtures/fixture_expected.json.
Fails loudly on format violations, ordering mismatches, or pitch differences.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from transcribe_mp3_to_midi_notes import set_deterministic, validate_mp3, validate_pitch_index


FIXTURE_AUDIO = Path("fixtures/fixture.mp3")
FIXTURE_EXPECTED = Path("fixtures/fixture_expected.json")


def run_cli_to_json(mp3_path: Path, gap_seconds: float, split_pitch: int, seed: int) -> dict:
    validate_mp3(mp3_path)
    set_deterministic(seed)
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp_out:
        tmp_path = Path(tmp_out.name)
    cmd = [
        sys.executable,
        "transcribe_mp3_to_midi_notes.py",
        str(mp3_path),
        "--out",
        str(tmp_path),
        "--format",
        "json",
        "--gap-seconds",
        str(gap_seconds),
        "--split-pitch",
        str(split_pitch),
        "--seed",
        str(seed),
        "--log-level",
        "ERROR",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Pipeline failed (exit {proc.returncode}): {proc.stderr.strip()}")
    try:
        parsed = json.loads(tmp_path.read_text())
    finally:
        tmp_path.unlink(missing_ok=True)
    validate_pitch_index(parsed)
    return parsed


def compare_indices(actual: dict, expected: dict) -> None:
    if actual["version"] != expected["version"]:
        raise AssertionError(f"version mismatch: {actual['version']} != {expected['version']}")
    if actual["split_pitch"] != expected["split_pitch"]:
        raise AssertionError(f"split_pitch mismatch: {actual['split_pitch']} != {expected['split_pitch']}")
    # Gap may differ slightly if caller overrides; compare when provided.
    if abs(float(actual["gap_seconds"]) - float(expected["gap_seconds"])) > 1e-6:
        raise AssertionError(f"gap_seconds mismatch: {actual['gap_seconds']} != {expected['gap_seconds']}")
    for hand_idx, hand in enumerate(expected["hands"]):
        act_hand = actual["hands"][hand_idx]
        if act_hand["label"] != hand["label"]:
            raise AssertionError(f"hand label mismatch at index {hand_idx}: {act_hand['label']} != {hand['label']}")
        if len(act_hand["phrases"]) != len(hand["phrases"]):
            raise AssertionError(f"phrase count mismatch for {hand['label']}: {len(act_hand['phrases'])} != {len(hand['phrases'])}")
        for phrase_idx, phrase in enumerate(hand["phrases"]):
            act_phrase = act_hand["phrases"][phrase_idx]
            if act_phrase != phrase:
                raise AssertionError(
                    f"{hand['label']} phrase {phrase_idx} mismatch: {act_phrase} != {phrase}"
                )


def main(argv: Sequence[str] | None = None) -> int:
    if not FIXTURE_AUDIO.exists():
        print(f"Fixture audio missing at {FIXTURE_AUDIO}. Regenerate via ffmpeg or drop a test MP3.", file=sys.stderr)
        return 1
    if not FIXTURE_EXPECTED.exists():
        print(f"Expected JSON missing at {FIXTURE_EXPECTED}.", file=sys.stderr)
        return 1

    expected = json.loads(FIXTURE_EXPECTED.read_text())
    validate_pitch_index(expected)
    actual = run_cli_to_json(FIXTURE_AUDIO, gap_seconds=0.8, split_pitch=60, seed=0)
    compare_indices(actual, expected)
    print("Fixture verification passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
