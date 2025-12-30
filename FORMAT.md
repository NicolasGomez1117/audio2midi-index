# Output Format Specification

## Scope
Deterministic pitch-only index derived from solo piano MP3s. No rhythm, duration, velocity, articulation, or notation.

## Text Format
- Encoding: UTF-8; ASCII characters only.
- Structure:
  - `RH:` header line, followed by zero or more phrase lines.
  - Blank line.
  - `LH:` header line, followed by zero or more phrase lines.
- Phrase line: one or more space-separated integers.
- Ordering: phrases appear in chronological order of note-on events per hand; integers within a phrase preserve note-on order. No sorting by pitch is applied.
- Allowed values: integers in `[0, 127]` (Middle C = 60).
- Forbidden: any tokens other than integers; negative numbers; decimals; additional sections; rhythm/duration/velocity symbols.
- Trailing newline: optional.

Example:
```
RH:
72 76 79 84
76 79 84 88

LH:
36
36
36
```

## JSON Format
- UTF-8 encoded JSON object:
  - `version`: string (currently `"1.0"`).
  - `gap_seconds`: non-negative number used for phrase grouping.
  - `split_pitch`: integer in `[0, 127]`; pitches `<= split_pitch` are LH.
  - `hands`: array of two objects, ordered `[RH, LH]`:
    - `label`: `"RH"` or `"LH"`.
    - `phrases`: array of non-empty arrays of integers in `[0, 127]`, ordered by note-on time.
- Ordering: `hands` array is fixed as `[RH, LH]`; phrases and pitches preserve chronological note-on order.

Example JSON:
```json
{
  "version": "1.0",
  "gap_seconds": 0.8,
  "split_pitch": 60,
  "hands": [
    { "label": "RH", "phrases": [[72, 76, 79, 84], [76, 79, 84, 88]] },
    { "label": "LH", "phrases": [[36], [36], [36]] }
  ]
}
```

### JSON Schema (informal)
- `type: object`
- `required: ["version", "gap_seconds", "split_pitch", "hands"]`
- `version: const "1.0"`
- `gap_seconds: number, minimum 0`
- `split_pitch: integer, minimum 0, maximum 127`
- `hands: array, length 2`
  - item 0: object `{label: "RH", phrases: array<array<integer[0,127]>>}`
  - item 1: object `{label: "LH", phrases: array<array<integer[0,127]>>}`
