"""Analyse MIDI files and render them locally with FluidSynth and a SoundFont."""
import shutil
import subprocess
from pathlib import Path

import mido


def analyse(path: str) -> dict[str, object]:
    midi = mido.MidiFile(path)
    tempos: list[float] = []
    signatures: list[str] = []
    tracks: list[dict[str, object]] = []
    for index, track in enumerate(midi.tracks):
        notes: list[tuple[int, int]] = []
        programs: set[int] = set()
        for message in track:
            if message.type == "set_tempo":
                tempos.append(round(mido.tempo2bpm(message.tempo), 2))
            elif message.type == "time_signature":
                signatures.append(f"{message.numerator}/{message.denominator}")
            elif message.type == "program_change":
                programs.add(message.program)
            elif message.type == "note_on" and message.velocity > 0:
                notes.append((message.note, message.velocity))
        tracks.append({
            "name": track.name or f"track {index}",
            "notes": len(notes),
            "programs": sorted(programs),
            "range": [min(note for note, _ in notes), max(note for note, _ in notes)] if notes else None,
            "mean_velocity": round(sum(velocity for _, velocity in notes) / len(notes)) if notes else None,
        })
    return {
        "seconds": round(midi.length, 2) if midi.type != 2 else None,
        "bpm": tempos or [120.0],
        "time_signatures": signatures or ["4/4"],
        "tracks": tracks,
    }


def render(midi_path: str, soundfont: str, out_wav: str) -> str:
    """Render a MIDI performance to a 48 kHz WAV using a local FluidSynth install."""
    source, bank, destination = Path(midi_path).resolve(), Path(soundfont).resolve(), Path(out_wav).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"MIDI file not found: {source}")
    if not bank.is_file():
        raise FileNotFoundError(f"SoundFont file not found: {bank}")
    if destination.suffix.lower() != ".wav":
        raise ValueError("MIDI renders must use a WAV output path.")
    if destination in {source, bank}:
        raise ValueError("Render output must not overwrite the MIDI or SoundFont source.")
    executable = shutil.which("fluidsynth")
    if executable is None:
        raise FileNotFoundError("FluidSynth is required to render MIDI. Install it and provide a local SoundFont.")
    try:
        subprocess.run(
            [executable, "-ni", "-F", str(destination), "-r", "48000", str(bank), str(source)],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or exc.stdout.strip() or str(exc)
        raise RuntimeError(f"FluidSynth could not render the MIDI file: {detail}") from exc
    return str(destination)
