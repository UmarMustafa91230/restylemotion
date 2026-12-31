"""
tests/test_latentsync.py – LatentSync integration: the client and the lip_sync stage of an advertisement.

The real Kaggle API is NOT contacted. A small stand-in server runs on localhost and is called over
real HTTP (multipart upload, X-API-Key, MP4 download), so the client code runs unchanged. The stand-in
does no lip-sync: it returns the uploaded video with the uploaded audio muxed in (LatentSync also
returns a video that carries the audio), which is enough to check requests, validation, timing,
fallback and the single audio track of the final advertisement.
Run:  cd restylemotion-api && ..\\.venv\\Scripts\\python -m pytest tests/test_latentsync.py -v
"""
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

import ad_media
import latentsync_client as ls
from media import ffmpeg_exe, probe_duration
from tests.test_ad_jobs import H, env, sample_video, sample_voice, submit, wait  # noqa: F401  (fixtures)

KEY = "test-latentsync-key-123"


class StandIn:
    """Local server with the same shape as the Kaggle API: GET /health, POST /lipsync (video + audio)."""

    def __init__(self):
        self.calls, self.health_calls = [], 0
        self.health_body = {"status": "ok", "gpu_available": True, "checkpoints_available": True}
        self.mode = "ok"            # ok | html | error | short
        self.fail_on: set[int] = set()   # request numbers (1-based) answered with HTTP 500
        self.busy_posts = 0              # this many uploads are refused first with HTTP 429 (GPU busy)
        self.free_after_health = None    # health reports busy until this many health calls were made
        self.tmp = tempfile.mkdtemp(prefix="standin_")
        app = FastAPI()

        @app.get("/health")
        def health(x_api_key: str = Header(None)):
            self.health_calls += 1
            if x_api_key != KEY:
                raise HTTPException(401, "bad key")
            if self.free_after_health is not None:
                return {**self.health_body, "busy": self.health_calls < self.free_after_health}
            return self.health_body

        @app.post("/lipsync")
        async def lipsync(video: UploadFile = File(...), audio: UploadFile = File(...),
                          x_api_key: str = Header(None)):
            if x_api_key != KEY:
                raise HTTPException(401, f"bad key {x_api_key}")
            if self.busy_posts > 0:
                self.busy_posts -= 1
                raise HTTPException(429, "GPU busy")
            n = len(self.calls) + 1
            v = os.path.join(self.tmp, f"in_{n}.mp4")
            a = os.path.join(self.tmp, f"in_{n}.wav")
            with open(v, "wb") as f:
                f.write(await video.read())
            with open(a, "wb") as f:
                f.write(await audio.read())
            self.calls.append({"video": v, "audio": a, "video_name": video.filename,
                               "video_seconds": probe_duration(v), "audio_seconds": probe_duration(a)})
            if self.mode == "html":
                return HTMLResponse("<html>tunnel offline</html>")
            if self.mode == "error" or n in self.fail_on:
                raise HTTPException(500, "No face detected in the video")
            out = os.path.join(self.tmp, f"out_{n}.mp4")
            extra = ["-t", "0.4"] if self.mode == "short" else ["-shortest"]
            ok, err = ad_media.run(["-i", v, "-i", a, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
                                    "-pix_fmt", "yuv420p", "-c:a", "aac", *extra, out])
            assert ok, err
            return FileResponse(out, media_type="video/mp4")

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        t0 = time.time()
        while not self.server.started and time.time() - t0 < 15:
            time.sleep(0.05)
        self.url = f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=10)
        shutil.rmtree(self.tmp, ignore_errors=True)


@pytest.fixture
def api(monkeypatch):
    s = StandIn()
    monkeypatch.setenv("LATENTSYNC_API_URL", s.url)
    monkeypatch.setenv("LATENTSYNC_API_KEY", KEY)
    monkeypatch.setenv("LATENTSYNC_TIMEOUT", "120")
    monkeypatch.setenv("LATENTSYNC_FALLBACK", "true")
    for name in ("LATENTSYNC_ENDPOINT", "LATENTSYNC_VIDEO_FIELD", "LATENTSYNC_AUDIO_FIELD"):
        monkeypatch.delenv(name, raising=False)
    ls.reset_cache()
    yield s
    s.stop()
    ls.reset_cache()


