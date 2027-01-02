"""Offline stem mixing and mastering for common audio formats."""
import json
import math
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfilt

from .mastering import master

SR = 48000
AUDIO = {".wav", ".flac", ".aif", ".aiff", ".mp3"}
ROLES = {
    "vocal": (("vocal", "vox", "voice"), -16.0, 80),
    "drums": (("drum", "kick", "snare", "perc", "ingoma", "djembe"), -18.0, 30),
    "bass": (("bass", "808"), -19.0, 30),
    "other": ((), -21.0, 100),
}


def load(path: str | Path) -> np.ndarray:
    """Decode an audio file to 48 kHz stereo float audio."""
    source = Path(path)
    if source.suffix.lower() not in AUDIO:
        raise ValueError(f"Unsupported audio format: {source.suffix or '(no extension)'}")
    try:
        audio, sample_rate = sf.read(str(source), always_2d=True, dtype="float64")
    except sf.LibsndfileError as exc:
        raise ValueError(f"Could not decode audio file {source}: {exc}") from exc
    if sample_rate <= 0 or audio.shape[0] == 0:
        raise ValueError(f"Audio file has no samples or an invalid sample rate: {source}")
    if audio.shape[1] > 2:
        raise ValueError(f"Audio must be mono or stereo: {source}")
    if sample_rate != SR:
        divisor = math.gcd(sample_rate, SR)
        audio = resample_poly(audio, SR // divisor, sample_rate // divisor, axis=0)
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    return audio


def role_of(name: str) -> str:
    low = name.lower()
    return next(
        (role for role, (hints, _, _) in ROLES.items() if any(hint in low for hint in hints)),
        "other",
    )


def _wav_destination(src: str | Path, dst: str | Path) -> Path:
    source, destination = Path(src).resolve(), Path(dst).resolve()
    if destination.suffix.lower() != ".wav":
        raise ValueError("Studio mix and master outputs must be WAV files.")
    if source == destination:
        raise ValueError("Output must not overwrite the source audio.")
    return destination


def _validate_target_lufs(target_lufs: float) -> None:
    if not isinstance(target_lufs, (int, float)) or not math.isfinite(target_lufs):
        raise ValueError("Target loudness must be a finite number.")


def master_file(src: str, dst: str, target_lufs: float = -14.0) -> str:
    """Master an audio source without modifying it; output is 48 kHz stereo WAV."""
    _validate_target_lufs(target_lufs)
    destination = _wav_destination(src, dst)
    audio = load(src)
    mastered = master(audio, SR, target_lufs=target_lufs)
    sf.write(str(destination), mastered, SR, subtype="PCM_24", format="WAV")
    return str(destination)


def mix(
    stem_dir: str,
    out: str,
    settings: str | None = None,
    target_lufs: float = -14.0,
) -> dict[str, dict[str, str | float]]:
    """Mix stems with editable per-file gain and pan settings, then master to WAV.

    Settings JSON maps filenames to ``{"gain_db": float, "pan": float}``.
    Pan ranges from -1 (left) to 1 (right).
    """
    stem_root = Path(stem_dir)
    if not stem_root.is_dir():
        raise ValueError(f"Stem folder does not exist: {stem_root}")
    destination = _wav_destination(stem_root, out)
    _validate_target_lufs(target_lufs)
    options: dict[str, dict[str, float]] = {}
    if settings:
        decoded = json.loads(Path(settings).read_text(encoding="utf-8"))
        if not isinstance(decoded, dict):
            raise ValueError("Mix settings must be a JSON object keyed by stem filename.")
        for filename, values in decoded.items():
            if not isinstance(filename, str) or not isinstance(values, dict):
                raise ValueError("Each mix setting must map a filename to an object.")
            if set(values) - {"gain_db", "pan"}:
                raise ValueError(f"Unknown mix setting for {filename}.")
            gain_db = values.get("gain_db", 0.0)
            pan = values.get("pan", 0.0)
            if (
                not isinstance(gain_db, (int, float))
                or not math.isfinite(gain_db)
                or not -60.0 <= gain_db <= 24.0
                or not isinstance(pan, (int, float))
                or not math.isfinite(pan)
                or not -1.0 <= pan <= 1.0
            ):
                raise ValueError(f"Invalid gain_db or pan value for {filename}.")
            options[filename] = {"gain_db": float(gain_db), "pan": float(pan)}

    files = sorted(
        path for path in stem_root.iterdir()
        if path.is_file() and path.suffix.lower() in AUDIO
    )
    if not files:
        raise ValueError(f"No supported audio stems found in {stem_root}.")
    if destination in {path.resolve() for path in files}:
        raise ValueError("Mix output must not overwrite an input stem.")
    unknown_settings = set(options) - {path.name for path in files}
    if unknown_settings:
        raise ValueError(f"Mix settings refer to unknown stems: {', '.join(sorted(unknown_settings))}")

    meter = pyln.Meter(SR)
    tracks: list[np.ndarray] = []
    report: dict[str, dict[str, str | float]] = {}
    for path in files:
        audio = load(path)
        if len(audio) < SR * 0.4:
            raise ValueError(f"Stem is too short for loudness-based mixing: {path.name}")
        role = role_of(path.stem)
        _, target_level, cutoff = ROLES[role]
        audio = sosfilt(butter(2, cutoff, "highpass", fs=SR, output="sos"), audio, axis=0)
        loudness = meter.integrated_loudness(audio)
        if not np.isfinite(loudness):
            report[path.name] = {"status": "skipped: silent stem"}
            continue

        setting = options.get(path.name, {})
        gain_db = target_level - loudness + setting.get("gain_db", 0.0)
        angle = (setting.get("pan", 0.0) + 1.0) * np.pi / 4.0
        pan_gain = np.sqrt(2.0) * np.array([np.cos(angle), np.sin(angle)])
        audio = audio * (10.0 ** (gain_db / 20.0)) * pan_gain
        tracks.append(audio)
        report[path.name] = {
            "role": role,
            "gain_db": round(float(gain_db), 1),
            "pan": setting.get("pan", 0.0),
        }

    if not tracks:
        raise ValueError("All audio stems are silent; nothing to mix.")
    bus = np.zeros((max(len(track) for track in tracks), 2), dtype=np.float64)
    for track in tracks:
        bus[:len(track)] += track
    mastered = master(bus, SR, target_lufs=target_lufs)
    sf.write(str(destination), mastered, SR, subtype="PCM_24", format="WAV")
    return report
