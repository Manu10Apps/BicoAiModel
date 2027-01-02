import asyncio
import json
import hashlib
import hmac
import logging
import os
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

import httpx
import torch
from bicox_models.accounts import (
    AccountError,
    PASSWORD_RESET_TTL_SECONDS,
    PLAN_CREDITS,
    RateLimitExceeded,
    TERMS_VERSION,
    adjust_credits,
    account_for_session,
    assign_plan,
    authenticate_password,
    clear_rate_limit,
    consume_rate_limit,
    create_account,
    delete_account,
    issue_session,
    issue_password_reset,
    list_accounts,
    list_audit_events,
    record_failed_login,
    reserve_generation,
    reset_password_with_token,
    revoke_session,
    settle_generation,
)
from bicox_models.audio import decode_music_tokens, render_composer_wav
from bicox_models.composer import MAX_PROMPT_BYTES, BicoXComposer, ComposerConfig
from bicox_models.music_knowledge import build_cultural_conditioning, load_music_knowledge
from bicox_models.quality import evaluate_audio_bytes
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from bicox_models.human_feedback import feedback_summary, list_feedback, record_feedback, resolve_feedback

logger = logging.getLogger("bicox.inference")
ACE_STEP_MODEL_ID = "ace-step-1.5"
MODEL_IDS = ("ace-step-1.5", "bicox-v2.6", "bicox-v4.0", "bicox-v4.1")
MODEL_NAMES = {
    "ace-step-1.5": "ACE-Step 1.5 · Turbo (local licensed model)",
    "bicox-v2.6": "BicoX v2.6",
    "bicox-v4.0": "BicoX v4.0",
    "bicox-v4.1": "BicoX v4.1",
}
ACE_STEP_API_URL = os.environ.get("BICOX_ACE_STEP_URL", "").strip().rstrip("/")
ACE_STEP_API_KEY = os.environ.get("BICOX_ACE_STEP_API_KEY", "")
ACE_STEP_DIT_MODEL = os.environ.get("BICOX_ACE_STEP_DIT_MODEL", "acestep-v15-turbo")
ACE_STEP_MAX_WAIT_SECONDS = 1800
MODEL_ROOT = Path(os.environ.get("BICOX_MODEL_ROOT", "./models")).resolve()
DEVICE_SETTING = os.environ.get("BICOX_DEVICE", "auto").lower()
MAX_DURATION_SECONDS = int(os.environ.get("BICOX_MAX_DURATION_SECONDS", "360"))
if not 30 <= MAX_DURATION_SECONDS <= 3600:
    raise ValueError("BICOX_MAX_DURATION_SECONDS must be between 30 and 3,600.")
ADMIN_TOKEN = os.environ.get("BICOX_ADMIN_TOKEN", "")
FEEDBACK_DATABASE = Path(os.environ.get("BICOX_FEEDBACK_DB", "./training-data/human-feedback.sqlite3")).resolve()
AUTH_DATABASE = Path(os.environ.get("BICOX_AUTH_DATABASE", "./training-data/accounts.sqlite3")).resolve()
ALLOW_REGISTRATION = os.environ.get("BICOX_ALLOW_REGISTRATION", "false").lower() == "true"
BICOX_PUBLIC_URL = os.environ.get("BICOX_PUBLIC_URL", "").strip().rstrip("/")
BICOX_SMTP_HOST = os.environ.get("BICOX_SMTP_HOST", "").strip()
BICOX_SMTP_PORT = int(os.environ.get("BICOX_SMTP_PORT", "587"))
BICOX_SMTP_USERNAME = os.environ.get("BICOX_SMTP_USERNAME", "")
BICOX_SMTP_PASSWORD = os.environ.get("BICOX_SMTP_PASSWORD", "")
BICOX_SMTP_FROM = os.environ.get("BICOX_SMTP_FROM", "").strip()
if not 1 <= BICOX_SMTP_PORT <= 65535:
    raise ValueError("BICOX_SMTP_PORT must be between 1 and 65,535.")
GENERATIONS_PER_HOUR = int(os.environ.get("BICOX_GENERATIONS_PER_HOUR", "10"))
if not 0 <= GENERATIONS_PER_HOUR <= 10_000:
    raise ValueError("BICOX_GENERATIONS_PER_HOUR must be between 0 and 10,000.")
SUPPORTED_KEY_TONICS = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"}
MUSIC_KNOWLEDGE = load_music_knowledge()
KNOWN_TRADITIONS = {item["name"] for item in MUSIC_KNOWLEDGE["traditions"]}
KNOWN_INSTRUMENTS = {item["name"] for item in MUSIC_KNOWLEDGE["instruments"]}