@pytest.fixture
def lip_env(env, api, monkeypatch):
    """The advertisement test environment with lip-sync turned on and pointed at the stand-in."""
    monkeypatch.setenv("LATENTSYNC_ENABLED", "true")
    return (*env, api)


@pytest.fixture(scope="session")
def wav(tmp_path_factory):
    p = tmp_path_factory.mktemp("wav") / "speech.wav"
    ok, err = ad_media.run(["-f", "lavfi", "-i", "sine=frequency=300:duration=2", "-ar", "16000", "-ac", "1", str(p)])
    assert ok, err
    return str(p)


def audio_streams(path: str) -> int:
    r = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True)
    return r.stderr.decode(errors="ignore").count("Audio:")


# ── 1. health ─────────────────────────────────────────────────────────────────

def test_health_reports_api_gpu_and_checkpoints_and_is_cached(api):
    h = ls.health()
    assert h["ok"] and h["api"] and h["gpu"] is True and h["checkpoints"] is True
    ls.health(), ls.health()
    assert api.health_calls == 1           # cached, not requested again
    ls.health(force=True)
    assert api.health_calls == 2


def test_health_fails_without_gpu_or_checkpoints(api):
    api.health_body = {"status": "ok", "gpu_available": False, "checkpoints_available": True}
    h = ls.health(force=True)
    assert not h["ok"] and h["api"] and "GPU" in h["detail"]
    api.health_body = {"status": "ok", "gpu": {"available": True}, "checkpoints": {"unet": True, "whisper": False}}
    h = ls.health(force=True)
    assert not h["ok"] and "checkpoints" in h["detail"]


COLAB_HEALTH = {"status": "online", "service": "LatentSync 1.5", "cuda_available": True, "gpu": "Tesla T4",
                "busy": False}


def test_health_reads_the_colab_answer(api):
    """The live Colab API reports the card's name under "gpu"; that is a name, not "no GPU"."""
    api.health_body = dict(COLAB_HEALTH)
    h = ls.health(force=True)
    assert h["ok"] and h["api"] and h["gpu"] is True and h["gpu_name"] == "Tesla T4" and h["busy"] is False
    api.health_body = {**COLAB_HEALTH, "cuda_available": False, "gpu": None}
    h = ls.health(force=True)
    assert not h["ok"] and h["gpu"] is False and "GPU" in h["detail"]
    api.health_body = {**COLAB_HEALTH, "busy": True}
    h = ls.health(force=True)
    assert h["ok"] and h["busy"] is True and "busy" in h["detail"]


def test_waiting_for_a_busy_gpu_only_repeats_the_health_check(api, monkeypatch):
    monkeypatch.setattr(ls, "BUSY_POLL", 0.05)
    api.health_body = dict(COLAB_HEALTH)
    api.free_after_health = 3
    waits = []
    h = ls.wait_until_free(max_wait=10, on_wait=waits.append)
    assert h["ok"] and h["busy"] is False and api.health_calls == 3 and len(waits) == 2 and not api.calls
    api.free_after_health = 10 ** 6                      # never free: give up after the limit
    ls.reset_cache()
    h = ls.wait_until_free(max_wait=0.2)
    assert h["ok"] and h["busy"] is True and not api.calls


def test_health_wrong_key_and_unreachable(api, monkeypatch):
    monkeypatch.setenv("LATENTSYNC_API_KEY", "wrong-key-999")
    h = ls.health(force=True)
    assert not h["ok"] and "rejected" in h["detail"] and "wrong-key-999" not in str(h)
    monkeypatch.setenv("LATENTSYNC_API_KEY", KEY)
    monkeypatch.setenv("LATENTSYNC_API_URL", "http://127.0.0.1:9")
    h = ls.health(force=True)
    assert not h["ok"] and not h["api"] and "could not be reached" in h["detail"]


