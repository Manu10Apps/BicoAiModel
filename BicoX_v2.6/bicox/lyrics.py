"""Lyrics from a language model stored on local disk."""
from .language import check_lyrics, normalize


class LocalLyricist:
    def __init__(self, model_dir: str, device: str = "cuda"):
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.tok = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
        self.model = AutoModelForCausalLM.from_pretrained(
            model_dir, local_files_only=True, torch_dtype="auto").to(device)

    def write(self, theme: str, language: str = "Kinyarwanda", attempts: int = 3):
        """Return (lyrics, warnings), keeping the draft with the fewest warnings."""
        messages = [{"role": "user", "content":
                     f"Write original song lyrics in {language} about: {theme}. "
                     "Use [Verse] and [Chorus] tags, short singable lines, numbers as words. "
                     "Output only the lyrics."}]
        inputs = self.tok.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt",
            return_dict=True).to(self.model.device)
        drafts = []
        for _ in range(attempts):
            out = self.model.generate(**inputs, max_new_tokens=600, do_sample=True,
                                      temperature=0.8, top_p=0.9)
            text = normalize(self.tok.decode(out[0][inputs["input_ids"].shape[1]:],
                                             skip_special_tokens=True))
            warnings = check_lyrics(text) if language == "Kinyarwanda" else []
            drafts.append((text, warnings))
            if not warnings:
                break
        return min(drafts, key=lambda d: len(d[1]))
