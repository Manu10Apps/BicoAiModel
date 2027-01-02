"""Offline BicoX studio tools: mix, master, MIDI, render, and project analysis."""
import argparse
import json


def main() -> None:
    parser = argparse.ArgumentParser(prog="bicox.studio")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, arguments in {
        "mix": ("stems", "out"),
        "master": ("src", "out"),
        "midi": ("file",),
        "render": ("file", "soundfont", "out"),
        "project": ("file",),
    }.items():
        command = subparsers.add_parser(name)
        for argument in arguments:
            command.add_argument(argument)
        if name == "mix":
            command.add_argument("--settings")
        if name in {"mix", "master"}:
            command.add_argument("--lufs", type=float, default=-14.0)

    args = parser.parse_args()
    if args.command == "mix":
        from .mixer import mix

        result = mix(args.stems, args.out, args.settings, args.lufs)
    elif args.command == "master":
        from .mixer import master_file

        result = master_file(args.src, args.out, args.lufs)
    elif args.command == "midi":
        from .midi import analyse

        result = analyse(args.file)
    elif args.command == "render":
        from .midi import render

        result = render(args.file, args.soundfont, args.out)
    else:
        from .projects import analyse

        result = analyse(args.file)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
