import json
import hashlib
import hmac
import logging
import os
import threading
from pathlib import Path
from typing import Literal

import torch
from bicox_models.accounts import (
    AccountError,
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
    list_accounts,
    list_audit_events,
    record_failed_login,
    reserve_generation,
    revoke_session,
    settle_generation,
)
from bicox_models.audio import decode_music_tokens, render_composer_wav
from bicox_models.composer import MAX_PROMPT_BYTES, BicoXComposer, ComposerConfig
from bicox_models.music_knowledge import build_cultural_conditioning, load_music_knowledge
from bicox_models.quality import evaluate_audio_bytes
from fastapi import FastAPI, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from bicox_models.human_feedback import feedback_summary, list_feedback, record_feedback, resolve_feedback

logger = logging.getLogger("bicox.inference")
MODEL_IDS = ("bicox-v2.6", "bicox-v4.0", "bicox-v4.1")
MODEL_NAMES = {
    "bicox-v2.6": "BicoX v2.6",
    "bicox-v4.0": "BicoX v4.0",
    "bicox-v4.1": "BicoX v4.1",
}
MODEL_ROOT = Path(os.environ.get("BICOX_MODEL_ROOT", "./models")).resolve()
DEVICE_SETTING = os.environ.get("BICOX_DEVICE", "auto").lower()
MAX_DURATION_SECONDS = int(os.environ.get("BICOX_MAX_DURATION_SECONDS", "360"))
if not 30 <= MAX_DURATION_SECONDS <= 3600:
    raise ValueError("BICOX_MAX_DURATION_SECONDS must be between 30 and 3,600.")
ADMIN_TOKEN = os.environ.get("BICOX_ADMIN_TOKEN", "")
FEEDBACK_DATABASE = Path(os.environ.get("BICOX_FEEDBACK_DB", "./training-data/human-feedback.sqlite3")).resolve()
AUTH_DATABASE = Path(os.environ.get("BICOX_AUTH_DATABASE", "./training-data/accounts.sqlite3")).resolve()
ALLOW_REGISTRATION = os.environ.get("BICOX_ALLOW_REGISTRATION", "false").lower() == "true"
GENERATIONS_PER_HOUR = int(os.environ.get("BICOX_GENERATIONS_PER_HOUR", "10"))
if not 0 <= GENERATIONS_PER_HOUR <= 10_000:
    raise ValueError("BICOX_GENERATIONS_PER_HOUR must be between 0 and 10,000.")
SUPPORTED_KEY_TONICS = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"}
MUSIC_KNOWLEDGE = load_music_knowledge()
KNOWN_TRADITIONS = {item["name"] for item in MUSIC_KNOWLEDGE["traditions"]}
KNOWN_INSTRUMENTS = {item["name"] for item in MUSIC_KNOWLEDGE["instruments"]}


class GenerationRequest(BaseModel):
    model: Literal["bicox-v2.6", "bicox-v4.0", "bicox-v4.1"]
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
            "Content-Disposition": 'inline; filename="bicox-generation.wav"',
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