def test_configuration_is_validated_before_any_request(api, monkeypatch, sample_video, wav, tmp_path):
    monkeypatch.setenv("LATENTSYNC_API_KEY", "")
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "config" and not api.calls
    monkeypatch.setenv("LATENTSYNC_API_KEY", KEY)
    monkeypatch.setenv("LATENTSYNC_API_URL", "ftp://example")
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "config"


# ── 2. authenticated upload ───────────────────────────────────────────────────

def test_authenticated_upload_returns_a_valid_mp4(api, sample_video, wav, tmp_path):
    out = ls.lip_sync(sample_video, wav, str(tmp_path / "out"))
    assert os.path.dirname(out) == str(tmp_path / "out") and out.endswith(".mp4")
    assert (probe_duration(out) or 0) > 1.5
    assert len(api.calls) == 1 and api.calls[0]["audio_seconds"] == pytest.approx(2.0, abs=0.1)
    assert os.listdir(tmp_path / "out") == [os.path.basename(out)]   # no temporary files left
    out2 = ls.lip_sync(sample_video, wav, str(tmp_path / "out"))
    assert out2 != out                                                # unique file names


def test_wrong_key_is_rejected_and_never_shown(api, monkeypatch, sample_video, wav, tmp_path, capsys):
    monkeypatch.setenv("LATENTSYNC_API_KEY", "wrong-key-999")
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "rejected" and e.value.service_down
    assert "wrong-key-999" not in str(e.value) and "wrong-key-999" not in capsys.readouterr().out
    assert os.listdir(tmp_path) == []


def test_invalid_response_is_rejected_and_cleaned_up(api, sample_video, wav, tmp_path):
    api.mode = "html"
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "invalid_output" and os.listdir(tmp_path) == []
    api.mode = "error"
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "failed" and "No face detected" in str(e.value) and not e.value.service_down
    assert len(api.calls) == 2 and os.listdir(tmp_path) == []        # one request each, no retry


