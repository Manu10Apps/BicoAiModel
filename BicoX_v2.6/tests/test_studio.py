import gzip
import plistlib
import zipfile

import mido
import numpy as np
import pytest
import soundfile as sf

from bicox.midi import analyse as analyse_midi
from bicox.mixer import load, master_file, mix
from bicox.projects import analyse as analyse_project


def _make_stem(path, frequency=440, sample_rate=44100):
    time = np.arange(sample_rate * 2) / sample_rate
    sf.write(path, 0.1 * np.sin(2 * np.pi * frequency * time), sample_rate)


def test_mix_and_master_write_48k_stereo_wav_without_overwriting_sources(tmp_path):
    stems = tmp_path / "stems"
    stems.mkdir()
    vocal = stems / "vocal.wav"
    bass = stems / "bass.wav"
    _make_stem(vocal, 440)
    _make_stem(bass, 80)
    settings = tmp_path / "mix.json"
    settings.write_text('{"vocal.wav": {"gain_db": -1.5, "pan": -0.2}}', encoding="utf-8")
    output = tmp_path / "mix.wav"

    report = mix(str(stems), str(output), str(settings))

    assert report["bass.wav"]["role"] == "bass"
    assert report["vocal.wav"]["pan"] == -0.2
    assert sf.info(output).samplerate == 48000
    assert sf.info(output).channels == 2
    assert sf.info(output).subtype == "PCM_24"
    assert vocal.exists() and bass.exists()

    mastered = tmp_path / "mastered.wav"
    master_file(str(vocal), str(mastered))
    assert sf.info(mastered).samplerate == 48000
    assert sf.info(mastered).channels == 2
    assert vocal.exists()


def test_mix_rejects_bad_settings_and_prevents_overwrite(tmp_path):
    stems = tmp_path / "stems"
    stems.mkdir()
    stem = stems / "vocal.wav"
    _make_stem(stem)
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"vocal.wav": {"pan": 2}}', encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid gain_db or pan"):
        mix(str(stems), str(tmp_path / "mix.wav"), str(invalid))
    with pytest.raises(ValueError, match="must not overwrite"):
        master_file(str(stem), str(stem))
    with pytest.raises(ValueError, match="WAV"):
        mix(str(stems), str(tmp_path / "mix.mp3"))
    with pytest.raises(ValueError, match="input stem"):
        mix(str(stems), str(stem))


def test_mp3_input_decodes_when_local_libsndfile_has_encoder(tmp_path):
    if not sf.check_format("MP3"):
        pytest.skip("Local libsndfile build cannot write an MP3 test fixture.")
    source = tmp_path / "reference.mp3"
    signal = np.sin(2 * np.pi * 440 * np.arange(48000) / 48000) * 0.1
    sf.write(source, signal, 48000, format="MP3")

    decoded = load(source)

    assert decoded.shape[1] == 2
    assert decoded.shape[0] > 0


def test_midi_analysis_reports_tempo_and_notes(tmp_path):
    midi = mido.MidiFile()
    track = midi.add_track("lead")
    track.extend([
        mido.MetaMessage("set_tempo", tempo=600000),
        mido.Message("note_on", note=60, velocity=90),
        mido.Message("note_off", note=60, time=480),
    ])
    source = tmp_path / "song.mid"
    midi.save(source)

    info = analyse_midi(str(source))

    assert info["bpm"] == [100.0]
    assert info["tracks"][0]["notes"] == 1
    assert info["tracks"][0]["range"] == [60, 60]


def test_logic_project_metadata_is_read_only(tmp_path):
    project = tmp_path / "song.logicx"
    metadata = project / "Alternatives" / "000" / "MetaData.plist"
    metadata.parent.mkdir(parents=True)
    metadata.write_bytes(plistlib.dumps({"BeatsPerMinute": 96.0}))
    audio = project / "Media" / "vocal.wav"
    audio.parent.mkdir()
    audio.write_bytes(b"placeholder")

    result = analyse_project(str(project))

    assert result["BeatsPerMinute"] == 96.0
    assert result["audio_files"] == ["vocal.wav"]
    assert "only" in result["read"]
    assert audio.read_bytes() == b"placeholder"


def test_ableton_reaper_and_dawproject_summaries(tmp_path):
    ableton_xml = (
        b'<Ableton><LiveSet><Tempo><Manual Value="123.0"/></Tempo><Tracks>'
        b'<MidiTrack><Name><EffectiveName Value="Keys"/></Name></MidiTrack>'
        b'</Tracks></LiveSet></Ableton>'
    )
    ableton = tmp_path / "song.als"
    ableton.write_bytes(gzip.compress(ableton_xml))
    assert analyse_project(str(ableton))["tracks"][0]["name"] == "Keys"
    assert analyse_project(str(ableton))["bpm"] == 123.0

    reaper = tmp_path / "song.rpp"
    reaper.write_text(
        '<REAPER_PROJECT\n TEMPO 110 4 4\n <TRACK {x}\n  NAME "Drums"\n >\n>',
        encoding="utf-8",
    )
    assert analyse_project(str(reaper))["tracks"] == ["Drums"]

    dawproject = tmp_path / "song.dawproject"
    with zipfile.ZipFile(dawproject, "w") as archive:
        archive.writestr(
            "project.xml",
            '<Project><Transport><Tempo value="90"/></Transport>'
            '<Structure><Track name="Bass"/></Structure></Project>',
        )
    result = analyse_project(str(dawproject))
    assert result["bpm"] == 90.0
    assert result["tracks"] == ["Bass"]


def test_project_reader_rejects_unsupported_and_missing_inputs(tmp_path):
    with pytest.raises(ValueError, match="Unsupported project type"):
        analyse_project(str(tmp_path / "song.flp"))
    with pytest.raises(FileNotFoundError, match="Project not found"):
        analyse_project(str(tmp_path / "missing.rpp"))
    broken = tmp_path / "broken.dawproject"
    broken.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="DAWproject archive"):
        analyse_project(str(broken))
