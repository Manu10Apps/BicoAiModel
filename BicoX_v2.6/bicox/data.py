"""Build a consent-checked dataset folder in ACE-Step's LoRA format.

Input: song.wav + song.lyrics.txt (or instrumental) + song.json with
  license, performer, consent (true), caption, and optional bpm/keyscale/timesignature.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

from .language import check_lyrics, normalize

ALLOWED = {"owned", "cc0", "cc-by-4.0", "written-permission"}


def prepare(src: str, dst: str, val_percent: int = 10, test_percent: int = 10) -> dict:
    if val_percent < 0 or test_percent < 0 or val_percent + test_percent >= 100:
        raise ValueError("Validation and test percentages must be non-negative and total below 100.")
    report = {"train": 0, "val": 0, "test": 0, "rejected": {}}
    for audio in sorted(Path(src).glob("*")):
        if audio.suffix.lower() not in {".wav", ".flac", ".mp3"}:
            continue
        try:
            meta = json.loads(audio.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report["rejected"][audio.name] = "missing or invalid .json"
            continue
        if meta.get("consent") is not True or meta.get("license") not in ALLOWED or not meta.get("performer"):
            report["rejected"][audio.name] = "consent, licence or performer missing"
            continue
        lyric_file = audio.with_suffix(".lyrics.txt")
        lyrics = normalize(lyric_file.read_text(encoding="utf-8")) if lyric_file.exists() else "[Instrumental]"
        if meta.get("language") == "rw" and check_lyrics(lyrics) and not meta.get("lyrics_reviewed"):
            report["rejected"][audio.name] = "lyrics need native-speaker review"
            continue
        # Split by performer so one voice never appears in both sets
        bucket = int(hashlib.sha256(meta["performer"].encode()).hexdigest(), 16) % 100
        if bucket < val_percent:
            split = "val"
        elif bucket < val_percent + test_percent:
            split = "test"
        else:
            split = "train"
        out = Path(dst) / split
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy2(audio, out / audio.name)
        (out / f"{audio.stem}.lyrics.txt").write_text(lyrics, encoding="utf-8")
        keep = {k: meta[k] for k in ("caption", "bpm", "keyscale", "timesignature") if k in meta}
        keep["language"] = "unknown" if meta.get("language") in {"rw", "rn"} else meta.get("language", "unknown")
        (out / f"{audio.stem}.json").write_text(json.dumps(keep), encoding="utf-8")
        report[split] += 1
    return report


if __name__ == "__main__":
    print(json.dumps(prepare(sys.argv[1], sys.argv[2]), indent=2))
