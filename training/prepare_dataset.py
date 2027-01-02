from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

import mido

from bicox_models.composer import TOKEN_TO_ID

ALLOWED_LICENSES = {"BICO_OWNED", "CC0-1.0", "CC-BY-4.0"}
KEY_NAMES = ("C", "C_SHARP", "D", "D_SHARP", "E", "F", "F_SHARP", "G", "G_SHARP", "A", "A_SHARP", "B")
KEY_SIGNATURES = {
    "C": (0, "MAJOR"), "Am": (9, "MINOR"), "G": (7, "MAJOR"), "Em": (4, "MINOR"),
    "D": (2, "MAJOR"), "Bm": (11, "MINOR"), "A": (9, "MAJOR"), "F#m": (6, "MINOR"),
    "E": (4, "MAJOR"), "C#m": (1, "MINOR"), "B": (11, "MAJOR"), "G#m": (8, "MINOR"),
    "F#": (6, "MAJOR"), "D#m": (3, "MINOR"), "C#": (1, "MAJOR"), "A#m": (10, "MINOR"),
    "F": (5, "MAJOR"), "Dm": (2, "MINOR"), "Bb": (10, "MAJOR"), "Gm": (7, "MINOR"),
    "Eb": (3, "MAJOR"), "Cm": (0, "MINOR"), "Ab": (8, "MAJOR"), "Fm": (5, "MINOR"),
    "Db": (1, "MAJOR"), "Bbm": (10, "MINOR"), "Gb": (6, "MAJOR"), "Ebm": (3, "MINOR"),
    "Cb": (11, "MAJOR"), "Abm": (8, "MINOR"), "F♯": (6, "MAJOR"), "D♭": (1, "MAJOR"),
}


def _nearest_supported(value: float, low: int, high: int, quantum: int) -> int:
    rounded = int(round(value / quantum) * quantum)
    return max(low, min(high, rounded))


def _key_token(key: str | None) -> str:
    if key not in KEY_SIGNATURES:
        return "KEY_C_MAJOR"
    pitch_class, mode = KEY_SIGNATURES[key]
    return f"KEY_{KEY_NAMES[pitch_class]}_{mode}"


def _encode_wait(ticks: int) -> list[str]:
    tokens: list[str] = []
    remaining = max(0, ticks)
    while remaining:
        part = min(960, max(30, int(round(remaining / 30) * 30)))
        tokens.append(f"WAIT_{part}")
        remaining -= part
    return tokens


def midi_to_tokens(path: Path) -> tuple[list[str], dict[str, object]]:
    midi = mido.MidiFile(path)
    if midi.ticks_per_beat <= 0:
        raise ValueError("MIDI file has an invalid ticks-per-beat value.")

    tempo = 500_000
    time_signature = (4, 4)
    key_signature = None
    for track in midi.tracks:
        for message in track:
            if message.type == "set_tempo":
                tempo = message.tempo
            elif message.type == "time_signature":
                time_signature = (message.numerator, message.denominator)
            elif message.type == "key_signature":
                key_signature = message.key

    bpm = _nearest_supported(mido.tempo2bpm(tempo), 40, 240, 1)
    if time_signature not in {(2, 4), (3, 4), (4, 4), (6, 8), (9, 8), (12, 8)}:
        time_signature = (4, 4)
    ticks_to_model = 480 / midi.ticks_per_beat
    tokens = [
        f"TEMPO_{bpm}",
        f"METER_{time_signature[0]}_{time_signature[1]}",
        _key_token(key_signature),
    ]

    for track_index, track in enumerate(midi.tracks[:16]):
        absolute_tick = 0
        program = 0
        active_notes: dict[tuple[int, int], list[tuple[int, int]]] = {}
        completed: list[tuple[int, int, int, int, bool]] = []
        for message in track:
            absolute_tick += message.time
            if message.type == "program_change":
                program = message.program
            elif message.type == "note_on" and message.velocity > 0:
                key = (message.channel, message.note)
                active_notes.setdefault(key, []).append((absolute_tick, message.velocity))
            elif message.type == "note_off" or (message.type == "note_on" and message.velocity == 0):
                key = (message.channel, message.note)
                starts = active_notes.get(key)
                if starts:
                    start_tick, velocity = starts.pop(0)
                    duration = _nearest_supported(max(30, round((absolute_tick - start_tick) * ticks_to_model)), 30, 960, 30)
                    onset = max(0, int(round(start_tick * ticks_to_model / 30) * 30))
                    completed.append((onset, message.note, duration, velocity, message.channel == 9))

        if not completed:
            continue
        tokens.extend((f"TRACK_{track_index}", f"PROGRAM_{program}"))
        current_tick = 0
        for onset, note, duration, velocity, is_drum in sorted(completed):
            tokens.extend(_encode_wait(max(0, onset - current_tick)))
            tokens.append(f"DRUM_{note}" if is_drum and 35 <= note <= 81 else f"NOTE_{note}")
            tokens.append(f"DURATION_{duration}")
            tokens.append(f"VELOCITY_{_nearest_supported(velocity, 8, 120, 8)}")
            current_tick = onset
        tokens.append("<end_track>")

    note_event_count = sum(token.startswith(("NOTE_", "DRUM_")) for token in tokens)
    if note_event_count < 8:
        raise ValueError(f"MIDI file contains {note_event_count} note events; at least 8 are required.")
    if any(token not in TOKEN_TO_ID for token in tokens):
        unknown = next(token for token in tokens if token not in TOKEN_TO_ID)
        raise ValueError(f"MIDI conversion generated an unsupported token: {unknown}")

    metadata = {
        "bpm": bpm,
        "key": key_signature or "C",
        "time_signature": f"{time_signature[0]}/{time_signature[1]}",
        "ticks_per_beat": midi.ticks_per_beat,
        "track_count": min(len(midi.tracks), 16),
    }
    return tokens, metadata


