"""Turns cultural names into sound descriptions the base model can read.
Descriptions are approximate; musicians should review them, and authentic timbre needs LoRA training."""

INSTRUMENTS = {
    "inanga": "plucked East African trough zither",
    "umuduri": "struck musical bow with gourd resonator",
    "iningiri": "one-string bowed fiddle",
    "ikembe": "thumb piano lamellophone",
    "ingoma": "interlocking ensemble of large hand-made drums played with sticks",
    "amakondera": "interlocking ensemble of side-blown horns",
    "umwirongi": "end-blown flute",
    "amayugi": "dancers' ankle bells",
    "kora": "West African 21-string harp lute",
    "balafon": "wooden xylophone with buzzing gourds",
    "mbira": "Shona metal-keyed thumb piano",
    "djembe": "djembe hand drum",
    "talking_drum": "pitch-bending talking drum",
    "nyatiti": "Luo eight-string lyre",
    "adungu": "Ugandan arched harp",
    "krar": "Ethiopian lyre",
    "masenqo": "Ethiopian one-string fiddle",
    "valiha": "Malagasy tube zither",
}

STYLES = {
    "ikinimba": "Rwandan ikinimba dance song, call and response, clapping",
    "igishakamba": "Rwandan igishakamba herders' dance music, lively clapping",
    "ibyivugo": "Rwandan praise poetry, rapid rhythmic declamation",
    "whispered_inanga": "Burundian whispered singing over zither, intimate",
    "akazehe": "Burundian women's greeting chant, two interlocking voices",
    "jeliya": "West African griot praise singing",
    "isicathamiya": "South African a cappella male choir, soft close harmony",
    "taarab": "Swahili coast taarab, ornamented vocals and strings",
    "highlife": "Ghanaian highlife, bright guitars",
    "soukous": "Congolese soukous, fast interlocking guitars",
}


def build_caption(idea: str, style: str | None = None, instruments: tuple = (), limit: int = 512) -> str:
    unknown = [i for i in instruments if i not in INSTRUMENTS]
    if style and style not in STYLES:
        unknown.append(style)
    if unknown:
        raise ValueError(f"Unknown names: {unknown}")
    parts = [STYLES[style]] if style else []
    parts += [f"{i} ({INSTRUMENTS[i]})" for i in instruments]
    parts.append(idea.strip())
    return ", ".join(p for p in parts if p)[:limit]