class GenerationRequest(BaseModel):
    model: Literal["ace-step-1.5", "bicox-v2.6", "bicox-v4.0", "bicox-v4.1"]
    mode: Literal["quick_song", "custom_song", "instrumental", "beat_generator"] = "quick_song"
    prompt: str = Field(min_length=1, max_length=4000)
    songTitle: str = Field(default="", max_length=120)
    language: str = Field(default="Kinyarwanda", max_length=80)
    styles: list[str] = Field(default_factory=list, max_length=12)
    subgenre: str = Field(default="", max_length=80)
    tradition: str | None = Field(default=None, max_length=80)
    instruments: list[str] = Field(default_factory=list, max_length=16)
    mood: str = Field(default="hopeful", max_length=80)
    durationSeconds: int = Field(ge=30, le=MAX_DURATION_SECONDS)
    bpm: int = Field(default=76, ge=40, le=240)
    key: str = Field(default="D", max_length=32)
    scale: Literal["major", "minor", "modal", "unspecified"] = "unspecified"
    timeSignature: Literal["2/4", "3/4", "4/4", "6/8", "9/8", "12/8"] = "4/4"
    songStructure: str = Field(default="", max_length=1200)
    lyrics: str = Field(default="", max_length=6000)
    vocalConfiguration: Literal["instrumental", "solo_male", "solo_female", "duet", "mixed_choir", "male_choir", "female_choir"] = "solo_male"
    vocalRange: Literal["baritone", "tenor", "bass", "alto", "soprano", "unspecified"] = "unspecified"
    vocalAgeCategory: Literal["unspecified", "youthful_adult", "mature"] = "unspecified"
    vocalTone: Literal["unspecified", "warm", "bright", "soft", "powerful", "breathy"] = "unspecified"
    vocalEnergy: int = Field(default=5, ge=1, le=10)
    vocalStyle: Literal["unspecified", "soft_emotional", "powerful_gospel", "traditional_african", "street_gospel", "spoken_word", "rap", "harmonized", "whispered", "soulful"] = "unspecified"
    vocalAccent: str = Field(default="", max_length=80)
    backgroundVocals: Literal["none", "harmonies", "call_and_response", "small_choir", "choir"] = "none"
    emotionalIntensity: int = Field(default=5, ge=1, le=10)
    creativity: int = Field(default=60, ge=0, le=100)
    originality: int = Field(default=70, ge=0, le=100)
    complexity: int = Field(default=5, ge=1, le=10)
    instrumentIntensity: int = Field(default=5, ge=1, le=10)
    productionQuality: Literal["clean_demo", "polished", "cinematic", "vintage", "raw"] = "polished"
    audioTexture: str = Field(default="", max_length=120)
    negativeStyles: str = Field(default="", max_length=1000)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    rightsAcknowledged: bool = False
    termsVersion: str = Field(default="", max_length=32)

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_key(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = data.copy()
        key = normalized.get("key")
        if isinstance(key, str):
            parts = key.strip().rsplit(" ", 1)
            if len(parts) == 2 and parts[1].lower() in {"major", "minor"}:
                normalized["key"] = parts[0]
                normalized.setdefault("scale", parts[1].lower())
        return normalized

    @field_validator("tradition")
    @classmethod
    def validate_tradition(cls, value: str | None) -> str | None:
        if value and value not in KNOWN_TRADITIONS:
            raise ValueError("tradition must be selected from the BicoX music-knowledge catalog.")
        return value

    @field_validator("instruments")
    @classmethod
    def validate_instruments(cls, values: list[str]) -> list[str]:
        unknown = sorted(set(values) - KNOWN_INSTRUMENTS)
        if unknown:
            raise ValueError(f"Unknown instrument selection(s): {', '.join(unknown)}")
        if len(values) != len(set(values)):
            raise ValueError("Instrument selections must not contain duplicates.")
        return values

    @field_validator("key")
    @classmethod
    def validate_key_tonic(cls, value: str) -> str:
        if value not in SUPPORTED_KEY_TONICS:
            raise ValueError("key must be one of the 12 chromatic key tonics; choose major/minor/modal with scale.")
        return value


class HumanFeedbackRequest(BaseModel):
    output_sha256: str = Field(min_length=64, max_length=64)
    reviewer_id: str = Field(min_length=1, max_length=120)
    consent_record_id: str = Field(min_length=1, max_length=200)
    consent_verified: bool = False
    scores: dict[str, int]


class FeedbackResolutionRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=120)
    decision: Literal["accept", "reject"]
    review_note: str = Field(min_length=1, max_length=1000)
    consent_verified: bool = False


class AccountCredentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class AccountRegistrationRequest(AccountCredentials):
    termsAccepted: bool = False


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class PasswordResetConfirmation(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=12, max_length=256)


class AccountDeletionRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class CreditAdjustmentRequest(BaseModel):
    amount: int
    reason: Literal["support_adjustment", "subscription_grant", "refund", "correction"]


class PlanAssignmentRequest(BaseModel):
    plan: Literal["free", "pro", "premium", "platinum"]


app = FastAPI(title="BicoX Local Inference", version="1.0.0")
_pipelines: dict[str, BicoXComposer] = {}
_pipeline_errors: dict[str, str] = {}
_load_lock = threading.Lock()
_generation_lock = threading.Lock()


def model_directory(model_id: str) -> Path:
    env_name = f"BICOX_CHECKPOINT_{model_id.upper().replace('-', '_').replace('.', '_')}"
    return Path(os.environ.get(env_name, str(MODEL_ROOT / model_id))).resolve()


