import argparse
import os
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="bicox", description="BicoX v.2.6")
    p.add_argument("idea")
    p.add_argument("--acestep-root", required=True)
    p.add_argument("--lyrics-file")
    p.add_argument("--lyrics-model", help="local model folder; writes lyrics if no file is given")
    p.add_argument("--language", default="rw", help="language code, e.g. rw rn sw en es hi ja")
    p.add_argument("--style")
    p.add_argument("--instruments", nargs="*", default=[])
    p.add_argument("--bpm", type=int)
    p.add_argument("--duration", type=float, default=60)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--lora")
    p.add_argument("--device", default="cuda")
    a = p.parse_args(argv)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")  # download weights first (see README)

    from .engine import BicoXEngine, SongRequest
    lyrics = "[Instrumental]"
    if a.lyrics_file:
        lyrics = Path(a.lyrics_file).read_text(encoding="utf-8")
    elif a.lyrics_model:
        from .lyrics import LocalLyricist
        names = {"rw": "Kinyarwanda", "rn": "Kirundi", "sw": "Swahili", "en": "English", "fr": "French"}
        lyrics, warnings = LocalLyricist(a.lyrics_model, a.device).write(
            a.idea, names.get(a.language, a.language))
        print(lyrics, *warnings, sep="\n")
    req = SongRequest(a.idea, lyrics, a.language, a.style, tuple(a.instruments),
                      a.bpm, "", a.duration, a.seed)
    print(*BicoXEngine(a.acestep_root, a.lora, a.device).generate(req), sep="\n")


if __name__ == "__main__":
    main()
