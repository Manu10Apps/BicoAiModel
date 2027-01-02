from __future__ import annotations

import hashlib
import io
import re
import wave

import numpy as np

from .schemas import GenerationRequest


SAMPLE_RATE = 22050
MAX_PREVIEW_SECONDS = 48


def _add_tone(
    audio: np.ndarray,
    start: float,
    duration: float,
    frequency: float,
    amplitude: float,
    sample_rate: int,
    *,
    harmonics: tuple[tuple[int, float], ...] = ((1, 1.0),),
    decay: float = 0.0,
    pan: float = 0.5,
) -> None:
    start_sample = max(0, int(start * sample_rate))
    end_sample = min(len(audio), int((start + duration) * sample_rate))
    if end_sample <= start_sample:
        return

    times = np.arange(end_sample - start_sample, dtype=np.float64) / sample_rate
    envelope = np.ones_like(times)
    if duration > 0.015:
        attack = min(0.06, duration / 3)
        envelope *= np.minimum(times / attack, 1.0)
    if decay > 0:
        envelope *= np.exp(-times / decay)
    elif duration > 0.1:
        release_start = duration * 0.8
        envelope *= np.minimum(np.maximum((duration - times) / (duration - release_start), 0), 1)

    tone = np.zeros_like(times)
    for harmonic, weight in harmonics:
        tone += weight * np.sin(2 * np.pi * frequency * harmonic * times)

    frame = tone * envelope * amplitude
    audio[start_sample:end_sample, 0] += frame * (1.0 - pan)
    audio[start_sample:end_sample, 1] += frame * pan


def render_procedural_preview(request: GenerationRequest) -> bytes:
    """Render a short instrumental preview; this is synthesis, not model inference."""
    digest = hashlib.sha256(
        f"{request.title}|{request.prompt}|{request.genre}|{request.mood}".encode("utf-8")
    ).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
    root = 45 + digest[8] % 12
    is_minor = request.mood.lower() in {
        "reflective",
        "emotional",
        "peaceful",
        "nostalgic",
    }
    scale = np.array([0, 2, 3, 5, 7, 8, 10] if is_minor else [0, 2, 4, 5, 7, 9, 11])
    progression = (0, 5, 3, 4) if is_minor else (0, 5, 3, 4)
    beat = 60.0 / request.tempo_bpm
    duration = min(8 * 4 * beat, MAX_PREVIEW_SECONDS)
    frame_count = int(SAMPLE_RATE * duration)
    audio = np.zeros((frame_count, 2), dtype=np.float64)
    selected = {instrument.lower() for instrument in request.instruments}
    has_melody = any(
        name in instrument
        for instrument in selected
        for name in ("inanga", "guitar", "piano", "string")
    )
    has_harmony = any(
        name in instrument
        for instrument in selected
        for name in ("inanga", "guitar", "piano", "string")
    )
    has_bass = any("bass" in instrument for instrument in selected)
    has_percussion = any(
        name in instrument
        for instrument in selected
        for name in ("ingoma", "drum", "percussion")
    )

    for bar in range(8):
        bar_start = bar * 4 * beat
        degree = progression[bar % len(progression)]
        chord_notes = [
            root + int(scale[(degree + interval) % len(scale)]) + octave
            for interval, octave in ((0, 0), (2, 0), (4, 12))
        ]
        if has_harmony:
            for index, midi_note in enumerate(chord_notes):
                _add_tone(
                    audio,
                    bar_start,
                    min(4 * beat, duration - bar_start),
                    440.0 * 2 ** ((midi_note - 69) / 12),
                    0.075,
                    SAMPLE_RATE,
                    harmonics=((1, 0.85), (2, 0.15)),
                    pan=0.25 + index * 0.25,
                )

        if has_melody:
            for step in range(8):
                note_index = int(rng.choice([0, 2, 3, 4, 5, 6]))
                octave = int(rng.choice([12, 12, 24]))
                midi_note = root + int(scale[note_index]) + octave
                start = bar_start + step * beat / 2
                note_duration = min(beat * 0.42, duration - start)
                _add_tone(
                    audio,
                    start,
                    note_duration,
                    440.0 * 2 ** ((midi_note - 69) / 12),
                    0.09,
                    SAMPLE_RATE,
                    harmonics=((1, 1.0), (2, 0.18)),
                    decay=note_duration * 0.6,
                    pan=0.38 + float(rng.random()) * 0.24,
                )

        for beat_index in range(4):
            start = bar_start + beat_index * beat
            bass_note = root - 12 + int(scale[degree % len(scale)])
            if has_bass:
                _add_tone(
                    audio,
                    start,
                    min(beat * 0.68, duration - start),
                    440.0 * 2 ** ((bass_note - 69) / 12),
                    0.15,
                    SAMPLE_RATE,
                    harmonics=((1, 1.0), (2, 0.12)),
                    decay=beat * 0.33,
                )

            if has_percussion and beat_index in (0, 2):
                kick_duration = min(0.18, duration - start)
                kick_samples = int(kick_duration * SAMPLE_RATE)
                if kick_samples > 0:
                    times = np.arange(kick_samples, dtype=np.float64) / SAMPLE_RATE
                    kick = np.sin(2 * np.pi * (75 - 30 * times / kick_duration) * times)
                    kick *= np.exp(-times * 22) * 0.2
                    end_sample = min(frame_count, int(start * SAMPLE_RATE) + kick_samples)
                    audio[int(start * SAMPLE_RATE) : end_sample, :] += kick[
                        : end_sample - int(start * SAMPLE_RATE), None
                    ]

            if has_percussion and beat_index in (1, 3):
                noise_duration = min(0.08, duration - start)
                noise_samples = int(noise_duration * SAMPLE_RATE)
                if noise_samples > 0:
                    noise = rng.standard_normal(noise_samples) * np.exp(
                        -np.arange(noise_samples) / SAMPLE_RATE * 32
                    ) * 0.045
                    offset = int(start * SAMPLE_RATE)
                    end_sample = min(frame_count, offset + noise_samples)
                    audio[offset:end_sample, :] += noise[: end_sample - offset, None]

            for half in range(2) if has_percussion else ():
                hat_start = start + half * beat / 2
                hat_duration = min(0.018, duration - hat_start)
                hat_samples = int(hat_duration * SAMPLE_RATE)
                if hat_samples > 0:
                    noise = rng.standard_normal(hat_samples) * np.exp(
                        -np.arange(hat_samples) / SAMPLE_RATE * 210
                    ) * 0.018
                    offset = int(hat_start * SAMPLE_RATE)
                    end_sample = min(frame_count, offset + hat_samples)
                    audio[offset:end_sample, :] += noise[: end_sample - offset, None]

    fade_samples = min(int(0.08 * SAMPLE_RATE), frame_count // 2)
    if fade_samples:
        fade = np.linspace(0.0, 1.0, fade_samples, endpoint=False)
        audio[:fade_samples] *= fade[:, None]
        audio[-fade_samples:] *= fade[::-1, None]

    peak = float(np.max(np.abs(audio)))
    if peak == 0:
        raise RuntimeError("The procedural preview renderer produced silent audio.")
    audio = np.clip(audio / peak * 0.88, -1.0, 1.0)
    pcm = (audio * 32767).astype("<i2")

    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm.tobytes())
    return output.getvalue()


def preview_filename(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title).strip("-_").lower()
    return f"{slug or 'bicox-preview'}-procedural.wav"