def _split(sample_id: str, validation_fraction: float) -> str:
    digest = hashlib.sha256(sample_id.encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], "big") / (2**64)
    return "validation" if value < validation_fraction else "train"


def prepare_dataset(manifest: Path, data_root: Path, output: Path, validation_fraction: float = 0.1) -> dict[str, int]:
    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction must be between 0 and 1.")
    root = data_root.resolve(strict=True)
    seen_ids: set[str] = set()
    seen_content: set[str] = set()
    counts = {"train": 0, "validation": 0}
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f"Prepared dataset already exists: {output}")
    temporary_output: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as target:
            temporary_output = Path(target.name)
            with manifest.open("r", encoding="utf-8") as source:
                for line_number, line in enumerate(source, start=1):
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                        sample_id = item["sample_id"]
                        prompt = item["prompt"]
                        relative_midi = item["midi_path"]
                        license_name = item["license"]
                        rights_holder = item["rights_holder"]
                        consent_verified = item["consent_verified"]
                        metadata = item["metadata"]
                        if not all(isinstance(value, str) and value.strip() for value in (sample_id, prompt, relative_midi, license_name, rights_holder)):
                            raise ValueError("sample_id, prompt, midi_path, license, and rights_holder must be non-empty strings.")
                        if license_name not in ALLOWED_LICENSES:
                            raise ValueError(f"License {license_name!r} is not in the approved training-license allowlist.")
                        if consent_verified is not True:
                            raise ValueError("consent_verified must be true before training use.")
                        if license_name == "CC-BY-4.0" and not str(item.get("attribution", "")).strip():
                            raise ValueError("CC-BY-4.0 samples require an attribution field.")
                        if not isinstance(metadata, dict):
                            raise ValueError("metadata must be a JSON object.")
                        midi_path = (root / relative_midi).resolve(strict=True)
                        if not midi_path.is_relative_to(root) or not midi_path.is_file():
                            raise ValueError("midi_path must point to a file inside data_root.")
                        if midi_path.suffix.lower() not in {".mid", ".midi"}:
                            raise ValueError("Only MIDI files are accepted by this symbolic-composition dataset pipeline.")
                        if sample_id in seen_ids:
                            raise ValueError(f"Duplicate sample_id {sample_id!r}.")
                        seen_ids.add(sample_id)
                        digest = hashlib.sha256(midi_path.read_bytes()).hexdigest()
                        if digest in seen_content:
                            raise ValueError(f"Duplicate MIDI content detected for sample_id {sample_id!r}.")
                        seen_content.add(digest)

                        tokens, midi_metadata = midi_to_tokens(midi_path)
                        tags = [
                            str(metadata.get(field, "")).strip()
                            for field in ("country", "genre", "mood", "language", "instruments")
                            if metadata.get(field)
                        ]
                        enriched_prompt = prompt.strip()
                        if tags:
                            enriched_prompt = f"{enriched_prompt}. Musical context: {', '.join(tags)}."
                        record = {
                            "sample_id": sample_id,
                            "prompt": enriched_prompt,
                            "tokens": tokens,
                            "split": _split(sample_id, validation_fraction),
                            "provenance": {
                                "license": license_name,
                                "rights_holder": rights_holder,
                                "consent_verified": consent_verified,
                                "attribution": item.get("attribution"),
                                "sha256": digest,
                            },
                            "metadata": {**metadata, **midi_metadata},
                        }
                        target.write(json.dumps(record, ensure_ascii=False) + "\n")
                        counts[record["split"]] += 1
                    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError) as error:
                        raise ValueError(f"{manifest}:{line_number}: {error}") from error

        if not counts["train"] or not counts["validation"]:
            raise ValueError(
                f"Prepared dataset requires both train and validation examples; got {counts['train']} train and {counts['validation']} validation."
            )
        os.replace(temporary_output, output)
    except Exception:
        if temporary_output is not None and temporary_output.exists():
            temporary_output.unlink()
        raise
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate licensed MIDI and prepare BicoX composer examples.")
    parser.add_argument("--manifest", type=Path, required=True, help="JSONL rights manifest.")
    parser.add_argument("--data-root", type=Path, required=True, help="Directory containing the referenced MIDI files.")
    parser.add_argument("--output", type=Path, required=True, help="Prepared JSONL output path.")
    parser.add_argument("--validation-fraction", type=float, default=0.1)
    args = parser.parse_args()
    counts = prepare_dataset(args.manifest, args.data_root, args.output, args.validation_fraction)
    print(json.dumps({"output": str(args.output), **counts}, indent=2))


if __name__ == "__main__":
    main()
