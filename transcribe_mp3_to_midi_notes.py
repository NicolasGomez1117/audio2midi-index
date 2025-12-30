#!/usr/bin/env python3
"""
MP3 → MIDI → plain-text pitch list (deterministic, single-command CLI).
- Uses basic-pitch for transcription and pretty_midi for parsing.
- Splits hands with a simple pitch threshold (default middle C = 60).
- Groups short phrases by start-time gaps; timing is otherwise discarded.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
import tempfile
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

# Keep runtime deterministic and quiet before importing heavy deps.
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("TF_DETERMINISTIC_OPS", "1")
os.environ.setdefault("TMPDIR", str(Path(".tmp").resolve()))

import numpy as np
from basic_pitch import inference
import pretty_midi


Note = Tuple[float, int]  # (start_time_seconds, midi_pitch)
PitchIndex = dict

DEFAULT_GAP_SECONDS = 0.8
DEFAULT_SPLIT_PITCH = 60
FORMAT_VERSION = "1.0"
NUMBA_CACHE_DIR = os.environ.setdefault("NUMBA_CACHE_DIR", str(Path(".numba_cache").resolve()))
TMP_DIR = Path(os.environ["TMPDIR"])
TMP_DIR.mkdir(parents=True, exist_ok=True)
Path(NUMBA_CACHE_DIR).mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("audio2midi_index")


def set_deterministic(seed: int) -> None:
    """Set seeds for deterministic outputs where supported."""
    random.seed(seed)
    np.random.seed(seed)


def transcribe_mp3_to_midi(mp3_path: Path, midi_out_dir: Path) -> Path:
    """Run basic-pitch and return the generated MIDI path."""
    logger.info("Transcribing audio → MIDI with basic-pitch")
    midi_out_dir.mkdir(parents=True, exist_ok=True)
    inference.predict_and_save(
        [mp3_path],
        output_directory=midi_out_dir,
        save_midi=True,
        sonify_midi=False,
        save_model_outputs=False,
        save_notes=False,
        model_or_model_path=inference.ICASSP_2022_MODEL_PATH,
        midi_tempo=120,
    )
    midi_files = sorted(midi_out_dir.glob(f"{mp3_path.stem}*.mid"))
    if not midi_files:
        raise RuntimeError("No MIDI file produced; check transcription output.")
    logger.info("MIDI written to %s", midi_files[0])
    return midi_files[0]


def load_notes(midi_path: Path) -> List[Note]:
    """Extract note-on events from all non-drum tracks."""
    midi = pretty_midi.PrettyMIDI(str(midi_path))
    notes: List[Note] = []
    for instrument in midi.instruments:
        if instrument.is_drum:
            continue
        for note in instrument.notes:
            notes.append((float(note.start), int(note.pitch)))
    return sorted(notes, key=lambda x: (x[0], x[1]))


def split_hands(notes: Sequence[Note], split_pitch: int) -> Tuple[List[Note], List[Note]]:
    """Assign notes to LH/RH using a pitch cutoff."""
    left: List[Note] = []
    right: List[Note] = []
    for start, pitch in notes:
        (left if pitch <= split_pitch else right).append((start, pitch))
    return left, right


def group_phrases(notes: Sequence[Note], gap_seconds: float) -> List[List[int]]:
    """Group consecutive notes, breaking when start-time gaps exceed threshold."""
    phrases: List[List[int]] = []
    current: List[int] = []
    prev_start: float | None = None
    for start, pitch in notes:
        if prev_start is not None and start - prev_start > gap_seconds:
            if current:
                phrases.append(current)
                current = []
        current.append(pitch)
        prev_start = start
    if current:
        phrases.append(current)
    return phrases


def render_hand(label: str, phrases: Iterable[Iterable[int]]) -> List[str]:
    lines = [f"{label}:"]
    for phrase in phrases:
        lines.append(" ".join(str(p) for p in phrase))
    return lines


def build_pitch_index(notes: Sequence[Note], gap_seconds: float, split_pitch: int) -> PitchIndex:
    left, right = split_hands(notes, split_pitch)
    right_phrases = group_phrases(right, gap_seconds)
    left_phrases = group_phrases(left, gap_seconds)
    return {
        "version": FORMAT_VERSION,
        "gap_seconds": float(gap_seconds),
        "split_pitch": int(split_pitch),
        "hands": [
            {"label": "RH", "phrases": right_phrases},
            {"label": "LH", "phrases": left_phrases},
        ],
    }


def validate_pitch_index(index: PitchIndex) -> None:
    if not isinstance(index, dict):
        raise ValueError("Output must be a dict")
    required_top = {"version", "gap_seconds", "split_pitch", "hands"}
    missing = required_top - set(index.keys())
    if missing:
        raise ValueError(f"Missing required fields: {sorted(missing)}")
    if str(index["version"]) != FORMAT_VERSION:
        raise ValueError(f"Unsupported format version: {index['version']}")
    if not isinstance(index["gap_seconds"], (int, float)) or index["gap_seconds"] < 0:
        raise ValueError("gap_seconds must be a non-negative number")
    if not isinstance(index["split_pitch"], int) or not (0 <= index["split_pitch"] <= 127):
        raise ValueError("split_pitch must be an integer between 0 and 127")
    hands = index["hands"]
    if not isinstance(hands, list) or len(hands) != 2:
        raise ValueError("hands must be a list with two entries (RH, LH)")
    expected_labels = ["RH", "LH"]
    labels = [hand.get("label") for hand in hands if isinstance(hand, dict)]
    if labels != expected_labels:
        raise ValueError(f"hands must be ordered as RH then LH; got {labels}")
    for hand in hands:
        if not isinstance(hand, dict):
            raise ValueError("Each hand entry must be a dict")
        phrases = hand.get("phrases")
        if not isinstance(phrases, list):
            raise ValueError("phrases must be a list")
        for phrase in phrases:
            if not isinstance(phrase, list):
                raise ValueError("Each phrase must be a list")
            if not phrase:
                raise ValueError("Phrases must not be empty")
            for pitch in phrase:
                if not isinstance(pitch, int) or not (0 <= pitch <= 127):
                    raise ValueError(f"Invalid pitch value: {pitch}")


def to_text(index: PitchIndex) -> str:
    lines: List[str] = []
    for idx, hand in enumerate(index["hands"]):
        lines.extend(render_hand(hand["label"], hand["phrases"]))
        if idx == 0:
            lines.append("")  # spacer between RH and LH
    return "\n".join(lines)


def to_json(index: PitchIndex) -> str:
    return json.dumps(index, indent=2, sort_keys=False)


def validate_mp3(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path}")
    if path.suffix.lower() != ".mp3":
        raise ValueError(f"Input must be an MP3 file: {path}")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert piano MP3 to plain-text MIDI pitches.")
    parser.add_argument("mp3_path", type=Path, help="Input MP3 file (solo piano).")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("phrases.txt"),
        help="Output text file with MIDI pitch numbers.",
    )
    parser.add_argument(
        "--gap-seconds",
        type=float,
        default=DEFAULT_GAP_SECONDS,
        help="Phrase break gap in seconds (start-time to next start-time).",
    )
    parser.add_argument(
        "--split-pitch",
        type=int,
        default=DEFAULT_SPLIT_PITCH,
        help="Pitch cutoff for LH/RH split (<= goes to LH).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=0,
        help="Seed for deterministic outputs.",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging verbosity.",
    )
    return parser.parse_args(argv)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(levelname)s: %(message)s",
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.log_level)
    try:
        set_deterministic(args.seed)
        validate_mp3(args.mp3_path)
        with tempfile.TemporaryDirectory() as tmp_dir:
            midi_path = transcribe_mp3_to_midi(args.mp3_path, Path(tmp_dir))
            notes = load_notes(midi_path)
            if not notes:
                raise RuntimeError("No notes found in MIDI; check transcription model output.")
            index = build_pitch_index(notes, args.gap_seconds, args.split_pitch)
            validate_pitch_index(index)
            if args.format == "text":
                output = to_text(index)
            else:
                output = to_json(index)
            args.out.write_text(output, encoding="utf-8")
            logger.info("Pitch index written to %s (%s format)", args.out, args.format)
    except Exception as exc:
        logger.error("Transcription failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
