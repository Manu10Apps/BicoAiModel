# BicoX Composer training

This is the first trainable BicoX component: a causal Transformer that learns prompt-conditioned symbolic music events from licensed MIDI arrangements. It is not a trained foundation model and does not synthesize singing vocals. The inference WAV output uses a basic local note renderer; it is not professional instrument or voice synthesis.

## Dataset contract

Create a JSONL rights manifest. Each line must identify an original MIDI file and its provenance:

```json
{
  "sample_id": "unique-stable-id",
  "midi_path": "relative/path/song.mid",
  "prompt": "Original Kinyarwanda gospel arrangement with inanga and choir",
  "license": "BICO_OWNED",
  "rights_holder": "rights holder name",
  "consent_verified": true,
  "metadata": {
    "country": "Rwanda",
    "language": "rw",
    "genre": "Gakondo",
    "mood": "reflective",
    "instruments": ["Inanga"]
  }
}
```

Only `BICO_OWNED`, `CC0-1.0`, and `CC-BY-4.0` licenses are accepted; CC-BY entries also require an `attribution` field. Verify each license and consent with the rights holder before setting `consent_verified`. The preparer rejects unapproved licenses, missing consent, paths outside the selected data root, duplicate IDs, duplicate MIDI content, unsupported files, and arrangements with fewer than eight note events. It stores a content hash and provenance with every prepared example. It does not download or scrape music.

The output is deterministic train/validation JSONL split by sample ID. Keep source MIDI, manifests, and prepared datasets in access-controlled storage outside source control.

### Licensed audio corpus and acquisition

The symbolic composer above consumes MIDI only. The separate audio-manifest validator prepares an auditable split and signal report; it does **not** train the symbolic model or imply an audio foundation model exists. No recordings, lyrics corpus, licenses, or participant consent records are bundled with this repository.

Create each JSONL audio entry with these required fields (use JSON `null` for musical fields that do not apply to speech):

```json
{
  "sample_id": "rw-inanga-session-001",
  "dataset": "BicoX African Music",
  "audio_path": "recordings/inanga/session-001.wav",
  "language": "rw",
  "country": "Rwanda",
  "genre": "Gakondo",
  "instrument": "Inanga",
  "vocal_style": null,
  "bpm": 78,
  "key": "E minor",
  "time_signature": "4/4",
  "mood": "reflective",
  "audio_type": "isolated_instrument",
  "license": "BICO_OWNED",
  "rights_holder": "rights holder",
  "license_reference": "signed-contract-id",
  "consent_record_id": "consent-record-id",
  "consent_verified": true,
  "ai_training_consent": true,
  "commercial_generation_consent": true,
  "cultural_metadata": { "tradition": "Gakondo", "expert_review": "pending" },
  "attribution": null
}
```

Only `BICO_OWNED`, `CC0-1.0`, and `CC-BY-4.0` are accepted; CC-BY entries require attribution. Verify commercial and AI-training rights against signed agreements before marking consent true. The validator accepts WAV, FLAC, OGG, and AIFF; checks data-root containment, file format, metadata, duplicate IDs/content, rights fields, and deterministic splits; and streams signal checks and SHA-256 hashing. It does not download or scrape data. Run it with:

```powershell
python -m training.validate_audio_dataset --manifest D:\licensed-audio\manifest.jsonl --data-root D:\licensed-audio --output D:\bicox-data\audio-audited.jsonl
```

Acquire data through documented agreements with Rwandan/Burundian traditional musicians, Kinyarwanda/Kirundi linguists, cultural experts, teachers, choirs, instrumentalists, producers, studios, universities, institutions, and independent artists. Log recording/session IDs, performer and rights-holder releases, commercial AI-training scope, attribution, permitted edits/derivatives, language, region, audio type, annotations, and withdrawal contact in access-controlled records. Do not scrape recordings or place raw consent forms or recordings in source control. Do not treat an audio manifest as training-ready for the current MIDI-only model.

