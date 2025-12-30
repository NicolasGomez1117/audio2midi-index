#!/usr/bin/env python3
"""
One-step workflow: MP3 → pitch index (text + JSON) with metadata.
Outputs to outputs/<track_name>/{index.json,index.txt,meta.json}.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from basic_pitch import inference

from transcribe_mp3_to_midi_notes import (
    DEFAULT_GAP_SECONDS,
    DEFAULT_SPLIT_PITCH,
    FORMAT_VERSION,
    build_pitch_index,
    configure_logging,
    load_notes,
    set_deterministic,
    to_json,
    to_text,
    transcribe_mp3_to_midi,
    validate_mp3,
    validate_pitch_index,
)

logger = logging.getLogger("audio2midi_index.one_step")

OUTPUT_ROOT = Path("outputs")


def git_hash(repo_root: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()
    except Exception:
        return "unknown"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="One-step MP3 → pitch index to outputs/<track>/")
    parser.add_argument("mp3_path", type=Path, help="Input MP3 file (solo instrument).")
    parser.add_argument(
        "--gap-seconds",
        type=float,
        default=DEFAULT_GAP_SECONDS,
        help="Phrase break gap in seconds.",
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
        "--output-root",
        type=Path,
        default=OUTPUT_ROOT,
        help="Root directory for rendered outputs.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging verbosity.",
    )
    return parser.parse_args(argv)


def write_outputs(index: dict, output_dir: Path, meta: dict) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.json").write_text(to_json(index), encoding="utf-8")
    (output_dir / "index.txt").write_text(to_text(index), encoding="utf-8")
    (output_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    logger.info("Wrote outputs to %s", output_dir)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.log_level)
    try:
        set_deterministic(args.seed)
        validate_mp3(args.mp3_path)
        track_name = args.mp3_path.stem
        output_dir = args.output_root / track_name
        with tempfile.TemporaryDirectory() as tmp_dir:
            midi_path = transcribe_mp3_to_midi(args.mp3_path, Path(tmp_dir))
            notes = load_notes(midi_path)
            if not notes:
                raise RuntimeError("No notes found in MIDI; check transcription model output.")
            index = build_pitch_index(notes, args.gap_seconds, args.split_pitch)
            validate_pitch_index(index)
        meta = {
            "source_file": str(args.mp3_path),
            "created_at": dt.datetime.utcnow().isoformat() + "Z",
            "tool_version": git_hash(Path(__file__).resolve().parent),
            "format_version": FORMAT_VERSION,
            "parameters": {
                "gap_seconds": args.gap_seconds,
                "split_pitch": args.split_pitch,
                "seed": args.seed,
                "backend": {
                    "name": "basic_pitch",
                    "model": str(inference.ICASSP_2022_MODEL_PATH),
                },
            },
        }
        write_outputs(index, output_dir, meta)
    except Exception as exc:
        logger.error("One-step workflow failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
