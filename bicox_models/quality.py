from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import soundfile as sf


def _evaluate_source(source: sf.SoundFile) -> dict[str, object]:
    peak = 0.0
    square_sum = 0.0
    sample_count = 0
    clipped_samples = 0
    silent_frames = 0
    frame_count = 0
    finite = True

    sample_rate = source.samplerate
    channels = source.channels
    frames_expected = source.frames
    if frames_expected <= 0 or sample_rate <= 0 or channels <= 0:
        raise ValueError("Audio header has invalid dimensions.")
    for block in source.blocks(blocksize=65536, dtype="float32", always_2d=True):
        if not block.size:
            continue
        finite = finite and bool(np.isfinite(block).all())
        absolute = np.abs(block)
        peak = max(peak, float(absolute.max(initial=0.0)))
        clipped_samples += int(np.count_nonzero(absolute >= 0.999))
        square_sum += float(np.square(block, dtype=np.float64).sum())
        sample_count += int(block.size)
        frame_power = np.mean(np.square(block, dtype=np.float64), axis=1)
        silent_frames += int(np.count_nonzero(frame_power <= 1e-8))
        frame_count += int(block.shape[0])

    if sample_count == 0 or frame_count != frames_expected:
        raise ValueError("Audio decoding did not return the number of frames in its header.")
    if not finite:
        raise ValueError("Audio contains non-finite samples.")
    rms = float(np.sqrt(square_sum / sample_count))
    clipping_fraction = clipped_samples / sample_count
    silence_fraction = silent_frames / frame_count
    warnings: list[str] = []
    if clipping_fraction > 0:
        warnings.append("Audio contains samples at or above the clipping threshold.")
    if silence_fraction >= 0.95:
        warnings.append("Audio is at least 95% silent.")
    if rms < 1e-5:
        warnings.append("Audio level is extremely low.")

    return {
        "sample_rate": sample_rate,
        "channels": channels,
        "frames": frames_expected,
        "duration_seconds": frames_expected / sample_rate,
        "peak": peak,
        "rms": rms,
        "clipping_fraction": clipping_fraction,
        "silence_fraction": silence_fraction,
        "finite_samples": finite,
        "warnings": warnings,
        "scope": "signal integrity only; no pronunciation, musicality, or copyright analysis",
    }


def evaluate_audio_bytes(audio: bytes) -> dict[str, object]:
    """Measure basic signal integrity; this does not evaluate musical or linguistic quality."""
    if not audio:
        raise ValueError("Audio payload is empty.")
    with sf.SoundFile(io.BytesIO(audio)) as source:
        return _evaluate_source(source)


def evaluate_audio_path(path: Path) -> dict[str, object]:
    with sf.SoundFile(path) as source:
        return _evaluate_source(source)