def checkpoint_ready(path: Path, expected_model_id: str | None = None) -> bool:
    manifest_path = path / "model_manifest.json"
    if not path.is_dir() or not all((path / filename).is_file() for filename in ("bicox_config.json", "model.pt", "model_manifest.json")):
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        manifest.get("checkpoint_format") == "bicox-composer-v1"
        and manifest.get("trained_from_scratch") is True
        and manifest.get("training_completed") is True
        and (expected_model_id is None or manifest.get("model_id") == expected_model_id)
    )


def inference_device() -> tuple[str, int]:
    if DEVICE_SETTING == "cpu":
        return "cpu", -1
    if torch.cuda.is_available():
        return torch.cuda.get_device_name(0), 0
    if DEVICE_SETTING.isdigit():
        index = int(DEVICE_SETTING)
        if torch.cuda.is_available() and index < torch.cuda.device_count():
            return torch.cuda.get_device_name(index), index
        return "unavailable", -1
    return "cpu", -1


def model_status(model_id: str) -> dict[str, object]:
    if model_id == ACE_STEP_MODEL_ID:
        result: dict[str, object] = {
            "id": model_id,
            "name": MODEL_NAMES[model_id],
            "available": False,
            "loaded": False,
            "device": "ACE-Step local API",
        }
        if not ACE_STEP_API_URL:
            result["reason"] = "ACE-Step is not connected. Set BICOX_ACE_STEP_URL to its local API address."
            return result
        headers = {"Authorization": f"Bearer {ACE_STEP_API_KEY}"} if ACE_STEP_API_KEY else {}
        try:
            response = httpx.get(f"{ACE_STEP_API_URL}/v1/models", headers=headers, timeout=3.0)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            result["reason"] = "The configured ACE-Step local API is unavailable or returned an invalid response."
            return result
        data = payload.get("data") if isinstance(payload, dict) else None
        loaded_models = data.get("models") if isinstance(data, dict) else None
        is_loaded = isinstance(loaded_models, list) and any(
            isinstance(model, dict) and model.get("name") == ACE_STEP_DIT_MODEL
            for model in loaded_models
        )
        result["available"] = is_loaded
        result["loaded"] = is_loaded
        if not is_loaded:
            result["reason"] = f"The ACE-Step API is reachable, but {ACE_STEP_DIT_MODEL} is not loaded."
        return result

    path = model_directory(model_id)
    ready = checkpoint_ready(path, model_id)
    device_name, _ = inference_device()
    reason = _pipeline_errors.get(model_id)
    if not ready:
        reason = "No compatible local BicoX checkpoint found at the configured model path."
    elif reason is None and device_name == "unavailable":
        reason = "No CUDA inference device is available."
    return {
        "id": model_id,
        "name": MODEL_NAMES[model_id],
        "available": ready and device_name != "unavailable" and model_id not in _pipeline_errors,
        "loaded": model_id in _pipelines,
        "reason": reason,
        "device": device_name,
    }


def get_pipeline(model_id: str) -> BicoXComposer:
    if model_id in _pipelines:
        return _pipelines[model_id]

    path = model_directory(model_id)
    if not checkpoint_ready(path, model_id):
        raise HTTPException(
            status_code=503,
            detail=f"{MODEL_NAMES[model_id]} is not installed. Add its compatible local checkpoint under models/{model_id}.",
        )

    device_name, device_index = inference_device()
    if device_name == "unavailable":
        raise HTTPException(status_code=503, detail="No CUDA inference device is available.")

    with _load_lock:
        if model_id in _pipelines:
            return _pipelines[model_id]
        try:
            if checkpoint_ready(path, model_id):
                config = ComposerConfig.load(path / "bicox_config.json")
                composer = BicoXComposer(config)
                state_dict = torch.load(path / "model.pt", map_location="cpu", weights_only=True)
                composer.load_state_dict(state_dict, strict=True)
                composer.to(torch.device("cuda", device_index) if device_index >= 0 else torch.device("cpu"))
                composer.eval()
                model_pipeline = composer
            else:
                raise RuntimeError("The native BicoX composer checkpoint is incomplete.")
        except Exception as error:
            logger.exception("Could not load local model checkpoint %s.", model_id)
            _pipeline_errors[model_id] = "Local BicoX checkpoint could not be loaded; check the protected service logs."
            raise HTTPException(status_code=503, detail=_pipeline_errors[model_id]) from error

        _pipeline_errors.pop(model_id, None)
        _pipelines[model_id] = model_pipeline
        return model_pipeline


def _ace_step_data(response: httpx.Response, action: str) -> object:
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail=f"ACE-Step {action} failed with HTTP {response.status_code}.")
    try:
        payload = response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail=f"ACE-Step {action} returned invalid JSON.") from error
    if not isinstance(payload, dict) or payload.get("code") != 200:
        raise HTTPException(status_code=502, detail=f"ACE-Step {action} returned an error.")
    return payload.get("data")