## Train a model version

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r training\requirements.txt
python -m training.prepare_dataset --manifest D:\licensed-data\manifest.jsonl --data-root D:\licensed-data --output D:\bicox-data\prepared.jsonl
python -m training.train_composer --dataset D:\bicox-data\prepared.jsonl --checkpoint models\bicox-v4.1 --model-id bicox-v4.1 --epochs 50 --device cuda
```

`--device cpu` supports small smoke tests; substantial training requires a compatible NVIDIA GPU, CUDA-enabled PyTorch, sufficient VRAM, and a sufficiently large verified corpus. Version presets set model width/context; they do not imply any version is already trained or has the capabilities described in the product roadmap.

Training writes `bicox_config.json`, `model.pt`, `model_manifest.json`, `vocabulary.json`, and `training_metrics.json`. The inference service checks the manifest's model ID and training origin before loading a version. Model outputs carry an ownership status pending dataset license review. Keep checkpoints private and retain their dataset, consent, license, training, and evaluation records.

## Evaluation and limits

The automated validation split reports next-token loss and perplexity. These measure token prediction only; they do not establish lyrical quality, musical originality, cultural authenticity, pronunciation, or professional audio quality. Release requires native-speaker and musician review, copyright review, and audio-quality testing.

The current model generates symbolic notes/drums and a basic WAV rendering. Lyrics generation, phonetics, singing voices, realistic African instrument synthesis, source separation, mixing, and mastering remain separate unimplemented model components. Do not market this prototype as a completed AI music foundation model.

The audio quality check reports sample rate, channels, duration, peak, RMS, clipping, non-finite samples, and silence fraction. It does not score lyrics, pronunciation, melody, cultural authenticity, intelligibility, or copyright similarity, and currently only adds warnings—it does not regenerate or reject a render.

## Protected training operations and human review

With Docker Compose, set a random `BICOX_ADMIN_TOKEN` of at least 32 characters in the deployment secret store before starting the stack. Never commit the token. Open `/admin/training` in the Studio and enter the token; it is checked by the internal inference service and stored only in a short-lived HttpOnly, SameSite=Strict cookie (Secure in production). The inference service does not publish its admin port to the host. Its named feedback volume persists review records. Without a valid token, training-operation endpoints are disabled or return unauthorized.

The internal panel displays model/checkpoint availability, GPU status, and reviewer-queue counts. Training job control, dataset upload/labeling, deployment/rollback, and live training logs are not wired into a job manager; use the reviewed CLI workflows above. Human reviews require the SHA-256 output identifier, reviewer ID, a verified consent record, and 1–100 scores for all listed criteria. Scores below 60 are flagged. A different second reviewer must explicitly accept or reject the record with a reason. Acceptance means preference-research review only; feedback is not automatically included in any training run.

## Account security, credits, and deployment boundary

The current single-host account layer uses PBKDF2-SHA256 password hashes, random opaque sessions (only token hashes are stored), HttpOnly/SameSite=Strict cookies in the Studio, per-account roles, SQLite-backed login/generation throttles, and atomic generation-credit reservations. Free accounts receive 5 credits/month; Pro 100; Premium 180; Platinum 450. Administrators assign plans manually; there is no payment verification. A plan assignment immediately resets the user's balance to that plan's quota. On the first account access or admin account listing in each new UTC calendar month, the balance resets to its full plan quota; unused credits do not roll over. Platform administrator accounts have unlimited generation credits and cannot be assigned a user plan. Each user generation costs one credit per started minute; failed renders are refunded, and abandoned reservations are refunded after two hours on a later generation or deletion request. The configurable single-render service cap defaults to 360 seconds (6 minutes), can be set with `BICOX_MAX_DURATION_SECONDS` from 30 to 3,600 seconds, and the studio further limits user duration to the available credits. The service stores generation timestamps, model, duration, a SHA-256 request fingerprint, rights acknowledgement, terms version, and credit outcome—not submitted lyrics or prompts. Account deletion requires the current password and removes that account's sessions, credits, generation records, ledger, rate-limit keys, and attributable audit entries. A generic deletion event remains; deletion is deferred while a render is active.

The inference API accepts generation only with an account session, available credits, the current terms version (`2027-01-01`), and an explicit rights/consent acknowledgement. Registration is off by default. Provision a user or admin account interactively (passwords are not command-line arguments):

```powershell
docker compose run --rm --no-deps inference python /service/manage_users.py --email studio-admin@example.com --role admin
docker compose run --rm --no-deps inference python /service/manage_users.py --email creator@example.com --role user --plan free
```

For optional public registration, set `BICOX_ALLOW_REGISTRATION=true`; new accounts start on Free. This prototype does not verify email addresses, provide password recovery/MFA, or connect plans to a payment provider. Registration is therefore not suitable for an unrestricted public launch. Monthly quotas are configurable with `BICOX_FREE_CREDITS`, `BICOX_PRO_CREDITS`, `BICOX_PREMIUM_CREDITS`, and `BICOX_PLATINUM_CREDITS`; the generation rate limit is configurable with `BICOX_GENERATIONS_PER_HOUR`. Existing accounts are migrated to Free and reset to the Free quota; administrator balances are retained and treated as unlimited. Copy `.env.example` to an untracked `.env` and replace the administrator secret; keep production secrets in a secret manager. The auth and feedback SQLite databases use named Docker volumes. SQLite throttling and volumes assume one inference service on one host; horizontal scaling requires a shared transactional database and distributed rate limiter.

The separately protected internal admin API can list accounts, assign user plans (`PATCH /v1/admin/accounts/{id}/plan`), list audit events, and adjust balances using predefined support/grant/refund/correction reasons (`GET /v1/admin/accounts`, `GET /v1/admin/audit`, `POST /v1/admin/accounts/{id}/credits`). Plan assignments and credit changes are audited. The account/plan dashboard is at `/admin/training`; these tools do not constitute a payment integration.

The inference service is reachable only on the Compose network, generation itself requires account authentication, and checkpoints are mounted read-only. The Next.js app sends same-origin mutations and sets browser security headers. This does **not** encrypt SQLite or project files at rest; no user projects or generated audio are currently persisted. PostgreSQL, Redis, distributed queues, WebSocket progress, private object storage, automated backups, and multi-node GPU scheduling are not configured. Production storage must use encrypted disks/managed object storage, access policies, backups, key rotation, and tested deletion/retention procedures. TLS must terminate at a trusted production reverse proxy.

No payment processing, subscription entitlements, formal commercial output license, voice upload/clone workflow, voice-consent verification, content moderation classifier, or copyright-similarity detector is implemented. The studio has no trained singing model or artist-similarity evaluation. Do not treat the user's acknowledgement or the symbolic model as legal clearance, a similarity check, a guarantee of originality, or an exclusive copyright grant. Users retain rights in their original submissions; the service only processes them to fulfill a generation request and does not persist the text. The current account terms are a prototype notice, not a substitute for reviewed platform terms.

The current app has no project-saving, section editing/regeneration, stem/MIDI/MP3/FLAC exports, AI lyrics/translation/vocals, mixing/mastering, or payment-backed subscription system.

## Regional music knowledge and studio conditioning

`bicox_models/music_knowledge.json` is the shared, versioned seed catalog used by the studio and local inference service. It organizes genre options by region, lists Rwandan traditions and African instrument families, and gives each instrument profile the fields needed for future rights-cleared research. Missing tunings, techniques, samples, symbolic annotations, and expert review are explicitly marked unavailable; the catalog is not a source of validated performance instructions.

The studio sends selected generation mode, title, language, genres/subgenre, tradition, instruments, mood, scale, meter, song structure, optional user lyrics, vocal configuration and controls, emotional intensity, creativity/originality, instrument intensity, production preference, audio texture, negative style instructions, and optional deterministic generation seed to inference. Apart from the seed, these values condition the symbolic composer's text prompt only. Quick Song, Custom Song, Instrumental, and Beat Generator all use the same symbolic composer and basic WAV renderer; they are not independent generation engines. User lyrics are conditioning text, not generated lyrics or sung audio. No settings enable singing, authentic instrument synthesis, cultural validation, mixing, mastering, or a trained understanding of those musical traditions. Do not add recordings or annotations until rights and practitioner consent are verified.

Prompt conditioning is bounded by half of the selected checkpoint's token context (up to 512 UTF-8 bytes) so generated music retains context room. Longer ideas, lyrics, or combined settings are rejected with a clear error rather than silently truncated. More context requires a separately trained larger-context checkpoint.

Run CPU checks with:

```powershell
python -m unittest discover -s training\tests -v
```
