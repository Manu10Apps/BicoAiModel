"""Kinyarwanda text handling. Rules are a starting point: have native speakers review them."""
import re
import unicodedata

VOWELS = "aeiou"
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
_TAG = re.compile(r"^\s*\[[^\]]*\]\s*$")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")
    return re.sub(r"[ \t]+", " ", text).strip()


def syllables(word: str) -> list[str]:
    """Split into open syllables: 'n'umwana' -> nu, mwa, na."""
    w = normalize(word).lower().replace("'", "")
    return re.findall(rf"[^{VOWELS}]*[{VOWELS}]|[^{VOWELS}]+$", w)


def check_lyrics(lyrics: str) -> list[str]:
    """Return warnings for a human reviewer. Section tags are skipped."""
    issues = []
    for n, line in enumerate(normalize(lyrics).splitlines(), 1):
        if _TAG.match(line):
            continue
        if re.search(r"\d", line):
            issues.append(f"line {n}: write numbers as Kinyarwanda words")
        for word in _WORD.findall(line):
            low = word.lower()
            if set(low) & set("qx") or low[-1] not in VOWELS:
                issues.append(f"line {n}: '{word}' looks foreign or misspelled")
    return issues


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    """Respell words using a reviewed lexicon (for names and loanwords)."""
    return _WORD.sub(lambda m: lexicon.get(m.group(0).lower(), m.group(0)), normalize(text))
