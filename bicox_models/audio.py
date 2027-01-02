from __future__ import annotations

import io
import math
import re

import numpy as np
import soundfile as sf

TOKEN_PATTERN = re.compile(r"^(TEMPO|WAIT|NOTE|DRUM|DURATION|VELOCITY)_(\d+)$")


def decode_music_tokens(tokens: list[str]) -> tuple[list[tuple[int, int, int, int, bool]], int, str]:
    bpm = 90
    key = "unspecified"
    current_tick = 0
    pending_note: tuple[int, bool] | None = None
    pending_duration: int | None = None
    notes: list[tuple[int, int, int, int, bool]] = []

    for token in tokens:
        if token == "<end_track>":
            current_tick = 0
            pending_note = None
            pending_duration = None
            continue
        if token.startswith("KEY_"):
            key = token.removeprefix("KEY_").replace("_SHARP", "#").replace("_", " ").title()
            continue
        match = TOKEN_PATTERN.match(token)
        if not match:
            continue
        kind, raw_value = match.groups()
        value = int(raw_value)
        if kind == "TEMPO":
            bpm = max(40, min(240, value))
        elif kind == "WAIT":
            current_tick += value
        elif kind in {"NOTE", "DRUM"}:
            pending_note = (value, kind == "DRUM")
            pending_duration = None
        elif kind == "DURATION" and pending_note is not None:
            pending_duration = value
        elif kind == "VELOCITY" and pending_note is not None and pending_duration is not None:
            notes.append((current_tick, pending_note[0], pending_duration, value, pending_note[1]))
            pending_note = None
            pending_duration = None
    return notes, bpm, key


def render_composer_wav(tokens: list[str], duration_seconds: int, sample_rate: int = 16000) -> bytes:
    notes, bpm, _ = decode_music_tokens(tokens)
    frame_count = duration_seconds * sample_rate
    output = np.zeros(frame_count, dtype=np.float32)
    peak = 0.0
    seconds_per_tick = 60.0 / (bpm * 480)

    for tick, pitch, duration_ticks, velocity, is_drum in notes:
        start = int(tick * seconds_per_tick * sample_rate)
        if start >= frame_count:
            continue
        note_seconds = duration_ticks * seconds_per_tick
        if is_drum:
            note_seconds = min(note_seconds, 0.22)
            frequency = 70.0 + (pitch - 35) * 5.0
        else:
            frequency = 440.0 * 2 ** ((pitch - 69) / 12)
        note_frames = min(int(note_seconds * sample_rate), frame_count - start)
        if note_frames <= 0:
            continue
        time = np.arange(note_frames, dtype=np.float32) / sample_rate
        decay = np.exp(-time * (7.0 if is_drum else 2.4))
        attack = np.minimum(1.0, time * 80.0)
        tone = np.sin(2 * math.pi * frequency * time)
        if not is_drum:
            tone += 0.28 * np.sin(2 * math.pi * frequency * 2.01 * time)
            tone += 0.12 * np.sin(2 * math.pi * frequency * 3.0 * time)
        amplitude = min(1.0, max(0.0, velocity / 127)) * (0.24 if is_drum else 0.18)
        output[start : start + note_frames] += tone * decay * attack * amplitude
        peak = max(peak, float(np.max(np.abs(output[start : start + note_frames]))))

    if peak > 0.95:
        output *= 0.95 / peak
    buffer = io.BytesIO()
    sf.write(buffer, output, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()
