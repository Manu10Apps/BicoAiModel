from __future__ import annotations

import argparse
import json
import math
import random
from dataclasses import asdict
from pathlib import Path

import torch
import torch.nn.functional as F

from bicox_models.composer import (
    PAD_ID,
    TOKEN_TO_ID,
    BicoXComposer,
    ComposerConfig,
    example_to_ids,
)

VERSION_PRESETS = {
    "bicox-v2.6": {"d_model": 96, "num_layers": 3, "max_sequence_length": 512},
    "bicox-v4.0": {"d_model": 128, "num_layers": 4, "max_sequence_length": 768},
    "bicox-v4.1": {"d_model": 192, "num_layers": 6, "max_sequence_length": 1024},
}


def read_examples(path: Path, split: str, config: ComposerConfig) -> list[tuple[list[int], int]]:
    examples: list[tuple[list[int], int]] = []
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                if record.get("split") != split:
                    continue
                prompt = record["prompt"]
                tokens = record["tokens"]
                if not isinstance(prompt, str) or not isinstance(tokens, list) or not tokens:
                    raise ValueError("prompt and non-empty tokens are required")
                unknown = [token for token in tokens if token not in TOKEN_TO_ID]
                if unknown:
                    raise ValueError(f"unsupported music token {unknown[0]!r}")
                examples.append(example_to_ids(prompt, tokens, config.max_sequence_length))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
    return examples


def batch_examples(examples: list[tuple[list[int], int]], device: torch.device) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    max_length = max(len(sequence) for sequence, _ in examples)
    inputs = torch.full((len(examples), max_length - 1), PAD_ID, dtype=torch.long)
    labels = torch.full((len(examples), max_length - 1), -100, dtype=torch.long)
    padding_mask = torch.ones((len(examples), max_length - 1), dtype=torch.bool)
    for index, (sequence, music_start) in enumerate(examples):
        input_length = len(sequence) - 1
        inputs[index, :input_length] = torch.tensor(sequence[:-1], dtype=torch.long)
        labels[index, music_start:input_length] = torch.tensor(sequence[music_start + 1:], dtype=torch.long)
        padding_mask[index, :input_length] = False
    return inputs.to(device), labels.to(device), padding_mask.to(device)


def evaluate(model: BicoXComposer, examples: list[tuple[list[int], int]], batch_size: int, device: torch.device) -> dict[str, float]:
    model.eval()
    total_loss = 0.0
    total_tokens = 0
    with torch.inference_mode():
        for start in range(0, len(examples), batch_size):
            batch = examples[start : start + batch_size]
            inputs, labels, padding_mask = batch_examples(batch, device)
            logits = model(inputs, padding_mask)
            loss_sum = F.cross_entropy(logits.reshape(-1, logits.shape[-1]), labels.reshape(-1), ignore_index=-100, reduction="sum")
            token_count = int((labels != -100).sum().item())
            total_loss += float(loss_sum.item())
            total_tokens += token_count
    if total_tokens == 0:
        raise ValueError("Evaluation split contains no target music tokens.")
    mean_loss = total_loss / total_tokens
    return {"loss": mean_loss, "perplexity": math.exp(min(mean_loss, 80)), "tokens": float(total_tokens)}


