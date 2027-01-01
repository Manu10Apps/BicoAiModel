from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import soundfile as sf
from bicox_models.quality import evaluate_audio_path

ALLOWED_LICENSES = {"BICO_OWNED", "CC0-1.0", "CC-BY-4.0"}
ALLOWED_AUDIO_TYPES = {
    "speech",
    "singing",
    "traditional_music",
    "original_song",
    "original_instrumental",
    "isolated_vocal",
    "isolated_instrument",
    "choir",
    "drums",
}
ALLOWED_EXTENSIONS = {".wav", ".flac", ".ogg", ".aiff", ".aif"}
REQUIRED_FIELDS = (
    "sample_id",
    "dataset",
    "audio_path",
    "language",
    "country",
    "genre",
    "instrument",
    "vocal_style",
    "bpm",
    "key",
    "time_signature",
    "mood",
    "audio_type",
    "license",
    "rights_holder",
    "license_reference",
    "consent_record_id",
    "consent_verified",
    "ai_training_consent",
    "commercial_generation_consent",
    "cultural_metadata",
)
MAX_AUDIO_FILE_BYTES = 2 * 1024 * 1024 * 1024


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _split(sample_id: str, validation_fraction: float) -> str:
    digest = hashlib.sha256(sample_id.encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], "big") / (2**64)
    return "validation" if value < validation_fraction else "train"


def _validate_record(item: dict[str, Any], root: Path) -> tuple[dict[str, Any], str]:
    missing = [field for field in REQUIRED_FIELDS if field not in item]
    if missing:
        raise ValueError(f"missing required field(s): {', '.join(missing)}")

    for field in ("sample_id", "dataset", "audio_path", "language", "country", "license", "rights_holder", "license_reference", "consent_record_id"):
        if not isinstance(item[field], str) or not item[field].strip():
            raise ValueError(f"{field} must be a non-empty string.")
    if item["license"] not in ALLOWED_LICENSES:
        raise ValueError(f"License {item['license']!r} is not in the approved allowlist.")
    for field in ("consent_verified", "ai_training_consent", "commercial_generation_consent"):
        if item[field] is not True:
            raise ValueError(f"{field} must be true before dataset use.")
    if item["license"] == "CC-BY-4.0" and not str(item.get("attribution", "")).strip():
        raise ValueError("CC-BY-4.0 samples require an attribution field.")
    if item["audio_type"] not in ALLOWED_AUDIO_TYPES:
        raise ValueError(f"audio_type must be one of {', '.join(sorted(ALLOWED_AUDIO_TYPES))}.")
    if not isinstance(item["cultural_metadata"], dict):
        raise ValueError("cultural_metadata must be a JSON object, including an empty object when not applicable.")
    if item["bpm"] is not None and (isinstance(item["bpm"], bool) or not isinstance(item["bpm"], int) or not 40 <= item["bpm"] <= 240):
        raise ValueError("bpm must be null or an integer from 40 to 240.")
    for field in ("genre", "instrument", "vocal_style", "key", "time_signature", "mood"):
        if item[field] is not None and not isinstance(item[field], str):
            raise ValueError(f"{field} must be a string or null when not applicable.")

    audio_path = (root / item["audio_path"]).resolve(strict=True)
    if not audio_path.is_relative_to(root) or not audio_path.is_file():
        raise ValueError("audio_path must point to a file inside data_root.")
    if audio_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported audio extension {audio_path.suffix!r}; use WAV, FLAC, OGG, or AIFF.")
    size = audio_path.stat().st_size
    if size <= 0 or size > MAX_AUDIO_FILE_BYTES:
        raise ValueError(f"Audio file size must be between 1 byte and {MAX_AUDIO_FILE_BYTES} bytes.")
    info = sf.info(audio_path)
    if info.frames <= 0 or not 8000 <= info.samplerate <= 192000 or not 1 <= info.channels <= 16:
        raise ValueError("Audio must have frames, a sample rate from 8 kHz to 192 kHz, and 1 to 16 channels.")
    signal_quality = evaluate_audio_path(audio_path)
    return {
        "sample_rate": info.samplerate,
        "channels": info.channels,
        "frames": info.frames,
        "duration_seconds": info.duration,
        "bytes": size,
        "signal_quality": signal_quality,
    }, _hash_file(audio_path)


def validate_audio_dataset(
    manifest: Path,
    data_root: Path,
    output: Path,
    validation_fraction: float = 0.1,
) -> dict[str, int]:
    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction must be between 0 and 1.")
    root = data_root.resolve(strict=True)
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    counts = {"train": 0, "validation": 0}
    if output.exists():
        raise FileExistsError(f"Validated manifest already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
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
                        if not isinstance(item, dict):
                            raise ValueError("each manifest line must be a JSON object.")
                        sample_id = item.get("sample_id")
                        if not isinstance(sample_id, str) or not sample_id.strip():
                            raise ValueError("sample_id must be a non-empty string.")
                        if sample_id in seen_ids:
                            raise ValueError(f"Duplicate sample_id {sample_id!r}.")
                        audio_info, digest = _validate_record(item, root)
                        if digest in seen_hashes:
                            raise ValueError(f"Duplicate audio content detected for sample_id {sample_id!r}.")
                        seen_ids.add(sample_id)
                        seen_hashes.add(digest)
                        split = _split(sample_id, validation_fraction)
                        target.write(json.dumps({
                            **item,
                            "split": split,
                            "audio_info": audio_info,
                            "provenance": {
                                "license": item["license"],
                                "rights_holder": item["rights_holder"],
                                "license_reference": item["license_reference"],
                                "consent_record_id": item["consent_record_id"],
                                "consent_verified": item["consent_verified"],
                                "ai_training_consent": item["ai_training_consent"],
                                "commercial_generation_consent": item["commercial_generation_consent"],
                                "attribution": item.get("attribution"),
                                "sha256": digest,
                            },
                        }, ensure_ascii=False) + "\n")
                        counts[split] += 1
                    except (KeyError, TypeError, ValueError, OSError, RuntimeError, json.JSONDecodeError) as error:
                        raise ValueError(f"{manifest}:{line_number}: {error}") from error
            if not counts["train"] or not counts["validation"]:
                raise ValueError(
                    f"Audio dataset requires both train and validation examples; got {counts['train']} train and {counts['validation']} validation."
                )
        os.replace(temporary_output, output)
    except Exception:
        if temporary_output is not None and temporary_output.exists():
            temporary_output.unlink()
        raise
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a licensed BicoX audio manifest and create audited train/validation splits.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--validation-fraction", type=float, default=0.1)
    args = parser.parse_args()
    print(json.dumps(validate_audio_dataset(args.manifest, args.data_root, args.output, args.validation_fraction), indent=2))


if __name__ == "__main__":
    main()
