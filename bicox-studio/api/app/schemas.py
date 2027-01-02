from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


GenerationMode = Literal["full_song", "instrumental", "lyrics_only"]


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mode: GenerationMode = "full_song"
    title: str = Field(default="Untitled song", min_length=1, max_length=100)
    prompt: str = Field(min_length=10, max_length=2000)
    lyrics: str | None = Field(default=None, max_length=12000)
    language: str = Field(default="Kinyarwanda", min_length=2, max_length=40)
    genre: str = Field(default="Afro-Gospel", min_length=2, max_length=80)
    mood: str = Field(default="Hopeful", min_length=2, max_length=80)
    vocal_style: str | None = Field(default=None, max_length=80)
    tempo_bpm: int = Field(default=90, ge=40, le=240)
    duration_seconds: int = Field(default=120, ge=15, le=300)
    instruments: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("instruments")
    @classmethod
    def validate_instruments(cls, instruments: list[str]) -> list[str]:
        cleaned = [instrument.strip() for instrument in instruments]
        if any(not instrument or len(instrument) > 60 for instrument in cleaned):
            raise ValueError("Each instrument must contain 1 to 60 characters.")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("Instrument selections must be unique.")
        return cleaned


class ModelStatus(BaseModel):
    status: Literal["not_ready", "ready"]
    model_name: str | None
    message: str


class GenerationAccepted(BaseModel):
    job_id: UUID
    status: Literal["queued"]