def train(
    dataset: Path,
    checkpoint: Path,
    model_id: str,
    epochs: int = 10,
    batch_size: int = 4,
    learning_rate: float = 3e-4,
    seed: int = 42,
    device_name: str = "auto",
    d_model: int | None = None,
    num_layers: int | None = None,
    max_sequence_length: int | None = None,
) -> dict[str, object]:
    if epochs < 1 or batch_size < 1 or learning_rate <= 0:
        raise ValueError("epochs, batch_size, and learning_rate must be positive.")
    if model_id not in VERSION_PRESETS:
        raise ValueError(f"Unknown model id {model_id!r}; select one of {', '.join(VERSION_PRESETS)}.")
    if checkpoint.exists() and any(checkpoint.iterdir()):
        raise FileExistsError(f"Checkpoint output directory is not empty: {checkpoint}")

    torch.manual_seed(seed)
    random.seed(seed)
    if device_name == "auto":
        device_name = "cuda" if torch.cuda.is_available() else "cpu"
    if device_name.startswith("cuda") and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but this PyTorch installation has no CUDA device.")
    device = torch.device(device_name)

    preset = VERSION_PRESETS[model_id]
    width = d_model or preset["d_model"]
    layers = num_layers or preset["num_layers"]
    context = max_sequence_length or preset["max_sequence_length"]
    if width % 4 != 0:
        raise ValueError("d_model must be divisible by the four attention heads.")
    config = ComposerConfig(
        d_model=width,
        num_heads=4,
        num_layers=layers,
        feedforward_size=width * 4,
        max_sequence_length=context,
    )
    train_examples = read_examples(dataset, "train", config)
    validation_examples = read_examples(dataset, "validation", config)
    if not train_examples or not validation_examples:
        raise ValueError("Training requires non-empty train and validation splits.")

    model = BicoXComposer(config).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=0.01)
    history: list[dict[str, float]] = []
    for epoch in range(epochs):
        model.train()
        shuffled = train_examples.copy()
        random.Random(seed + epoch).shuffle(shuffled)
        total_loss = 0.0
        total_tokens = 0
        for start in range(0, len(shuffled), batch_size):
            inputs, labels, padding_mask = batch_examples(shuffled[start : start + batch_size], device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(inputs, padding_mask)
            loss = F.cross_entropy(logits.reshape(-1, logits.shape[-1]), labels.reshape(-1), ignore_index=-100)
            if not torch.isfinite(loss):
                raise FloatingPointError(f"Non-finite training loss at epoch {epoch + 1}.")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            token_count = int((labels != -100).sum().item())
            total_loss += float(loss.detach().item()) * token_count
            total_tokens += token_count

        validation_metrics = evaluate(model, validation_examples, batch_size, device)
        history.append({
            "epoch": float(epoch + 1),
            "train_loss": total_loss / max(total_tokens, 1),
            "validation_loss": validation_metrics["loss"],
            "validation_perplexity": validation_metrics["perplexity"],
        })
        print(json.dumps(history[-1]))

    final_validation = evaluate(model, validation_examples, batch_size, device)
    checkpoint.mkdir(parents=True, exist_ok=True)
    config.save(checkpoint / "bicox_config.json")
    torch.save(model.cpu().state_dict(), checkpoint / "model.pt")
    (checkpoint / "vocabulary.json").write_text(
        json.dumps(TOKEN_TO_ID, indent=2),
        encoding="utf-8",
    )
    result = {
        "model_id": model_id,
        "model_family": "BicoX Symbolic Music Composer",
        "checkpoint_format": "bicox-composer-v1",
        "training_data": str(dataset),
        "training_examples": len(train_examples),
        "validation_examples": len(validation_examples),
        "device": str(device),
        "config": asdict(config),
        "history": history,
        "final_validation": final_validation,
        "trained_from_scratch": True,
        "developer": "BICO MUSIC",
        "ownership_status": "pending dataset license and rights review",
    }
    (checkpoint / "training_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (checkpoint / "model_manifest.json").write_text(
        json.dumps({
            "model_id": model_id,
            "model_family": "BicoX Symbolic Music Composer",
            "checkpoint_format": "bicox-composer-v1",
            "trained_from_scratch": True,
            "training_completed": True,
        }, indent=2),
        encoding="utf-8",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a BicoX symbolic music-composition model from scratch.")
    parser.add_argument("--dataset", type=Path, required=True, help="Rights-validated prepared JSONL dataset.")
    parser.add_argument("--checkpoint", type=Path, required=True, help="Private output checkpoint directory.")
    parser.add_argument("--model-id", choices=VERSION_PRESETS, default="bicox-v4.1")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--d-model", type=int)
    parser.add_argument("--layers", type=int)
    parser.add_argument("--context", type=int)
    args = parser.parse_args()
    result = train(
        args.dataset,
        args.checkpoint,
        args.model_id,
        args.epochs,
        args.batch_size,
        args.learning_rate,
        args.seed,
        args.device,
        args.d_model,
        args.layers,
        args.context,
    )
    print(json.dumps(result["final_validation"], indent=2))


if __name__ == "__main__":
    main()
