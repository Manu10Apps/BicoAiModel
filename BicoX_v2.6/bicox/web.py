import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .engine import BicoXEngine, SongRequest


PAGE = r'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>BicoX v2.6 Engine</title>
  <style>
    :root { --ink:#f7f4ec; --muted:#aaa49a; --gold:#d7ad60; --panel:#171916; --line:#34372f; }
    * { box-sizing:border-box; }
    body { margin:0; min-height:100vh; color:var(--ink); font:16px/1.45 Inter,Segoe UI,sans-serif;
      background:radial-gradient(circle at 15% 10%,#4b3d22 0,transparent 25%),linear-gradient(135deg,#111310,#090a09); }
    main { width:min(1120px,calc(100% - 32px)); margin:auto; padding:42px 0; }
    header { display:flex; align-items:end; justify-content:space-between; margin-bottom:28px; }
    h1 { margin:0; font-size:clamp(32px,6vw,64px); letter-spacing:-.05em; line-height:.95; }
    h1 span { color:var(--gold); }
    .status { color:var(--muted); border:1px solid var(--line); border-radius:999px; padding:8px 12px; }
    .grid { display:grid; grid-template-columns:minmax(0,1.15fr) minmax(280px,.85fr); gap:18px; }
    .panel { background:rgba(23,25,22,.94); border:1px solid var(--line); border-radius:20px; padding:22px; }
    label { display:block; margin:16px 0 7px; color:var(--muted); font-size:13px; font-weight:700;
      text-transform:uppercase; letter-spacing:.08em; }
    input, textarea, select { width:100%; color:var(--ink); background:#0d0f0d; border:1px solid var(--line);
      border-radius:10px; padding:12px 13px; outline:none; }
    textarea { min-height:125px; resize:vertical; }
    input:focus, textarea:focus, select:focus { border-color:var(--gold); }
    .row { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
    button { width:100%; margin-top:18px; border:0; border-radius:10px; padding:13px;
      background:var(--gold); color:#17140d; font-weight:800; cursor:pointer; }
    button:disabled { opacity:.55; cursor:wait; }
    #log { white-space:pre-wrap; min-height:290px; color:#d8d4ca; font:13px/1.6 ui-monospace,Consolas,monospace; }
    .chips { display:flex; flex-wrap:wrap; gap:8px; }
    .chip { border:1px solid var(--line); border-radius:999px; padding:8px 10px; cursor:pointer; }
    .chip.on { border-color:var(--gold); background:#322916; }
    audio { width:100%; margin-top:10px; }
    a { color:var(--gold); }
    @media (max-width:760px) { .grid{grid-template-columns:1fr} header{align-items:start;gap:15px} }
  </style>
</head>
<body>
<main>
  <header><h1>BicoX <span>v2.6</span></h1><div class="status" id="status">Checking engine...</div></header>
  <div class="grid">
    <section class="panel">
      <label for="idea">Song idea</label>
      <textarea id="idea">Umugoroba w'amahoro — a warm song about home</textarea>
      <label for="lyrics">Lyrics (optional)</label>
      <textarea id="lyrics" placeholder="[Verse]&#10;..."></textarea>
      <div class="row">
        <div><label for="language">Language code</label>
          <input id="language" list="language-options" value="rw" placeholder="e.g. en, es, hi, rw">
          <datalist id="language-options">
            <option value="rw">Kinyarwanda</option><option value="rn">Kirundi</option>
            <option value="sw">Swahili</option><option value="en">English</option><option value="fr">French</option>
            <option value="es">Spanish</option><option value="pt">Portuguese</option>
            <option value="hi">Hindi</option><option value="ja">Japanese</option>
          </datalist>
        </div>
        <div><label for="style">Tradition</label><select id="style">
          <option value="">None</option><option>ikinimba</option><option>igishakamba</option>
          <option>ibyivugo</option><option>whispered_inanga</option><option>akazehe</option>
          <option>jeliya</option><option>isicathamiya</option><option>taarab</option>
          <option>highlife</option><option>soukous</option>
        </select></div>
      </div>
      <label>Instruments</label>
      <div class="chips" id="instruments">
        <span class="chip" data-value="inanga">Inanga</span><span class="chip" data-value="ingoma">Ingoma</span>
        <span class="chip" data-value="umuduri">Umuduri</span><span class="chip" data-value="iningiri">Iningiri</span>
        <span class="chip" data-value="ikembe">Ikembe</span><span class="chip" data-value="kora">Kora</span>
      </div>
      <div class="row">
        <div><label for="bpm">BPM</label><input id="bpm" type="number" min="40" max="240" placeholder="Auto"></div>
        <div><label for="duration">Seconds (CPU preview)</label><input id="duration" type="number" min="5" max="300" value="5"></div>
      </div>
      <button id="generate">Generate locally</button>
    </section>
    <aside class="panel"><label>Engine output</label><div id="log">Waiting for a generation request.</div></aside>
  </div>
</main>
<script>
const log = document.getElementById('log');
const generateButton = document.getElementById('generate');
let trackingJob = false;
document.querySelectorAll('.chip').forEach(c => c.onclick=()=>c.classList.toggle('on'));
function showFiles(files) {
  log.innerHTML=files.map(f=>`<div><a href="/download/${encodeURIComponent(f)}">Download ${f.split('/').pop()}</a></div>`).join('')+
    files.filter(f=>f.endsWith('_raw.wav')).map(f=>`<audio controls src="/download/${encodeURIComponent(f)}"></audio>`).join('');
}
async function status() {
  try {
    const r=await fetch('/api/status'); const d=await r.json();
    document.getElementById('status').textContent=d.ready?`Weights ready (${d.device})`:'Weights unavailable';
    if (d.active_job && !trackingJob) {
      trackingJob=true;
      generateButton.disabled=true;
      trackJob(d.active_job.id).finally(()=>{trackingJob=false;generateButton.disabled=false;});
    }
  } catch(e) { document.getElementById('status').textContent='Server unreachable'; }
}
async function waitForJob(jobId) {
  let failures = 0;
  while (true) {
    let response, job;
    try {
      response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
      job = await response.json();
      failures = 0;
    } catch(e) {
      failures++;
      if (failures >= 10) throw new Error('Lost connection while waiting for generation.');
      log.textContent = 'Connection interrupted; retrying job status...';
      await new Promise(resolve => setTimeout(resolve, 2000));
      continue;
    }
    if (!response.ok) throw new Error(job.error || 'Could not read generation status.');
    if (job.status === 'failed') throw new Error(job.error || 'Generation failed.');
    if (job.status === 'complete') return job.files;
    const elapsed = Math.floor(job.elapsed_seconds || 0);
    const clock = `${Math.floor(elapsed / 60)}m ${elapsed % 60}s`;
    log.textContent = job.status === 'queued'
      ? 'Queued behind another generation...'
      : `${job.message || 'Generating locally.'}\nElapsed: ${clock}. CPU generation can be very slow.`;
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
}
async function trackJob(jobId) {
  try {
    const files=await waitForJob(jobId);
    showFiles(files);
  } catch(e) {
    log.textContent=e.message;
  }
}
document.getElementById('generate').onclick=async()=>{
  const button=generateButton; button.disabled=true; trackingJob=true;
  log.textContent='Submitting local generation...';
  const selected=[...document.querySelectorAll('.chip.on')].map(c=>c.dataset.value);
  const body={idea:document.getElementById('idea').value,lyrics:document.getElementById('lyrics').value,
    language:document.getElementById('language').value,style:document.getElementById('style').value||null,
    instruments:selected,bpm:document.getElementById('bpm').value||null,
    duration:Number(document.getElementById('duration').value),seed:42};
  try {
    const r=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const d=await r.json();
    if(!r.ok) throw new Error(d.error||'Generation failed');
    await trackJob(d.job_id);
  } catch(e) { log.textContent=e.message; }
  button.disabled=false; trackingJob=false;
};
status();
setInterval(status, 5000);
</script>
</body></html>'''


class BicoXServer(ThreadingHTTPServer):
    def __init__(self, address, handler, acestep_root, lora_dir=None, device="cuda",
                 worker_python=None):
        super().__init__(address, handler)
        self.acestep_root = acestep_root
        self.lora_dir = lora_dir
        self.device = device
        self.worker_python = worker_python or sys.executable
        self.output_dir = Path(tempfile.gettempdir()) / "bicox-v2.6"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.jobs_lock = threading.Lock()
        self.jobs = {}


def ready(server):
    if not server.acestep_root:
        return False
    root = Path(server.acestep_root)
    checkpoints = root / "checkpoints"
    components = (
        "acestep-v15-turbo",
        "vae",
        "Qwen3-Embedding-0.6B",
        "acestep-5Hz-lm-1.7B",
    )
    weight_names = (
        "model.safetensors",
        "model.safetensors.index.json",
        "pytorch_model.bin",
        "pytorch_model.bin.index.json",
        "diffusion_pytorch_model.safetensors",
        "diffusion_pytorch_model.safetensors.index.json",
        "diffusion_pytorch_model.bin",
        "diffusion_pytorch_model.bin.index.json",
    )
    return all(
        (checkpoints / component).is_dir()
        and any((checkpoints / component / name).is_file() for name in weight_names)
        for component in components
    )


def _update_job(server, job_id, **updates):
    with server.jobs_lock:
        server.jobs[job_id].update(updates)


def _worker_stage(line):
    text = line.lower()
    if "attempting to load model" in text:
        return "Loading the main music model."
    if "loading vae" in text or "loading text encoder" in text:
        return "Loading audio and text components."
    if "inferring prompt embeddings" in text or "inferring lyric embeddings" in text:
        return "Encoding the song prompt and lyrics."
    if "generating audio" in text or "dit diffusion" in text:
        return "Running CPU audio diffusion; this is the slowest step."
    if "decod" in text and ("audio" in text or "vae" in text):
        return "Decoding generated audio."
    if "saving" in text or "saved" in text:
        return "Saving and mastering the audio."
    return None


def _run_generation_job(server, job_id, req):
    try:
        with server.lock:
            _update_job(
                server, job_id, status="running", started_at=time.time(),
                message="Starting the local model worker.")
            with tempfile.TemporaryDirectory(prefix="bicox-request-") as work_dir:
                request_file = Path(work_dir) / "request.json"
                result_file = Path(work_dir) / "result.json"
                request_file.write_text(
                    json.dumps(req.__dict__, ensure_ascii=False), encoding="utf-8")
                env = os.environ.copy()
                python_paths = [
                    str(Path(__file__).resolve().parent.parent),
                    str(server.acestep_root),
                ]
                if env.get("PYTHONPATH"):
                    python_paths.append(env["PYTHONPATH"])
                env["PYTHONPATH"] = os.pathsep.join(python_paths)
                command = [
                    server.worker_python, "-m", "bicox.worker",
                    "--acestep-root", str(server.acestep_root),
                    "--out-dir", str(server.output_dir),
                    "--request-file", str(request_file),
                    "--result-file", str(result_file),
                    "--device", server.device,
                ]
                if server.lora_dir:
                    command.extend(["--lora", str(server.lora_dir)])
                completed = subprocess.Popen(
                    command, cwd=server.acestep_root, env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", bufsize=1)
                worker_tail = []
                if completed.stdout is not None:
                    for line in completed.stdout:
                        worker_tail.append(line.rstrip())
                        if len(worker_tail) > 30:
                            worker_tail.pop(0)
                        message = _worker_stage(line)
                        if message:
                            _update_job(server, job_id, message=message)
                return_code = completed.wait()
                if not result_file.is_file():
                    details = "\n".join(worker_tail)[-1200:]
                    raise RuntimeError(
                        f"Generation worker exited with code {return_code}."
                        + (f"\n{details}" if details else ""))
                result = json.loads(result_file.read_text(encoding="utf-8"))
                if return_code or "error" in result:
                    raise RuntimeError(result.get("error", "\n".join(worker_tail)[-1200:]))
                names = [Path(path).name for path in result["files"]]
        _update_job(server, job_id, status="complete", files=names, message="Generation complete.")
    except Exception as exc:
        _update_job(server, job_id, status="failed", error=str(exc), message="Generation failed.")


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            data = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/status":
            with self.server.jobs_lock:
                active_job = next(
                    ((job_id, dict(job)) for job_id, job in self.server.jobs.items()
                     if job.get("status") in {"queued", "running"}),
                    None,
                )
            if active_job:
                active_id, active_data = active_job
                active_data["id"] = active_id
                if active_data.get("status") == "running":
                    active_data["elapsed_seconds"] = max(
                        0, int(time.time() - active_data.get("started_at", time.time())))
            else:
                active_data = None
            self.send_json(200, {
                "ready": ready(self.server),
                "acestep_root": str(self.server.acestep_root),
                "lora": str(self.server.lora_dir) if self.server.lora_dir else None,
                "device": self.server.device,
                "active_job": active_data,
            })
        elif parsed.path.startswith("/api/jobs/"):
            job_id = parsed.path[len("/api/jobs/"):]
            with self.server.jobs_lock:
                stored_job = self.server.jobs.get(job_id)
                job = dict(stored_job) if stored_job is not None else None
            if job is None:
                self.send_json(404, {"error": "Generation job not found."})
            else:
                if job.get("status") == "running":
                    job["elapsed_seconds"] = max(0, int(time.time() - job.get("started_at", time.time())))
                self.send_json(200, job)
        elif parsed.path.startswith("/download/"):
            name = unquote(parsed.path[len("/download/"):])
            path = self.server.output_dir / name
            if not path.is_file() or path.parent != self.server.output_dir:
                self.send_json(404, {"error": "File not found."})
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition", f'inline; filename="{path.name}"')
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_json(404, {"error": "Not found."})

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            data = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()

    def do_POST(self):
        if urlparse(self.path).path != "/api/generate":
            self.send_json(404, {"error": "Not found."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(size).decode("utf-8"))
            idea = str(body.get("idea", "")).strip()
            if not idea:
                raise ValueError("Enter a song idea.")
            if not ready(self.server):
                raise RuntimeError("ACE-Step weights are unavailable. Configure --acestep-root first.")
            req = SongRequest(
                idea=idea,
                lyrics=str(body.get("lyrics") or "[Instrumental]").strip(),
                language=str(body.get("language") or "rw"),
                style=body.get("style") or None,
                instruments=tuple(body.get("instruments") or ()),
                bpm=int(body["bpm"]) if body.get("bpm") else None,
                duration=max(5.0, min(300.0, float(body.get("duration") or 60))),
                seed=int(body.get("seed") or 42),
            )
            job_id = uuid.uuid4().hex
            with self.server.jobs_lock:
                active_job = next(
                    (job for job in self.server.jobs.values()
                     if job.get("status") in {"queued", "running"}),
                    None,
                )
                if active_job is not None:
                    self.send_json(409, {
                        "error": "A generation is already queued or running. Wait for it to finish before starting another."
                    })
                    return
                self.server.jobs[job_id] = {
                    "status": "queued",
                    "created_at": time.time(),
                    "message": f"Waiting to generate {req.duration:g} seconds of audio.",
                }
            thread = threading.Thread(
                target=_run_generation_job, args=(self.server, job_id, req), daemon=True)
            thread.start()
            self.send_json(202, {"job_id": job_id})
        except Exception as exc:
            self.send_json(400 if isinstance(exc, ValueError) else 500, {"error": str(exc)})

    def log_message(self, fmt, *args):
        return


def main():
    parser = argparse.ArgumentParser(description="BicoX v2.6 browser interface")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--acestep-root", default=os.environ.get("ACESTEP_ROOT", ""))
    parser.add_argument("--lora")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--worker-python", default=os.environ.get("BICOX_WORKER_PYTHON"))
    args = parser.parse_args()
    server = BicoXServer(
        (args.host, args.port), Handler, args.acestep_root, args.lora,
        args.device, args.worker_python)
    print(f"BicoX v2.6: http://{args.host}:{args.port}")
    print("ACE-Step ready." if ready(server) else "ACE-Step unavailable: generation will be disabled.")
    server.serve_forever()


if __name__ == "__main__":
    main()
