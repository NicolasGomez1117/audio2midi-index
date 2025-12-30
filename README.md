# MP3 to Plain-Text MIDI Pitches

This tool converts a solo piano MP3 into a deterministic, human-readable list of MIDI note numbers. It transcribes audio to MIDI with basic-pitch, strips all timing/dynamics, splits left/right hand by pitch cutoff, and groups notes into short phrases using start-time gaps. Middle C is MIDI 60.

Assumptions:
- Input is a clean solo piano MP3; other sources may reduce accuracy.
- Hand split is a simple pitch threshold (default 60).
- Phrase grouping uses a fixed gap threshold; rhythm must be inferred by ear.

Usage:
```sh
pip install -r requirements.txt
python transcribe_mp3_to_midi_notes.py input.mp3 --out phrases.txt --gap-seconds 0.8 --split-pitch 60 --format text
```
Optional flags: `--seed` (default 0) for deterministic runs, `--log-level` for verbosity, `--format json` for a machine-parseable output. The command downloads transcription weights automatically on first run.

## Quick Start: Learning a Piece
- Single command:
  ```sh
  python one_step_transcribe.py path/to/track.mp3
  ```
- Outputs land in `outputs/<track_name>/`:
  - `index.json` (machine-readable, validated)
  - `index.txt` (human-readable)
  - `meta.json` (source file, tool/git hash when available, parameters, timestamp)
- Defaults: `--gap-seconds 0.8`, `--split-pitch 60`, `--seed 0`. Adjust via flags if needed; no prompts are shown.

## Verification
- Fixtures live in `fixtures/` (`fixture.mp3`, `fixture_expected.json`).
- Run the regression check: `python verify_fixture.py`
- The check runs the CLI with JSON output and compares against the golden JSON. It fails on:
  - missing files
  - format/schema violations
  - ordering differences
  - pitch list differences (integers must match exactly; no tolerated deltas)
