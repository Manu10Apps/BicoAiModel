# BicoX Studio

Next.js studio UI with a self-hosted Python inference service. It supports native BicoX checkpoints and an optional separately identified ACE-Step 1.5 engine through its local REST API; it does not call a commercial music-generation API.

## Model checkpoint requirement

The repository does **not** include trained BicoX v2.6, v4.0, or v4.1 weights or training datasets. A model version is reported as unavailable until a native BicoX checkpoint is trained and installed. The inference adapter accepts only BicoX checkpoints; it does not label external pretrained weights as BicoX. See [models/README.md](./models/README.md) and [training/README.md](./training/README.md) for checkpoint and dataset requirements.

Place approved model checkpoints in `models/bicox-v2.6`, `models/bicox-v4.0`, and/or `models/bicox-v4.1`. Native composer checkpoints contain `bicox_config.json` and `model.pt`. The service never downloads BicoX weights.

## Optional ACE-Step 1.5 local engine

The supplied ACE-Step portable archive contains its application/runtime, not the music-model checkpoint files. Its own installer fetches model files separately on startup. The ACE-Step code license and published model card declare MIT; verify the terms for any exact model variant before deployment. ACE-Step remains an external, separately attributed engine—not a BicoX-trained model. Generated output metadata identifies the engine and upstream model card.

ACE-Step's installation guide lists Python 3.11–3.12 and about 10 GB for core model files; it supports CPU mode but recommends a GPU. This workstation has an Intel i5-1235U and Iris Xe integrated graphics, no NVIDIA GPU, and Python 3.14 as its system interpreter. Use the archive's embedded Python runtime and expect CPU generation latency to be unbenchmarked and potentially high. No model files are bundled in this repository or the supplied archive, and this integration does not download them automatically.

1. Extract the provided ACE-Step archive and start its local REST API on port `8002` (the BicoX service uses `8001`). Do not use the packaged batch launcher for this setup: it defaults to port `8001` and enables startup update checks. From the extracted runtime folder, start the embedded Python API directly:

   ```powershell
   $env:ACESTEP_INIT_LLM = 'false'
   & .\python_embeded\python.exe .\acestep\api_server.py --host 127.0.0.1 --port 8002
   ```

   This disables the optional language model, not the DiT music model. Keep the API bound to localhost. If you configure `ACESTEP_API_KEY`, set the same value as `BICOX_ACE_STEP_API_KEY` for the BicoX inference process.
2. Set `BICOX_ACE_STEP_URL=http://127.0.0.1:8002`, `BICOX_ACE_STEP_DIT_MODEL=acestep-v15-turbo`, and `BICOX_ACE_STEP_API_KEY` to the same private key for the BicoX inference process. The model selector reports ACE-Step available only when its API is reachable and the requested DiT is loaded.
3. Use **ACE-Step 1.5 · Turbo (local licensed model)** in the studio. BicoX submits one track at a time, polls ACE-Step's local job API, and returns its WAV; it does not fall back silently to the symbolic BicoX composer.

For Docker Compose, the inference container cannot use its own `127.0.0.1` to reach a host-run ACE-Step process. Set `BICOX_ACE_STEP_URL` to a host-reachable address, bind ACE-Step only as needed for that private connection, set a strong API key, and restrict it with the host firewall. Do not expose the model API publicly.

## Start the GPU-backed application

Install Docker with the NVIDIA Container Toolkit and a supported NVIDIA GPU, add the private checkpoints under `models/`, then run:

```powershell
docker compose up --build
```

Open `http://localhost:3000`. The studio shows model availability and inference-device status. It returns a clear error if a checkpoint is missing or cannot be loaded.

For the web UI alone, run `npm install` and `npm run dev`. Without either a configured ACE-Step service or a native BicoX checkpoint, the UI is available, but generation is intentionally unavailable.

## Deploying on Railway

The root `Dockerfile` runs only the Next.js studio. Deploy the Python API as a separate Railway service using `inference/Dockerfile`; it binds to Railway's `PORT` (defaulting to `8001` for Docker Compose). On the studio service, set `BICOX_INFERENCE_URL` to the inference service's private-network URL, including its assigned port, for example `http://<inference-private-host>:8080`. Do not point it at the studio's own `PORT`.

To allow account creation, set `BICOX_ALLOW_REGISTRATION=true` on the inference service. It remains disabled by default. Mount persistent storage at `/auth` and set `BICOX_AUTH_DATABASE=/auth/accounts.sqlite3` so accounts survive service redeploys. After both services are running, `/api/auth/config` should return `200`; `/api/models` should no longer report that the inference service is not running.

## Inference service (local development)

For local Python development, use a virtual environment and install a PyTorch build matching your CPU/GPU before the service requirements. From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install torch
python -m pip install -r inference\requirements.txt
python -m uvicorn main:app --app-dir inference --host 127.0.0.1 --port 8001
```

Set `BICOX_MODEL_ROOT` to the directory containing the checkpoint folders if you are not using the default `models/` path. The Next.js server proxies to `http://127.0.0.1:8001` by default; set `BICOX_INFERENCE_URL` to change this server-side URL.

## Account creation and password recovery

The sign-in form includes account creation when `BICOX_ALLOW_REGISTRATION=true`. Email password recovery is enabled only when the inference service has `BICOX_PUBLIC_URL`, `BICOX_SMTP_HOST`, and `BICOX_SMTP_FROM` configured. Set `BICOX_SMTP_PORT` to `587` for STARTTLS or `465` for implicit TLS; configure both `BICOX_SMTP_USERNAME` and `BICOX_SMTP_PASSWORD` when the mail server requires authentication. For Docker Compose, put these settings in the untracked `.env` file used by Compose. For local inference, set them in the environment that starts Uvicorn. Never commit mail credentials.

Reset messages contain a one-time link that expires after 30 minutes. Reset tokens are stored hashed, and completing a reset revokes the account’s existing sessions. Recovery requests intentionally return the same response whether or not an account exists.

The native symbolic composer emits note/drum events and renders them with a basic local synthesizer. It does not generate vocals or professional instrument timbres. The synchronous WAV service currently accepts songs from 30 seconds through 1 hour; GPU memory, model context limits, and generation time remain practical constraints. For production, long-running generation should move to an authenticated job queue with progress events and object storage.

## Train the first BicoX component

See [training/README.md](./training/README.md) for the rights-verified MIDI manifest, preparation, training, evaluation, and GPU instructions. No song dataset is included, so a meaningful BicoX checkpoint cannot be trained until BICO MUSIC supplies legally authorized MIDI examples and consent records.

## Verification

```powershell
npm run build
npm run test:inference
npm run test:composer
```

Tests exercise checkpoint discovery, missing-model errors, rights-validated MIDI preparation, CPU training, symbolic generation, and WAV rendering. They do not claim to validate professional music quality; that requires trained weights and human evaluation.
