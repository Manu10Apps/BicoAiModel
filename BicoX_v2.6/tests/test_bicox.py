import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import soundfile as sf
import numpy as np
import pyloudnorm as pyln
import pytest

from bicox.culture import build_caption
from bicox.data import prepare
from bicox.engine import _configure_cpu_generation_timeout, _vocal_language
from bicox.language import check_lyrics, syllables
from bicox.mastering import master, master_file, write_raw_mix


def test_language():
    assert syllables("n’umwana") == ["nu", "mwa", "na"]
    assert check_lyrics("[Verse]\nNdakunda u Rwanda") == []
    assert len(check_lyrics("I want 2")) == 2


def test_caption():
    assert "zither" in build_caption("calm", instruments=("inanga",))
    with pytest.raises(ValueError):
        build_caption("x", instruments=("kazoo",))


def test_master():
    sr = 48000
    t = np.arange(sr * 5) / sr
    x = 0.05 * np.stack([np.sin(2 * np.pi * 220 * t), np.sin(2 * np.pi * 330 * t)], 1)
    y = master(x, sr)
    assert abs(pyln.Meter(sr).integrated_loudness(y) + 14) < 1
    assert np.abs(y).max() <= 10 ** (-1 / 20) + 1e-9
    with pytest.raises(ValueError):
        master(np.zeros((sr, 2)), sr)


def test_consent(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"x")
    (tmp_path / "a.json").write_text(json.dumps({"license": "owned", "performer": "p"}))
    assert "a.wav" in prepare(str(tmp_path), str(tmp_path / "out"))["rejected"]


def test_output_is_48k_stereo(tmp_path):
    sr = 44100
    t = np.arange(sr) / sr
    mono = 0.05 * np.sin(2 * np.pi * 220 * t)
    src = tmp_path / "source.wav"
    raw = tmp_path / "raw.wav"
    final = tmp_path / "final.wav"
    sf.write(src, mono, sr)

    write_raw_mix(str(src), str(raw))
    master_file(str(src), str(final))

    raw_audio, raw_sr = sf.read(raw, always_2d=True)
    final_audio, final_sr = sf.read(final, always_2d=True)
    assert raw_sr == final_sr == 48000
    assert raw_audio.shape[1] == final_audio.shape[1] == 2


def test_performer_split_has_test_set(tmp_path):
    report = prepare(str(tmp_path), str(tmp_path / "out"), val_percent=10, test_percent=10)
    assert set(report) == {"train", "val", "test", "rejected"}


def test_cpu_generation_timeout_has_override(monkeypatch):
    monkeypatch.delenv("ACESTEP_GENERATION_TIMEOUT", raising=False)
    _configure_cpu_generation_timeout("cpu")
    assert os.environ["ACESTEP_GENERATION_TIMEOUT"] == "3600"

    monkeypatch.setenv("ACESTEP_GENERATION_TIMEOUT", "1200")
    _configure_cpu_generation_timeout("cpu")
    assert os.environ["ACESTEP_GENERATION_TIMEOUT"] == "1200"


def test_vocal_language_uses_all_ace_step_codes_and_falls_back_for_rw_rn():
    assert _vocal_language("es") == "es"
    assert _vocal_language("ZH") == "zh"
    assert _vocal_language("rw") == "unknown"
    assert _vocal_language("rn") == "unknown"


def test_web_status_for_missing_engine(tmp_path):
    from bicox.web import BicoXServer, Handler, ready

    server = BicoXServer(("127.0.0.1", 0), Handler, "", None, "cpu")
    try:
        assert ready(server) is False
        assert server.output_dir.is_dir()
    finally:
        server.server_close()


def test_web_status_requires_complete_checkpoints(tmp_path):
    from bicox.web import BicoXServer, Handler, ready

    server = BicoXServer(("127.0.0.1", 0), Handler, str(tmp_path), None, "cpu")
    try:
        assert ready(server) is False
        checkpoints = tmp_path / "checkpoints"
        for component in (
            "acestep-v15-turbo",
            "vae",
            "Qwen3-Embedding-0.6B",
            "acestep-5Hz-lm-1.7B",
        ):
            directory = checkpoints / component
            directory.mkdir(parents=True)
            (directory / "model.safetensors").touch()
        assert ready(server) is True
    finally:
        server.server_close()


def test_web_reports_async_worker_import_failure(tmp_path):
    from bicox.web import BicoXServer, Handler

    root = tmp_path / "acestep"
    checkpoints = root / "checkpoints"
    for component in (
        "acestep-v15-turbo",
        "vae",
        "Qwen3-Embedding-0.6B",
        "acestep-5Hz-lm-1.7B",
    ):
        directory = checkpoints / component
        directory.mkdir(parents=True)
        (directory / "model.safetensors").touch()
    server = BicoXServer(
        ("127.0.0.1", 0), Handler, str(root), device="cpu", worker_python=sys.executable)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        payload = json.dumps({"idea": "A test song"}).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request) as response:
            assert response.status == 202
            job_id = json.loads(response.read())["job_id"]
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{server.server_port}/api/jobs/{job_id}"
            ) as response:
                job = json.loads(response.read())
            if job["status"] in {"complete", "failed"}:
                break
            time.sleep(0.1)
        assert job["status"] == "failed"
        assert "No module named 'acestep'" in job["error"]
        with urllib.request.urlopen(
            f"http://127.0.0.1:{server.server_port}/api/status"
        ) as response:
            assert json.loads(response.read())["ready"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_web_rejects_overlapping_generation(tmp_path):
    from bicox.web import BicoXServer, Handler

    root = tmp_path / "acestep"
    checkpoints = root / "checkpoints"
    for component in (
        "acestep-v15-turbo",
        "vae",
        "Qwen3-Embedding-0.6B",
        "acestep-5Hz-lm-1.7B",
    ):
        directory = checkpoints / component
        directory.mkdir(parents=True)
        (directory / "model.safetensors").touch()
    server = BicoXServer(("127.0.0.1", 0), Handler, str(root), device="cpu")
    server.jobs["existing"] = {"status": "running"}
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        payload = json.dumps({"idea": "A test song"}).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(request)
        assert exc_info.value.code == 409
        assert "already queued or running" in exc_info.value.read().decode("utf-8")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_worker_stage_reports_slow_diffusion():
    from bicox.web import _worker_stage

    assert _worker_stage("[service_generate] DiT diffusion via PyTorch (cpu)") == (
        "Running CPU audio diffusion; this is the slowest step."
    )


def test_cli_accepts_worldwide_language_code(monkeypatch, capsys, tmp_path):
    from bicox import cli, engine

    captured = {}

    class FakeEngine:
        def __init__(self, *args):
            pass

        def generate(self, request):
            captured["language"] = request.language
            return ["song.wav"]

    monkeypatch.setattr(engine, "BicoXEngine", FakeEngine)

    cli.main(["worldwide song", "--acestep-root", str(tmp_path), "--language", "es"])

    assert captured["language"] == "es"
    assert "song.wav" in capsys.readouterr().out
