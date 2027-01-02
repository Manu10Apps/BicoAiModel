"""Spoken Kinyarwanda. Singing is produced by the music model, not here."""
import soundfile as sf
from .language import apply_lexicon


def speak(text: str, out_path: str, model_dir: str, lexicon: dict | None = None,
          noncommercial_ok: bool = False) -> str:
    """model_dir: local copy of facebook/mms-tts-kin (CC-BY-NC: research only) or your own VITS model."""
    if "mms" in model_dir.lower() and not noncommercial_ok:
        raise ValueError("MMS weights are non-commercial. Pass noncommercial_ok=True for research.")
    import torch
    from transformers import AutoTokenizer, VitsModel
    tok = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = VitsModel.from_pretrained(model_dir, local_files_only=True)
    inputs = tok(apply_lexicon(text, lexicon or {}), return_tensors="pt")
    with torch.no_grad():
        wave = model(**inputs).waveform[0].numpy()
    sf.write(out_path, wave, model.config.sampling_rate)
    return out_path
