import unittest
import io
import wave
from unittest import IsolatedAsyncioTestCase
from uuid import uuid4

import httpx

from app.main import create_app
from app.schemas import GenerationAccepted, GenerationRequest


class ReadyEngine:
    model_name = "BicoX-test-engine"

    async def submit(self, request: GenerationRequest) -> GenerationAccepted:
        return GenerationAccepted(job_id=uuid4(), status="queued")


class StudioApiTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()),
            base_url="http://testserver",
        )

    async def asyncTearDown(self) -> None:
        await self.client.aclose()

    async def test_model_status_does_not_claim_unconfigured_model_is_ready(self) -> None:
        response = await self.client.get("/api/v1/model/status")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "not_ready")
        self.assertIsNone(response.json()["model_name"])

    async def test_local_ip_origin_can_read_model_status(self) -> None:
        response = await self.client.get(
            "/api/v1/model/status",
            headers={"Origin": "http://127.0.0.1:3000"},
        )

        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "http://127.0.0.1:3000",
        )

    async def test_generation_explicitly_fails_without_model(self) -> None:
        response = await self.client.post(
            "/api/v1/generations",
            json={"prompt": "A warm Kinyarwanda gospel song about hope."},
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["code"], "model_not_ready")

    async def test_generation_uses_injected_engine(self) -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(engine=ReadyEngine())),
            base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/api/v1/generations",
                json={"prompt": "A warm Kinyarwanda gospel song about hope."},
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "queued")
        self.assertTrue(response.json()["job_id"])

    async def test_invalid_generation_parameters_are_rejected(self) -> None:
        response = await self.client.post(
            "/api/v1/generations",
            json={
                "prompt": "A warm Kinyarwanda gospel song about hope.",
                "tempo_bpm": 300,
                "unexpected": True,
            },
        )

        self.assertEqual(response.status_code, 422)

    async def test_procedural_preview_returns_playable_stereo_wav(self) -> None:
        response = await self.client.post(
            "/api/v1/previews",
            json={
                "title": "Hope and Home",
                "prompt": "A gentle song about hope and home.",
                "tempo_bpm": 120,
                "duration_seconds": 30,
                "instruments": ["Inanga", "Ingoma", "Warm bass"],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("audio/wav"))
        self.assertEqual(
            response.headers["x-bicox-audio-kind"],
            "procedural-preview-not-ai",
        )
        self.assertEqual(response.headers["x-bicox-model-used"], "none")
        with wave.open(io.BytesIO(response.content), "rb") as wav:
            self.assertEqual(wav.getnchannels(), 2)
            self.assertEqual(wav.getsampwidth(), 2)
            self.assertEqual(wav.getframerate(), 22050)
            self.assertGreater(wav.getnframes(), 0)
            self.assertEqual(wav.getnframes(), 22050 * 16)

    async def test_selected_instruments_change_procedural_audio(self) -> None:
        common = {
            "title": "Hope and Home",
            "prompt": "A gentle song about hope and home.",
            "tempo_bpm": 120,
        }
        inanga_and_drums = await self.client.post(
            "/api/v1/previews",
            json={**common, "instruments": ["Inanga", "Ingoma"]},
        )
        bass_only = await self.client.post(
            "/api/v1/previews",
            json={**common, "instruments": ["Warm bass"]},
        )

        self.assertEqual(inanga_and_drums.status_code, 200)
        self.assertEqual(bass_only.status_code, 200)
        self.assertNotEqual(inanga_and_drums.content, bass_only.content)

    async def test_preview_requires_at_least_one_instrument(self) -> None:
        response = await self.client.post(
            "/api/v1/previews",
            json={
                "prompt": "A gentle song about hope and home.",
                "instruments": [],
            },
        )

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
