# BicoX Studio foundation

This repository contains the BicoX Studio web app and API under
`bicox-studio/`. The root `Dockerfile` builds both services together so
Railway can deploy from the repository root without restoring unrelated model
source files.

## What is implemented

- Responsive song-generation studio UI with prompt, lyrics, language, genre,
  mood, voice, tempo, duration, and instrument controls.
- FastAPI request/status contract for a separately deployed BicoX inference
  engine. Generation requests are strictly validated.
- A working eight-bar procedural instrumental preview endpoint, returned as a
  playable/downloadable stereo WAV. Tempo and selected instrument families
  affect the arrangement; the sounds are generic synthesis, not authentic
  instrument recordings. The studio labels this preview as non-AI and keeps it
  distinct from trained-model inference.
- Clear unavailable-model behavior: no generated audio is faked or presented
  as trained-model output. The AI generation API returns `503 model_not_ready`
  until a BicoX engine is explicitly injected.
- An injectable async engine protocol and focused API contract tests.

## Model and rights status

No trained BicoX model, training dataset, GPU worker, or generated audio is
included in the repository. The procedural preview is basic synthesized audio,
not a trained model and not a substitute for full music generation. The
GroovaMusic ZIP is **not** used by this project: its included
license limits the materials to non-commercial academic research and prohibits
production deployment, hosted generation APIs, and website generation.

The reference guide calls for an independently trained model and rights-cleared
data. Before public generation is enabled, BICO MUSIC must acquire documented
training, voice, and commercial-generation rights; provision dedicated GPU
inference/training infrastructure; train and evaluate BicoX; and implement a
production engine conforming to `api/app/engine.py`. Do not advertise model
capabilities until evaluation supports them.

## Run locally

### API

```powershell
cd bicox-studio/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
python -m unittest discover -s tests -v
```

The API status is available at `http://localhost:8000/api/v1/model/status`.
It reports `not_ready` until an engine is provided by the deployment.

### Web app

```powershell
cd bicox-studio/web
npm install
npm run dev
```

With the API running on port 8000, Next.js proxies `/api/v1/*` to it. Open
`http://localhost:3000`.

## Railway deployment

Deploy this repository with the service root directory set to the repository
root (the default). Railway auto-detects the root `Dockerfile`; no `uv.lock` or
unrelated model source is required. The container runs the Next.js site on
Railway's `PORT` and the private FastAPI service on `127.0.0.1:8000`; the site
proxies API requests internally. Check `/api/v1/health` to verify the app/API
connection.

The procedural preview works after deployment. Full BicoX model generation
still returns an explicit unavailable status until a trained model engine is
deployed.

## Production boundary

The API's in-memory engine injection is a model integration seam, not a
production job queue. Production requires authenticated users, persistent
projects and job state, a durable queue, private object storage, rate/credit
limits, audit/deletion controls, secure GPU workers, and load/security testing.
Those are intentionally not represented as implemented here.
