from __future__ import annotations

from typing import Protocol

from .schemas import GenerationAccepted, GenerationRequest


class GenerationEngine(Protocol):
    """Interface implemented by a rights-cleared, trained BicoX model worker."""

    @property
    def model_name(self) -> str: ...

    async def submit(self, request: GenerationRequest) -> GenerationAccepted: ...