def test_unreachable_api_and_timeout(api, monkeypatch, sample_video, wav, tmp_path):
    monkeypatch.setenv("LATENTSYNC_API_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("LATENTSYNC_ENDPOINT", "/lipsync")
    monkeypatch.setenv("LATENTSYNC_VIDEO_FIELD", "video")
    monkeypatch.setenv("LATENTSYNC_AUDIO_FIELD", "audio")
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "unavailable" and e.value.service_down and os.listdir(tmp_path) == []


def test_busy_refusal_is_its_own_kind(api, sample_video, wav, tmp_path):
    api.busy_posts = 1
    with pytest.raises(ls.LatentSyncError) as e:
        ls.lip_sync(sample_video, wav, str(tmp_path))
    assert e.value.kind == "busy" and not e.value.service_down and os.listdir(tmp_path) == [] and not api.calls


# ── 3–5, 7. speaking and silent scenes in one advertisement ───────────────────

def test_only_speaking_clips_are_lip_synced(lip_env):
    client, calls, store, _, api = lip_env
    # Draft test clips are 2 s each with a 0.5 s crossfade; the test voice is 4 s long, so the voice
    # is heard during clips 1–3 and clips 4–5 are silent.
    r = submit(client, voice_script="The new summer collection. Try it today.")
    job_id = r.json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "completed", s
    assert s["progress"]["percent"] == 100
    assert s["stages"]["lip_sync"]["status"] == "completed" and "1, 2, 3" in s["stages"]["lip_sync"]["detail"]
    assert [c["lip_sync"]["status"] for c in s["clips"]] == ["synced", "synced", "synced", "skipped", "skipped"]
    assert s["final"]["lip_synced"] == [1, 2, 3] and s["final"]["voiceover"] is True

    assert len(api.calls) == 3 and api.health_calls == 1      # three uploads, one health check
    assert len(calls.calls) == 5                              # Wan generated each clip once, nothing redone
    for c in api.calls:                                       # each upload: one clip + its own 2 s of voice
        assert c["video_seconds"] == pytest.approx(2.0, abs=0.15)
        assert c["audio_seconds"] == pytest.approx(c["video_seconds"], abs=0.1)

    d = store.job_dir(job_id)
    final = d / store.get(job_id)["final"]["file"]
    assert audio_streams(str(final)) == 1                     # the voice-over is in the video exactly once
    assert probe_duration(str(final)) == pytest.approx(5 * 2.0 - 4 * 0.5, abs=0.3)   # timing unchanged
    left = sorted(p.name for p in (d / "assembly").iterdir())
    assert not [n for n in left if n.startswith("voiceseg_") or n.endswith(".part") or ".tmp." in n]
    assert len([n for n in left if n.startswith("lipsync_")]) == 3

    # Re-assembling reuses the lip-synced clips: no new inference request.
    assert client.post(f"/api/ads/{job_id}/assemble", headers=H).status_code == 200
    assert wait(client, job_id)["status"] == "completed"
    assert len(api.calls) == 3

    # Regenerating a silent clip does not send anything to the lip-sync API either.
    assert client.post(f"/api/ads/{job_id}/clips/5/regenerate", headers=H).status_code == 200
    s = wait(client, job_id)
    assert s["status"] == "completed" and len(api.calls) == 3 and s["final"]["lip_synced"] == [1, 2, 3]


def test_advert_without_voice_never_calls_the_api(lip_env):
    client, _, _, _, api = lip_env
    s = wait(client, submit(client).json()["job_id"])
    assert s["status"] == "completed" and s["stages"]["lip_sync"]["status"] == "skipped"
    assert not api.calls and api.health_calls == 0
    assert all(c["lip_sync"] is None for c in s["clips"])


def test_lip_sync_disabled_keeps_the_old_behaviour(lip_env, monkeypatch):
    client, _, _, _, api = lip_env
    monkeypatch.setenv("LATENTSYNC_ENABLED", "false")
    s = wait(client, submit(client, voice_script="Try it today.").json()["job_id"])
    assert s["status"] == "completed" and s["stages"]["lip_sync"]["status"] == "skipped"
    assert s["final"]["voiceover"] is True and not api.calls and api.health_calls == 0


# ── 6. failure and fallback ───────────────────────────────────────────────────

def test_api_down_falls_back_to_original_clips(lip_env, monkeypatch):
    client, _, store, _, api = lip_env
    monkeypatch.setenv("LATENTSYNC_API_URL", "http://127.0.0.1:9")
    ls.reset_cache()
    job_id = submit(client, voice_script="The new summer collection. Try it today.").json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "completed", s                       # the advertisement is still delivered
    assert s["stages"]["lip_sync"]["status"] == "failed" and s["final"]["lip_synced"] == []
    assert s["final"]["voiceover"] is True and s["final"]["video_url"]
    assert any("Lip-sync was not applied" in n for n in s["notices"])
    assert not api.calls
    assert audio_streams(str(store.job_dir(job_id) / store.get(job_id)["final"]["file"])) == 1


def test_one_failed_clip_keeps_its_original_and_the_rest_are_synced(lip_env):
    client, _, _, _, api = lip_env
    api.fail_on = {2}
    s = wait(client, submit(client, voice_script="The new summer collection. Try it today.").json()["job_id"])
    assert s["status"] == "completed"
    assert [c["lip_sync"]["status"] for c in s["clips"]][:3] == ["synced", "failed", "synced"]
    assert s["final"]["lip_synced"] == [1, 3] and len(api.calls) == 3      # clip 2 was not retried
    assert any("clip 2" in n for n in s["notices"])


def test_busy_gpu_is_waited_for_and_the_refused_clip_is_sent_once_more(lip_env, monkeypatch):
    client, _, _, _, api = lip_env
    monkeypatch.setattr(ls, "BUSY_POLL", 0.05)
    api.health_body = dict(COLAB_HEALTH)
    api.busy_posts = 1                                          # the first upload is refused: GPU busy
    s = wait(client, submit(client, voice_script="The new summer collection. Try it today.").json()["job_id"])
    assert s["status"] == "completed" and s["final"]["lip_synced"] == [1, 2, 3]
    assert len(api.calls) == 3                                  # three inferences, none repeated


def test_gpu_that_stays_busy_falls_back(lip_env, monkeypatch):
    client, _, _, _, api = lip_env
    monkeypatch.setattr(ls, "BUSY_POLL", 0.05)
    monkeypatch.setenv("LATENTSYNC_BUSY_WAIT", "0.3")
    api.health_body = {**COLAB_HEALTH, "busy": True}
    s = wait(client, submit(client, voice_script="The new summer collection. Try it today.").json()["job_id"])
    assert s["status"] == "completed" and s["final"]["lip_synced"] == [] and not api.calls
    assert s["final"]["voiceover"] is True and any("busy" in n for n in s["notices"])


def test_unusable_output_is_not_used(lip_env):
    client, _, _, _, api = lip_env
    api.mode = "short"                                          # returns 0.4 s for a 2 s clip
    s = wait(client, submit(client, voice_script="The new summer collection. Try it today.").json()["job_id"])
    assert s["status"] == "completed" and s["final"]["lip_synced"] == []
    assert all(c["lip_sync"]["status"] == "failed" for c in s["clips"][:3])


def test_without_fallback_the_job_waits_and_can_be_retried(lip_env, monkeypatch):
    client, _, _, _, api = lip_env
    monkeypatch.setenv("LATENTSYNC_FALLBACK", "false")
    api.mode = "error"
    job_id = submit(client, voice_script="The new summer collection. Try it today.").json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "needs_attention" and s["stages"]["lip_sync"]["status"] == "failed"
    assert s["final"]["video_url"] is None                     # not completed without the final video
    api.mode = "ok"
    assert client.post(f"/api/ads/{job_id}/assemble", headers=H).status_code == 200
    s = wait(client, job_id)
    assert s["status"] == "completed" and s["final"]["lip_synced"] == [1, 2, 3]


# ── backend health route / no secrets ─────────────────────────────────────────

def test_health_route_has_no_secrets(lip_env):
    client, _, _, _, api = lip_env
    body = client.get("/api/ads/lipsync/health").json()
    assert body["enabled"] and body["ok"] and body["gpu"] is True and body["checkpoints"] is True
    assert KEY not in str(body) and api.url not in str(body)
    api.health_body = dict(COLAB_HEALTH)
    body = client.get("/api/ads/lipsync/health?force=true").json()
    assert body["reachable"] and body["cuda_available"] is True and body["gpu_name"] == "Tesla T4"
    assert body["busy"] is False and body["error"] is None and body["fallback"] is True
    assert KEY not in str(body) and api.url not in str(body)


def test_health_route_explains_an_expired_address(lip_env, monkeypatch):
    client, _, _, _, api = lip_env
    monkeypatch.setenv("LATENTSYNC_API_URL", api.url + "/gone")     # /gone/health -> 404, like a dead tunnel
    body = client.get("/api/ads/lipsync/health?force=true").json()
    assert body["enabled"] and not body["reachable"] and not body["ok"]
    assert "LATENTSYNC_API_URL" in body["error"] and api.url not in str(body) and KEY not in str(body)


def test_old_jobs_without_the_stage_still_load(lip_env):
    client, _, store, _, _ = lip_env
    job_id = submit(client).json()["job_id"]
    wait(client, job_id)
    store.update(job_id, lambda r: r["stages"].pop("lip_sync"))
    s = client.get(f"/api/ads/{job_id}/status", headers=H).json()
    assert s["progress"]["percent"] == 100 and s["stages"]["lip_sync"]["status"] == "skipped"