async def render_ace_step_track(request: GenerationRequest) -> tuple[bytes, dict[str, object]]:
    if not ACE_STEP_API_URL:
        raise HTTPException(status_code=503, detail="ACE-Step local API is not configured.")

    instrumental = request.mode in {"instrumental", "beat_generator"} or request.vocalConfiguration == "instrumental"
    language_codes = {
        "Kinyarwanda": "rw",
        "Kirundi": "rn",
        "Kiswahili": "sw",
        "English": "en",
        "French": "fr",
        "Lingala": "ln",
        "Luganda": "lg",
        "Hausa": "ha",
        "Yoruba": "yo",
        "Igbo": "ig",
        "Akan/Twi": "tw",
        "Amharic": "am",
    }
    prompt_parts = [
        request.prompt.strip(),
        f"Title: {request.songTitle.strip()}" if request.songTitle.strip() else "",
        f"Genres: {', '.join(request.styles)}" if request.styles else "",
        f"Subgenre: {request.subgenre.strip()}" if request.subgenre.strip() else "",
        f"Mood: {request.mood}",
        f"Instruments: {', '.join(request.instruments)}" if request.instruments else "",
        f"Tradition: {request.tradition}" if request.tradition else "",
        "Instrumental, no vocals" if instrumental else "",
        f"Structure: {request.songStructure.strip()}" if request.songStructure.strip() else "",
    ]
    headers = {"Authorization": f"Bearer {ACE_STEP_API_KEY}"} if ACE_STEP_API_KEY else {}
    payload: dict[str, object] = {
        "prompt": "; ".join(part for part in prompt_parts if part),
        "lyrics": "" if instrumental else request.lyrics,
        "thinking": False,
        "use_cot_caption": False,
        "use_cot_language": False,
        "use_format": False,
        "vocal_language": language_codes.get(request.language, request.language),
        "audio_format": "wav",
        "model": ACE_STEP_DIT_MODEL,
        "audio_duration": request.durationSeconds,
        "bpm": request.bpm,
        "key_scale": f"{request.key} {request.scale}" if request.scale != "unspecified" else request.key,
        "time_signature": request.timeSignature.split("/", 1)[0] if request.timeSignature in {"2/4", "3/4", "4/4", "6/8"} else "",
        "task_type": "text2music",
        "batch_size": 1,
        "inference_steps": 8,
        "use_random_seed": request.seed is None,
        "seed": request.seed if request.seed is not None else -1,
    }
    timeout = httpx.Timeout(connect=5.0, read=30.0, write=30.0, pool=5.0)
    try:
        async with httpx.AsyncClient(base_url=ACE_STEP_API_URL, headers=headers, timeout=timeout) as client:
            submit_data = _ace_step_data(await client.post("/release_task", json=payload), "task submission")
            if not isinstance(submit_data, dict) or not isinstance(submit_data.get("task_id"), str):
                raise HTTPException(status_code=502, detail="ACE-Step did not return a generation task ID.")
            task_id = submit_data["task_id"]
            deadline = time.monotonic() + ACE_STEP_MAX_WAIT_SECONDS
            completed_task: dict[str, object] | None = None
            while time.monotonic() < deadline:
                result_data = _ace_step_data(
                    await client.post("/query_result", json={"task_id_list": [task_id]}),
                    "task status query",
                )
                if not isinstance(result_data, list):
                    raise HTTPException(status_code=502, detail="ACE-Step returned an invalid task status.")
                task = next(
                    (item for item in result_data if isinstance(item, dict) and item.get("task_id") == task_id),
                    None,
                )
                if task is None:
                    raise HTTPException(status_code=502, detail="ACE-Step no longer recognizes the generation task.")
                if task.get("status") == 2:
                    raise HTTPException(status_code=502, detail="ACE-Step generation failed; reserved credits were refunded.")
                if task.get("status") == 1:
                    completed_task = task
                    break
                await asyncio.sleep(2)
            if completed_task is None:
                raise HTTPException(status_code=504, detail="ACE-Step generation timed out; reserved credits were refunded.")

            raw_result = completed_task.get("result")
            try:
                result_items = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
            except json.JSONDecodeError as error:
                raise HTTPException(status_code=502, detail="ACE-Step returned malformed generation metadata.") from error
            if not isinstance(result_items, list) or not result_items or not isinstance(result_items[0], dict):
                raise HTTPException(status_code=502, detail="ACE-Step returned no generated audio file.")
            generated = result_items[0]
            audio_url = generated.get("file")
            parsed_url = urlsplit(audio_url) if isinstance(audio_url, str) else None
            audio_query = parse_qs(parsed_url.query) if parsed_url else {}
            audio_paths = audio_query.get("path", [])
            if (
                parsed_url is None
                or parsed_url.scheme
                or parsed_url.netloc
                or parsed_url.path != "/v1/audio"
                or len(audio_paths) != 1
            ):
                raise HTTPException(status_code=502, detail="ACE-Step returned an invalid audio download path.")
            audio_response = await client.get("/v1/audio", params={"path": audio_paths[0]}, timeout=300.0)
            if audio_response.status_code != 200 or not audio_response.content:
                raise HTTPException(status_code=502, detail="ACE-Step could not provide the generated audio.")
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="ACE-Step local API timed out; reserved credits were refunded.") from error
    except httpx.HTTPError as error:
        raise HTTPException(status_code=503, detail="ACE-Step local API is unavailable; reserved credits were refunded.") from error

    metadata_values = generated.get("metas")
    generated_metadata = metadata_values if isinstance(metadata_values, dict) else {}
    metadata: dict[str, object] = {
        "title": request.songTitle.strip() or "ACE-Step 1.5 composition",
        "model": "ACE-Step 1.5",
        "modelFamily": "ACE-Step 1.5",
        "modelVariant": ACE_STEP_DIT_MODEL,
        "modelSource": "https://huggingface.co/ACE-Music/Ace-Step1.5",
        "modelLicense": "MIT (upstream model card)",
        "styles": request.styles,
        "durationSeconds": request.durationSeconds,
        "bpm": generated_metadata.get("bpm", request.bpm),
        "key": generated_metadata.get("keyscale", request.key),
        "language": request.language,
    }
    return audio_response.content, metadata


