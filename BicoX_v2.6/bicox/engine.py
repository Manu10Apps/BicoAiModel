"""BicoX engine: local ACE-Step 1.5 weights plus BicoX language, culture and mastering layers."""
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .culture import build_caption
from .language import normalize
from .mastering import master_file, write_raw_mix

# ACE-Step's VALID_LANGUAGES codes, excluding its "unknown" fallback.
# Kinyarwanda and Kirundi are not listed by the installed ACE-Step version.
NATIVE = frozenset(
    "ar az bg bn ca cs da de el en es fa fi fr he hi hr ht hu id is it ja ko la "
    "lt ms ne nl no pa pl pt ro ru sa sk sr sv sw ta te th tl tr uk ur vi yue zh".split()
)


def _vocal_language(language: str) -> str:
    code = language.strip().lower()
    return code if code in NATIVE else "unknown"


def _configure_cpu_generation_timeout(device: str) -> None:
    if device == "cpu":
        os.environ.setdefault("ACESTEP_GENERATION_TIMEOUT", "3600")


@dataclass
class SongRequest:
    idea: str
    lyrics: str = "[Instrumental]"
    language: str = "rw"
    style: str | None = None
    instruments: tuple = ()
    bpm: int | None = None
    key: str = ""
    duration: float = 60.0
    seed: int = 42


class BicoXEngine:
    def __init__(self, acestep_root: str, lora_dir: str | None = None, device: str = "cuda"):
        self.acestep_root = acestep_root
        self.lora_dir = lora_dir
        self.device = device
        _configure_cpu_generation_timeout(device)
        from acestep.handler import AceStepHandler
        from acestep.llm_inference import LLMHandler
        if device == "cpu":
            import torch

            class CpuBFloat16Handler(AceStepHandler):
                def _load_main_model_from_checkpoint(
                    self,
                    *,
                    model_checkpoint_path: str,
                    device: str,
                    use_flash_attention: bool,
                    compile_model: bool,
                    quantization: str | None,
                ) -> str:
                    self.dtype = torch.bfloat16
                    return super()._load_main_model_from_checkpoint(
                        model_checkpoint_path=model_checkpoint_path,
                        device=device,
                        use_flash_attention=use_flash_attention,
                        compile_model=compile_model,
                        quantization=quantization,
                    )

            self.dit = CpuBFloat16Handler()
        else:
            self.dit = AceStepHandler()
        status = self.dit.initialize_service(
            project_root=acestep_root, config_path="acestep-v15-turbo", device=device)
        if isinstance(status, tuple) and not status[-1]:
            raise RuntimeError(status[0])
        self.llm = LLMHandler()  # left unloaded: thinking is off
        if lora_dir:
            print(self.dit.load_lora(lora_dir))

    def generate(self, req: SongRequest, out_dir: str = "output") -> list[str]:
        from acestep.inference import GenerationConfig, GenerationParams, generate_music
        lyrics = normalize(req.lyrics)
        params = GenerationParams(
            caption=build_caption(req.idea, req.style, tuple(req.instruments)),
            lyrics=lyrics[:4096],
            instrumental=lyrics == "[Instrumental]",
            vocal_language=_vocal_language(req.language),
            bpm=req.bpm, keyscale=req.key, duration=req.duration, seed=req.seed,
            inference_steps=8, shift=3.0, thinking=False,
            use_cot_metas=False, use_cot_caption=False, use_cot_language=False)
        config = GenerationConfig(batch_size=1, use_random_seed=False,
                                  seeds=[req.seed], audio_format="wav32")
        result = generate_music(self.dit, self.llm, params, config, save_dir=out_dir)
        if not result.success:
            raise RuntimeError(result.error)
        outputs = []
        for audio in result.audios:
            raw = Path(audio["path"])
            raw_mix = raw.with_name(raw.stem + "_raw.wav")
            write_raw_mix(str(raw), str(raw_mix))
            final = raw.with_name(raw.stem + "_master.wav")
            master_file(str(raw), str(final))
            outputs.extend([str(raw_mix), str(final)])
            manifest = {
                **asdict(req),
                "lora": self.lora_dir,
                "device": self.device,
                "output_sample_rate": 48000,
                "output_channels": 2,
                "target_lufs": -14.0,
                "peak_ceiling_db": -1.0,
            }
            final.with_suffix(".json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return outputs
