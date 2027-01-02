"""Read-only metadata summaries for supported recording-software projects."""
import gzip
import plistlib
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

MAX_PROJECT_BYTES = 64_000_000
AUDIO = {".wav", ".aif", ".aiff", ".mp3", ".caf", ".flac"}


def _logic(path: Path) -> dict[str, object]:
    metadata_files = sorted(path.glob("Alternatives/*/MetaData.plist"))
    if not metadata_files:
        raise ValueError("No Alternatives/*/MetaData.plist found in this Logic Pro project.")
    metadata_path = metadata_files[0]
    if metadata_path.stat().st_size > MAX_PROJECT_BYTES:
        raise ValueError("Logic Pro metadata file exceeds the read limit.")
    metadata = plistlib.loads(metadata_path.read_bytes())
    keys = (
        "BeatsPerMinute",
        "SongKey",
        "SongGenderKey",
        "SongSignatureNumerator",
        "SongSignatureDenominator",
        "SampleRate",
        "NumberOfTracks",
    )
    return {
        "software": "Logic Pro",
        **{key: metadata.get(key) for key in keys},
        "audio_files": sorted(
            file.name for file in path.rglob("*")
            if file.is_file() and file.suffix.lower() in AUDIO
        ),
        "read": "Project metadata and referenced audio filenames only.",
    }


def _xml_root(data: bytes, software: str) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"Could not parse {software} project XML: {exc}") from exc


def _ableton(path: Path) -> dict[str, object]:
    if path.stat().st_size > MAX_PROJECT_BYTES:
        raise ValueError("Ableton project exceeds the compressed file read limit.")
    try:
        with gzip.open(path, "rb") as project:
            data = project.read(MAX_PROJECT_BYTES + 1)
    except (OSError, EOFError) as exc:
        raise ValueError(f"Could not read Ableton project: {exc}") from exc
    if len(data) > MAX_PROJECT_BYTES:
        raise ValueError("Ableton project exceeds the decompressed XML read limit.")
    root = _xml_root(data, "Ableton")
    tempo_node = root.find(".//Tempo/Manual")
    tracks = []
    for track in root.findall(".//Tracks/*"):
        name_node = track.find("./Name/EffectiveName")
        tracks.append({
            "type": track.tag,
            "name": name_node.get("Value", "") if name_node is not None else "",
        })
    return {
        "software": "Ableton Live",
        "bpm": float(tempo_node.get("Value")) if tempo_node is not None and tempo_node.get("Value") else None,
        "tracks": tracks,
        "read": "Tempo and track names/types only.",
    }


def _reaper(path: Path) -> dict[str, object]:
    if path.stat().st_size > MAX_PROJECT_BYTES:
        raise ValueError("REAPER project exceeds the read limit.")
    text = path.read_text(encoding="utf-8", errors="replace")
    tempo = re.search(r"^\s*TEMPO ([\d.]+)", text, re.M)
    names = re.findall(r'<TRACK[^\n]*\n\s*NAME (?:"([^"]*)"|(\S+))', text)
    return {
        "software": "REAPER",
        "bpm": float(tempo.group(1)) if tempo else None,
        "tracks": [quoted or unquoted for quoted, unquoted in names],
        "read": "Tempo and track names only.",
    }


def _dawproject(path: Path) -> dict[str, object]:
    if path.stat().st_size > MAX_PROJECT_BYTES:
        raise ValueError("DAWproject archive exceeds the read limit.")
    try:
        with zipfile.ZipFile(path) as archive:
            try:
                info = archive.getinfo("project.xml")
            except KeyError as exc:
                raise ValueError("DAWproject archive does not contain project.xml.") from exc
            if info.file_size > MAX_PROJECT_BYTES or info.compress_size > MAX_PROJECT_BYTES:
                raise ValueError("DAWproject XML exceeds the read limit.")
            data = archive.read(info)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Could not read DAWproject archive: {exc}") from exc
    root = _xml_root(data, "DAWproject")
    tempo_node = root.find(".//Transport/Tempo")
    return {
        "software": "DAWproject",
        "bpm": float(tempo_node.get("value")) if tempo_node is not None and tempo_node.get("value") else None,
        "tracks": [track.get("name") for track in root.findall(".//Structure//Track")],
        "read": "Tempo and track names only.",
    }


READERS = {
    ".logicx": _logic,
    ".als": _ableton,
    ".rpp": _reaper,
    ".dawproject": _dawproject,
}


def analyse(project_path: str) -> dict[str, object]:
    """Read supported project metadata without modifying the project."""
    path = Path(project_path)
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise ValueError("Unsupported project type. Export its audio stems (WAV/FLAC/AIFF/MP3) and MIDI instead.")
    if not path.exists():
        raise FileNotFoundError(f"Project not found: {path}")
    if path.suffix.lower() == ".logicx":
        if not path.is_dir():
            raise ValueError("A Logic Pro .logicx project must be provided as its package directory.")
    elif not path.is_file():
        raise ValueError(f"Expected a project file: {path}")
    return reader(path)
