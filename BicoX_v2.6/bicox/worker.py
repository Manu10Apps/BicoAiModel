import argparse
import json
from pathlib import Path

from .engine import BicoXEngine, SongRequest


def main():
    parser = argparse.ArgumentParser(description="Run one BicoX generation request.")
    parser.add_argument("--acestep-root", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--request-file", required=True)
    parser.add_argument("--result-file", required=True)
    parser.add_argument("--lora")
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()

    values = json.loads(Path(args.request_file).read_text(encoding="utf-8"))
    values["instruments"] = tuple(values.get("instruments", ()))
    request = SongRequest(**values)
    engine = BicoXEngine(args.acestep_root, args.lora, args.device)
    files = engine.generate(request, args.out_dir)
    Path(args.result_file).write_text(
        json.dumps({"files": files}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
