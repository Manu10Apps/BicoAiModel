"""Versioned, research-seed catalog for regional music conditioning."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("music_knowledge.json")


def load_music_knowledge() -> dict[str, Any]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if catalog.get("schema_version") != 1:
        raise ValueError("Unsupported BicoX music-knowledge catalog version.")
    requirements = catalog["instrument_profile_requirements"]
    unavailable = requirements["unavailable_value"]
    empty_fields = {
        "licensed_audio_samples": [],
        "isolated_recordings": [],
        "symbolic_annotations": False,
        "expert_validation": False,
    }
    for profile in catalog["instruments"]:
        profile.setdefault("cultural_origin", f"Provisional regional grouping: {profile['region']}; expert confirmation required.")
        for field in requirements["required_fields"]:
            profile.setdefault(field, empty_fields.get(field, unavailable))
    return catalog


def build_cultural_conditioning(
    tradition: str | None,
    instruments: list[str],
) -> str:
    """Build explicit user-selected cultural conditioning without asserting authenticity."""
    catalog = load_music_knowledge()
    known_traditions = {item["name"] for item in catalog["traditions"]}
    instrument_profiles = {item["name"]: item for item in catalog["instruments"]}
    if tradition and tradition not in known_traditions:
        raise ValueError(f"Unknown cultural tradition: {tradition}")
    unknown_instruments = sorted(set(instruments) - instrument_profiles.keys())
    if unknown_instruments:
        raise ValueError(f"Unknown instrument selection(s): {', '.join(unknown_instruments)}")

    context: list[str] = []
    if tradition:
        context.append(f"tradition={tradition}")
    for name in instruments:
        profile = instrument_profiles[name]
        context.append(f"{name}({profile['region']})")
    if context:
        return "culture=" + "|".join(context)
    return ""
