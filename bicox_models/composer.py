from __future__ import annotations

from dataclasses import asdict, dataclass

import torch
from torch import Tensor, nn

SPECIAL_TOKENS = ("<pad>", "<bos>", "<eos>", "<text>", "<music>", "<end_track>")
MAX_PROMPT_BYTES = 512
VOCABULARY = list(SPECIAL_TOKENS)
VOCABULARY.extend(f"<text_byte_{value:02x}>" for value in range(256))
VOCABULARY.extend(f"TEMPO_{value}" for value in range(40, 241))
VOCABULARY.extend(f"METER_{numerator}_{denominator}" for numerator, denominator in ((2, 4), (3, 4), (4, 4), (6, 8), (9, 8), (12, 8)))
VOCABULARY.extend(f"KEY_{note}_{mode}" for note in ("C", "C_SHARP", "D", "D_SHARP", "E", "F", "F_SHARP", "G", "G_SHARP", "A", "A_SHARP", "B") for mode in ("MAJOR", "MINOR"))
VOCABULARY.extend(f"TRACK_{value}" for value in range(16))
VOCABULARY.extend(f"PROGRAM_{value}" for value in range(128))
VOCABULARY.extend(f"WAIT_{value}" for value in range(0, 961, 30))
VOCABULARY.extend(f"NOTE_{value}" for value in range(128))
VOCABULARY.extend(f"DRUM_{value}" for value in range(35, 82))
VOCABULARY.extend(f"DURATION_{value}" for value in range(30, 961, 30))
VOCABULARY.extend(f"VELOCITY_{value}" for value in range(8, 128, 8))
TOKEN_TO_ID = {token: index for index, token in enumerate(VOCABULARY)}
PAD_ID = TOKEN_TO_ID["<pad>"]
BOS_ID = TOKEN_TO_ID["<bos>"]
EOS_ID = TOKEN_TO_ID["<eos>"]
TEXT_ID = TOKEN_TO_ID["<text>"]
MUSIC_ID = TOKEN_TO_ID["<music>"]
END_TRACK_ID = TOKEN_TO_ID["<end_track>"]


@dataclass(frozen=True)
class ComposerConfig:
    vocab_size: int = len(VOCABULARY)
    d_model: int = 128
    num_heads: int = 4
    num_layers: int = 4
    feedforward_size: int = 512
    dropout: float = 0.1
    max_sequence_length: int = 768

    def save(self, path) -> None:
        import json
        from pathlib import Path

        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path) -> "ComposerConfig":
        import json
        from pathlib import Path

        values = json.loads(Path(path).read_text(encoding="utf-8"))
        config = cls(**values)
        if config.vocab_size != len(VOCABULARY):
            raise ValueError("Checkpoint vocabulary size does not match this BicoX composer version.")
        return config


class BicoXComposer(nn.Module):
    """Causal music-event transformer conditioned on UTF-8 prompt bytes."""

    def __init__(self, config: ComposerConfig):
        super().__init__()
        if config.vocab_size != len(VOCABULARY):
            raise ValueError("vocab_size must match the fixed BicoX music vocabulary.")
        self.config = config
        self.token_embedding = nn.Embedding(config.vocab_size, config.d_model, padding_idx=PAD_ID)
        self.position_embedding = nn.Embedding(config.max_sequence_length, config.d_model)
        layer = nn.TransformerEncoderLayer(
            d_model=config.d_model,
            nhead=config.num_heads,
            dim_feedforward=config.feedforward_size,
            dropout=config.dropout,
            batch_first=True,
            norm_first=True,
            activation="gelu",
        )
        self.transformer = nn.TransformerEncoder(layer, num_layers=config.num_layers, enable_nested_tensor=False)
        self.final_norm = nn.LayerNorm(config.d_model)
        self.lm_head = nn.Linear(config.d_model, config.vocab_size, bias=False)
        self.lm_head.weight = self.token_embedding.weight

    def forward(self, input_ids: Tensor, padding_mask: Tensor | None = None) -> Tensor:
        sequence_length = input_ids.shape[1]
        if sequence_length > self.config.max_sequence_length:
            raise ValueError(f"Sequence length {sequence_length} exceeds configured context {self.config.max_sequence_length}.")
        positions = torch.arange(sequence_length, device=input_ids.device).unsqueeze(0)
        hidden = self.token_embedding(input_ids) + self.position_embedding(positions)
        causal_mask = torch.triu(
            torch.ones(sequence_length, sequence_length, dtype=torch.bool, device=input_ids.device),
            diagonal=1,
        )
        hidden = self.transformer(hidden, mask=causal_mask, src_key_padding_mask=padding_mask)
        return self.lm_head(self.final_norm(hidden))

    @staticmethod
    def encode_prompt(prompt: str, max_bytes: int = MAX_PROMPT_BYTES) -> list[int]:
        byte_ids = [TOKEN_TO_ID[f"<text_byte_{value:02x}>"] for value in prompt.encode("utf-8")[:max_bytes]]
        return [BOS_ID, TEXT_ID, *byte_ids, MUSIC_ID]

    @torch.inference_mode()
    def generate(
        self,
        prompt: str,
        max_new_tokens: int = 384,
        temperature: float = 0.9,
        top_k: int = 32,
        generator: torch.Generator | None = None,
    ) -> list[str]:
        if max_new_tokens < 1 or not 0 < temperature <= 2:
            raise ValueError("max_new_tokens and temperature are outside supported ranges.")
        device = self.token_embedding.weight.device
        prompt_limit = max(1, self.config.max_sequence_length // 2)
        input_ids = torch.tensor([self.encode_prompt(prompt, max_bytes=min(MAX_PROMPT_BYTES, prompt_limit))], dtype=torch.long, device=device)
        self.eval()
        generated: list[str] = []
        for _ in range(min(max_new_tokens, self.config.max_sequence_length - input_ids.shape[1])):
            logits = self(input_ids)[0, -1].float() / temperature
            if top_k > 0:
                values, _ = torch.topk(logits, min(top_k, logits.numel()))
                logits[logits < values[-1]] = -torch.inf
            logits[[PAD_ID, BOS_ID, TEXT_ID, MUSIC_ID, *range(TOKEN_TO_ID["<text_byte_00>"], TOKEN_TO_ID["<text_byte_ff>"] + 1)]] = -torch.inf
            next_id = int(torch.multinomial(torch.softmax(logits, dim=-1), num_samples=1, generator=generator).item())
            if next_id == EOS_ID:
                break
            token = VOCABULARY[next_id]
            if token.startswith("<") and token != "<end_track>":
                break
            generated.append(token)
            input_ids = torch.cat((input_ids, torch.tensor([[next_id]], device=device)), dim=1)
        return generated


def example_to_ids(prompt: str, music_tokens: list[str], max_sequence_length: int) -> tuple[list[int], int]:
    """Return training sequence and the target index where music loss begins."""
    prompt_ids = BicoXComposer.encode_prompt(prompt, max_bytes=min(MAX_PROMPT_BYTES, max_sequence_length // 2))
    available_music = max_sequence_length - len(prompt_ids) - 1
    if available_music < 2:
        raise ValueError("Configured sequence length is too small to include prompt and music targets.")
    music_ids = [TOKEN_TO_ID[token] for token in music_tokens[: available_music - 1]]
    sequence = [*prompt_ids, *music_ids, EOS_ID]
    return sequence, len(prompt_ids) - 1