def render_track(request: GenerationRequest) -> tuple[bytes, dict[str, object]]:
    model_pipeline = get_pipeline(request.model)
    styles = [style.strip() for style in request.styles if style.strip()]
    style_text = " + ".join(styles) if styles else "original music"
    cultural_context = build_cultural_conditioning(request.tradition, request.instruments)
    composition_type = (
        "drum-led instrumental beat" if request.mode == "beat_generator"
        else "instrumental composition" if request.mode == "instrumental" or request.vocalConfiguration == "instrumental"
        else "song"
    )
    vocal_preferences = (
        "none" if composition_type != "song"
        else f"{request.vocalConfiguration}/{request.vocalRange}/{request.vocalAgeCategory}/{request.vocalTone}/{request.vocalEnergy}/{request.vocalStyle}/{request.vocalAccent}"
    )
    background_preferences = request.backgroundVocals if composition_type == "song" else "none"
    prompt_parts = [
        request.prompt.strip(),
        f"mode:{request.mode}",
        f"title={request.songTitle.strip()}" if request.songTitle.strip() else "",
        f"lang={request.language}",
        f"genre={style_text}",
        f"sub={request.subgenre.strip()}" if request.subgenre.strip() else "",
        f"mood={request.mood}",
        f"bpm={request.bpm}",
        f"key={request.key} {request.scale}",
        f"meter={request.timeSignature}",
        f"form={request.songStructure.strip()}" if request.songStructure.strip() else "",
        f"lyrics={request.lyrics.strip()}" if request.lyrics.strip() else "",
        cultural_context,
        f"v={vocal_preferences}",
        f"bg={background_preferences}",
        f"emotion={request.emotionalIntensity}",
        f"creative={request.creativity}",
        f"original={request.originality}",
        f"complex={request.complexity}",
        f"inst_lvl={request.instrumentIntensity}",
        f"prod={request.productionQuality}",
        f"texture={request.audioTexture.strip()}" if request.audioTexture.strip() else "",
        f"avoid={request.negativeStyles.strip()}" if request.negativeStyles.strip() else "",
        f"coherent {composition_type}",
    ]
    song_prompt = "; ".join(part for part in prompt_parts if part)
    prompt_byte_limit = min(MAX_PROMPT_BYTES, model_pipeline.config.max_sequence_length // 2)
    if len(song_prompt.encode("utf-8")) > prompt_byte_limit:
        prompt_size = len(song_prompt.encode("utf-8"))
        raise HTTPException(
            status_code=422,
            detail=f"Generation instructions use {prompt_size} bytes, exceeding this checkpoint's {prompt_byte_limit}-byte prompt budget. Shorten the idea, lyrics, or optional settings.",
        )
    with _generation_lock:
        generator = None
        if request.seed is not None:
            generator = torch.Generator(device=model_pipeline.token_embedding.weight.device).manual_seed(request.seed)
        music_tokens = model_pipeline.generate(
            song_prompt,
            max_new_tokens=max(96, request.durationSeconds * 3),
            generator=generator,
        )
    notes, generated_bpm, generated_key = decode_music_tokens(music_tokens)
    if not notes:
        raise HTTPException(status_code=503, detail="The selected composer checkpoint generated no note events. Train or evaluate the checkpoint before production use.")
    wav = render_composer_wav(music_tokens, request.durationSeconds)
    audio_quality = evaluate_audio_bytes(wav)
    metadata = {
        "title": request.songTitle.strip() or "Original BicoX Composition",
        "mode": request.mode,
        "model": request.model,
        "modelFamily": "BicoX Symbolic Music Composer",
        "styles": styles,
        "genre": style_text,
        "durationSeconds": request.durationSeconds,
        "bpm": generated_bpm,
        "key": generated_key,
        "requestedBpm": request.bpm,
        "requestedKey": request.key,
        "requestedTimeSignature": request.timeSignature,
        "requestedScale": request.scale,
        "language": request.language,
        "songStructure": request.songStructure,
        "vocalAgeCategory": request.vocalAgeCategory,
        "vocalTone": request.vocalTone,
        "vocalEnergy": request.vocalEnergy,
        "vocalStyle": request.vocalStyle,
        "vocalAccent": request.vocalAccent,
        "backgroundVocals": request.backgroundVocals,
        "mood": request.mood,
        "tradition": request.tradition,
        "instruments": request.instruments,
        "vocalConfiguration": request.vocalConfiguration,
        "vocalRange": request.vocalRange,
        "emotionalIntensity": request.emotionalIntensity,
        "creativity": request.creativity,
        "originality": request.originality,
        "complexity": request.complexity,
        "instrumentIntensity": request.instrumentIntensity,
        "productionQuality": request.productionQuality,
        "audioTexture": request.audioTexture,
        "lyricsProvided": bool(request.lyrics.strip()),
        "seed": request.seed,
        "negativeStyles": request.negativeStyles,
        "vocalSynthesis": False,
        "audioRenderer": "basic local note synthesizer",
        "audioQuality": audio_quality,
    }
    return wav, metadata


def verify_admin(authorization: str | None) -> None:
    if len(ADMIN_TOKEN) < 32:
        raise HTTPException(status_code=503, detail="Internal training tools are disabled; configure a BICOX_ADMIN_TOKEN of at least 32 characters.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Administrator authentication is required.")
    supplied_token = authorization.removeprefix("Bearer ")
    if not hmac.compare_digest(supplied_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Administrator authentication failed.")


def current_account(authorization: str | None) -> dict[str, object]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Account authentication is required.")
    account = account_for_session(AUTH_DATABASE, authorization.removeprefix("Bearer "))
    if account is None:
        raise HTTPException(status_code=401, detail="Account session is invalid or expired.")
    return account


def _new_account_session(account: dict[str, object]) -> dict[str, object]:
    token, expires_at = issue_session(AUTH_DATABASE, str(account["id"]))
    current = account_for_session(AUTH_DATABASE, token)
    if current is None:
        revoke_session(AUTH_DATABASE, token)
        raise HTTPException(status_code=500, detail="The new account session could not be loaded.")
    return {
        "session_token": token,
        "expires_at": expires_at,
        "account": current,
    }


def password_reset_email_enabled() -> bool:
    if not all((BICOX_PUBLIC_URL, BICOX_SMTP_HOST, BICOX_SMTP_FROM)):
        return False
    if bool(BICOX_SMTP_USERNAME) != bool(BICOX_SMTP_PASSWORD):
        return False
    if any(character in value for value in (BICOX_SMTP_HOST, BICOX_SMTP_FROM) for character in "\r\n"):
        return False
    try:
        public_url = urlsplit(BICOX_PUBLIC_URL)
        public_port = public_url.port
    except ValueError:
        return False
    local_hostname = public_url.hostname in {"localhost", "127.0.0.1", "::1"}
    return (
        (public_url.scheme == "https" or (public_url.scheme == "http" and local_hostname))
        and bool(public_url.netloc)
        and (public_port is None or 1 <= public_port <= 65535)
        and public_url.username is None
        and public_url.password is None
        and not public_url.query
        and not public_url.fragment
    )


def _send_password_reset_email(email: str, token: str) -> None:
    reset_link = f"{BICOX_PUBLIC_URL}/#password-reset={token}"
    message = EmailMessage()
    message["Subject"] = "Reset your BicoX password"
    message["From"] = BICOX_SMTP_FROM
    message["To"] = email
    message.set_content(
        "A password reset was requested for your BicoX account.\n\n"
        f"Use this link within {PASSWORD_RESET_TTL_SECONDS // 60} minutes to choose a new password:\n"
        f"{reset_link}\n\n"
        "If you did not request this, you can ignore this email."
    )

    context = ssl.create_default_context()
    if BICOX_SMTP_PORT == 465:
        with smtplib.SMTP_SSL(BICOX_SMTP_HOST, BICOX_SMTP_PORT, timeout=10, context=context) as server:
            if BICOX_SMTP_USERNAME:
                server.login(BICOX_SMTP_USERNAME, BICOX_SMTP_PASSWORD)
            server.send_message(message)
    else:
        with smtplib.SMTP(BICOX_SMTP_HOST, BICOX_SMTP_PORT, timeout=10) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            if BICOX_SMTP_USERNAME:
                server.login(BICOX_SMTP_USERNAME, BICOX_SMTP_PASSWORD)
            server.send_message(message)


def _deliver_password_reset_email(email: str, token: str) -> None:
    try:
        _send_password_reset_email(email, token)
    except (smtplib.SMTPException, OSError, UnicodeError, ValueError) as error:
        logger.error("Password-reset email delivery failed (%s).", type(error).__name__)


@app.get("/health")
def health():
    return {"status": "ok", "device": inference_device()[0]}


@app.get("/v1/models")
def list_models():
    return {
        "device": inference_device()[0],
        "models": [model_status(model_id) for model_id in MODEL_IDS],
    }


@app.get("/v1/auth/config")
def auth_config():
    return {
        "registration_enabled": ALLOW_REGISTRATION,
        "terms_version": TERMS_VERSION,
        "plan_credits": PLAN_CREDITS,
        "max_duration_seconds": MAX_DURATION_SECONDS,
        "password_reset_enabled": password_reset_email_enabled(),
    }


@app.post("/v1/auth/register")
def register_account(request: AccountRegistrationRequest):
    if not ALLOW_REGISTRATION:
        raise HTTPException(status_code=403, detail="Account registration is disabled. Contact a BicoX administrator.")
    if not request.termsAccepted:
        raise HTTPException(status_code=422, detail="Accept the BicoX account terms to register.")
    email = request.email.strip().lower()
    globally_allowed, global_retry = consume_rate_limit(AUTH_DATABASE, "register-global", "service", 30, 3600)
    if not globally_allowed:
        raise HTTPException(status_code=429, detail="Registration rate limit reached.", headers={"Retry-After": str(global_retry)})
    allowed, retry_after = consume_rate_limit(AUTH_DATABASE, "register", email, 3, 3600)
    if not allowed:
        raise HTTPException(status_code=429, detail="Registration rate limit reached.", headers={"Retry-After": str(retry_after)})
    try:
        account = create_account(AUTH_DATABASE, email, request.password, terms_version=TERMS_VERSION, plan="free")
    except AccountError as error:
        raise HTTPException(status_code=409 if "already exists" in str(error) else 422, detail=str(error)) from error
    return _new_account_session(account)


@app.post("/v1/auth/password-reset/request", status_code=202)
def request_password_reset(request: PasswordResetRequest, background_tasks: BackgroundTasks):
    if not password_reset_email_enabled():
        raise HTTPException(status_code=503, detail="Password recovery is not configured. Contact a BicoX administrator.")
    email = request.email.strip().lower()
    globally_allowed, global_retry = consume_rate_limit(AUTH_DATABASE, "password-reset-global", "service", 100, 3600)
    if not globally_allowed:
        raise HTTPException(status_code=429, detail="Too many password recovery requests. Try again later.", headers={"Retry-After": str(global_retry)})
    allowed, retry_after = consume_rate_limit(AUTH_DATABASE, "password-reset", email, 3, 3600)
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many password recovery requests. Try again later.", headers={"Retry-After": str(retry_after)})
    try:
        issued = issue_password_reset(AUTH_DATABASE, email)
    except AccountError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if issued is not None:
        token, account_email = issued
        background_tasks.add_task(_deliver_password_reset_email, account_email, token)
    return {
        "message": "If the email is associated with a BicoX account, a password reset link will be sent.",
    }


@app.post("/v1/auth/password-reset/confirm")
def confirm_password_reset(request: PasswordResetConfirmation):
    token_ref = hashlib.sha256(request.token.encode("utf-8")).hexdigest()
    allowed, retry_after = consume_rate_limit(AUTH_DATABASE, "password-reset-confirm", token_ref, 10, 900)
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many password reset attempts. Try again later.", headers={"Retry-After": str(retry_after)})
    try:
        reset = reset_password_with_token(AUTH_DATABASE, request.token, request.password)
    except AccountError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if not reset:
        raise HTTPException(status_code=400, detail="This password reset link is invalid or has expired.")
    return {"message": "Your password was reset. Sign in with your new password."}


@app.post("/v1/auth/login")
def login_account(request: AccountCredentials):
    email = request.email.strip().lower()
    globally_allowed, global_retry = consume_rate_limit(AUTH_DATABASE, "login-global", "service", 100, 60)
    if not globally_allowed:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.", headers={"Retry-After": str(global_retry)})
    allowed, retry_after = consume_rate_limit(AUTH_DATABASE, "login", email, 5, 900)
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.", headers={"Retry-After": str(retry_after)})
    try:
        account = authenticate_password(AUTH_DATABASE, email, request.password)
    except AccountError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if account is None:
        record_failed_login(AUTH_DATABASE)
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    clear_rate_limit(AUTH_DATABASE, "login", email)
    return _new_account_session(account)


@app.get("/v1/auth/me")
def authenticated_account(authorization: str | None = Header(default=None)):
    return current_account(authorization)


@app.post("/v1/auth/logout", status_code=204)
def logout_account(authorization: str | None = Header(default=None)):
    current_account(authorization)
    revoke_session(AUTH_DATABASE, authorization.removeprefix("Bearer "))
    return Response(status_code=204)


@app.delete("/v1/auth/account", status_code=204)
def remove_account(request: AccountDeletionRequest, authorization: str | None = Header(default=None)):
    account = current_account(authorization)
    verified = authenticate_password(AUTH_DATABASE, str(account["email"]), request.password)
    if verified is None or verified["id"] != account["id"]:
        raise HTTPException(status_code=401, detail="Password verification failed.")
    try:
        delete_account(AUTH_DATABASE, str(account["id"]))
    except AccountError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(status_code=204)


@app.get("/v1/account/users")
def account_directory(authorization: str | None = Header(default=None), limit: int = 100):
    account = current_account(authorization)
    if account["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator role is required.")
    try:
        return {"items": list_accounts(AUTH_DATABASE, limit)}
    except AccountError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/v1/generate")
async def generate(request: GenerationRequest, authorization: str | None = Header(default=None)):
    account = current_account(authorization)
    if account["role"] not in {"user", "admin"}:
        raise HTTPException(status_code=403, detail="This account role cannot generate music.")
    if not request.rightsAcknowledged:
        raise HTTPException(status_code=422, detail="Confirm that you have permission to submit all included material.")
    if request.termsVersion != TERMS_VERSION:
        raise HTTPException(status_code=422, detail="Review and accept the current BicoX usage terms before generating.")
    status = model_status(request.model)
    if not status["available"]:
        raise HTTPException(status_code=503, detail=str(status["reason"] or "Model is unavailable."))
    prompt_hash = hashlib.sha256(request.model_dump_json().encode("utf-8")).hexdigest()
    try:
        generation_id, remaining_credits = reserve_generation(
            AUTH_DATABASE,
            str(account["id"]),
            request.model,
            request.durationSeconds,
            prompt_hash,
            request.termsVersion,
            GENERATIONS_PER_HOUR,
        )
    except RateLimitExceeded as error:
        raise HTTPException(status_code=429, detail=str(error), headers={"Retry-After": str(error.retry_after)}) from error
    except PermissionError as error:
        raise HTTPException(status_code=402, detail=str(error)) from error
    except AccountError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    try:
        if request.model == ACE_STEP_MODEL_ID:
            audio, metadata = await render_ace_step_track(request)
        else:
            audio, metadata = await run_in_threadpool(render_track, request)
    except HTTPException:
        settle_generation(AUTH_DATABASE, generation_id, succeeded=False)
        raise
    except Exception:
        logger.exception("Audio generation failed.")
        settle_generation(AUTH_DATABASE, generation_id, succeeded=False)
        raise HTTPException(status_code=500, detail="BicoX audio generation failed. Reserved credits were refunded.")
    remaining_credits = settle_generation(AUTH_DATABASE, generation_id, succeeded=True)
    metadata["creditsRemaining"] = remaining_credits

    return Response(
        content=audio,
        media_type="audio/wav",
        headers={
            "Content-Disposition": f'inline; filename="{request.model}-generation.wav"',
            "X-BicoX-Metadata": json.dumps(metadata, ensure_ascii=True, separators=(",", ":")),
            "X-BicoX-Credits-Remaining": str(remaining_credits),
            "Cache-Control": "no-store",
        },
    )


@app.get("/v1/admin/status")
def admin_status(authorization: str | None = Header(default=None)):
    verify_admin(authorization)
    device_name, device_index = inference_device()
    gpu: dict[str, object] = {"available": device_index >= 0, "device": device_name}
    if device_index >= 0:
        properties = torch.cuda.get_device_properties(device_index)
        gpu.update({
            "allocated_bytes": torch.cuda.memory_allocated(device_index),
            "reserved_bytes": torch.cuda.memory_reserved(device_index),
            "total_bytes": properties.total_memory,
        })
    return {
        "service": "BicoX local training operations",
        "models": [model_status(model_id) for model_id in MODEL_IDS],
        "gpu": gpu,
        "training_jobs": [],
        "feedback": feedback_summary(FEEDBACK_DATABASE),
        "training_manager": "not configured; training remains an explicit CLI operation",
    }


@app.get("/v1/admin/audit")
def admin_audit(authorization: str | None = Header(default=None), limit: int = 100):
    verify_admin(authorization)
    try:
        return {"items": list_audit_events(AUTH_DATABASE, limit)}
    except AccountError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/v1/admin/accounts")
def admin_accounts(authorization: str | None = Header(default=None), limit: int = 100):
    verify_admin(authorization)
    try:
        return {"items": list_accounts(AUTH_DATABASE, limit), "plan_credits": PLAN_CREDITS}
    except AccountError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.patch("/v1/admin/accounts/{account_id}/plan")
def admin_assign_account_plan(
    account_id: str,
    request: PlanAssignmentRequest,
    authorization: str | None = Header(default=None),
):
    verify_admin(authorization)
    try:
        return {"account": assign_plan(AUTH_DATABASE, account_id, request.plan)}
    except AccountError as error:
        status_code = 404 if str(error) == "Account does not exist." else 422
        raise HTTPException(status_code=status_code, detail=str(error)) from error


@app.post("/v1/admin/accounts/{account_id}/credits")
def admin_adjust_account_credits(
    account_id: str,
    request: CreditAdjustmentRequest,
    authorization: str | None = Header(default=None),
):
    verify_admin(authorization)
    try:
        remaining = adjust_credits(AUTH_DATABASE, account_id, request.amount, request.reason)
    except AccountError as error:
        status_code = 404 if str(error) == "Account does not exist." else 422
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    return {"account_id": account_id, "credits": remaining}


@app.get("/v1/admin/feedback")
def admin_feedback(authorization: str | None = Header(default=None), limit: int = 50):
    verify_admin(authorization)
    try:
        return {"items": list_feedback(FEEDBACK_DATABASE, limit)}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/v1/admin/feedback")
def submit_admin_feedback(request: HumanFeedbackRequest, authorization: str | None = Header(default=None)):
    verify_admin(authorization)
    try:
        return record_feedback(
            FEEDBACK_DATABASE,
            request.output_sha256,
            request.reviewer_id,
            request.consent_record_id,
            request.scores,
            request.consent_verified,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.patch("/v1/admin/feedback/{feedback_id}")
def resolve_admin_feedback(
    feedback_id: int,
    request: FeedbackResolutionRequest,
    authorization: str | None = Header(default=None),
):
    verify_admin(authorization)
    try:
        return resolve_feedback(
            FEEDBACK_DATABASE,
            feedback_id,
            request.reviewer_id,
            request.decision,
            request.review_note,
            request.consent_verified,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
