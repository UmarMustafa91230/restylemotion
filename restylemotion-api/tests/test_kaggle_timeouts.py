"""
tests/test_kaggle_timeouts.py
Fake gradio clients only – never touches the real Kaggle / Hugging Face servers.
Run:  cd restylemotion-api && ..\\.venv\\Scripts\\python -m pytest tests/test_kaggle_timeouts.py -v
"""
import time
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest

import kaggle_client

_pool = ThreadPoolExecutor(max_workers=4)


class FakeClient:
    """Mimics gradio_client.Client.submit(): returns a real Future, like gradio's Job."""
    instances = []

    def __init__(self, url, behaviour):
        self.url = url
        self.behaviour = behaviour
        FakeClient.instances.append(self)

    def submit(self, *args, api_name=None):
        fut = _pool.submit(self.behaviour)
        orig_cancel = fut.cancel
        fut.cancelled_called = False
        def cancel():
            fut.cancelled_called = True
            return orig_cancel()
        fut.cancel = cancel
        FakeClient.last_job = fut
        return fut


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    """Install a fake client factory. Returns (set_behaviour, calls)."""
    FakeClient.instances = []
    calls = {"n": 0}
    state = {}

    def run():
        calls["n"] += 1
        return state["fn"](calls["n"])

    monkeypatch.setattr(kaggle_client, "client_factory", lambda url: FakeClient(url, run))
    monkeypatch.setattr(kaggle_client, "RETRY_DELAY", 0.1)
    monkeypatch.setenv("KAGGLE_URL", "https://fake-tryon.gradio.live")
    monkeypatch.setenv("KAGGLE_VIDEO_URL", "https://fake-video.gradio.live")
    monkeypatch.chdir(tmp_path)  # outputs/ goes to tmp

    import ai_video, kaggle_tryon
    ai_video.reset_client(); kaggle_tryon.reset_client()
    monkeypatch.setattr(ai_video, "_reencode", lambda src, dst: False)  # no ffmpeg in tests
    monkeypatch.setattr(ai_video, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(kaggle_tryon, "OUT_DIR", str(tmp_path))

    img = tmp_path / "in.jpg"; img.write_bytes(b"x")
    out = tmp_path / "remote_result.mp4"; out.write_bytes(b"video")

    def set_behaviour(fn):
        state["fn"] = fn
    return set_behaviour, calls, str(img), str(out)


# 1. Slow but successful call (15 s) – must wait, not time out ─────────────────

def test_slow_call_waits_and_returns_file(fake):
    set_b, calls, img, out = fake
    set_b(lambda n: (time.sleep(15), out)[1])
    import ai_video
    t0 = time.monotonic()
    path = ai_video.run_ai_video(img, "prompt", 3)
    assert time.monotonic() - t0 >= 15
    assert calls["n"] == 1
    assert open(path, "rb").read() == b"video"


# 2. Timeout on first call, success on second – retried exactly once ──────────

def test_timeout_then_success_retries_once(fake):
    set_b, calls, img, out = fake
    def fn(n):
        if n == 1:
            raise httpx.ReadTimeout("The read operation timed out")
        return out
    set_b(fn)
    import ai_video
    path = ai_video.run_ai_video(img, "prompt", 3)
    assert calls["n"] == 2
    assert len(FakeClient.instances) == 2  # cached client discarded and rebuilt
    assert open(path, "rb").read() == b"video"


def test_tryon_ssl_handshake_then_success(fake):
    set_b, calls, img, out = fake
    def fn(n):
        if n == 1:
            raise httpx.ConnectTimeout("_ssl.c:993: The handshake operation timed out")
        return out
    set_b(fn)
    import kaggle_tryon
    path = kaggle_tryon.run_tryon(img, img, "upper", "shirt")
    assert calls["n"] == 2
    assert path.endswith(".png")


# 3. ZeroGPU quota – must NOT retry ────────────────────────────────────────────

def test_quota_error_not_retried(fake):
    set_b, calls, img, out = fake
    def fn(n):
        raise Exception("You have exceeded your ZeroGPU quota (60s requested vs. 0s left).")
    set_b(fn)
    import ai_video
    with pytest.raises(RuntimeError) as ei:
        ai_video.run_ai_video(img, "prompt", 3)
    assert calls["n"] == 1
    msg = str(ei.value)
    assert msg.startswith("The free GPU quota for AI video is used up.")
    assert "exceeded your ZeroGPU quota" in msg  # real cause shown after friendly text


# 4. Connection error every time – retry once, then friendly message ──────────

def test_connection_error_always_retries_once_then_fails(fake):
    set_b, calls, img, out = fake
    def fn(n):
        raise httpx.ConnectError("Could not fetch config for https://fake-video.gradio.live")
    set_b(fn)
    import ai_video
    with pytest.raises(RuntimeError) as ei:
        ai_video.run_ai_video(img, "prompt", 3)
    assert calls["n"] == 2
    msg = str(ei.value)
    assert msg.startswith("The AI video server is not reachable.")
    assert "Details: ConnectError: Could not fetch config" in msg
    assert len(msg) < 400


# Extra: overall limit → job cancelled, clear timeout, no retry ────────────────

def test_overall_limit_cancels_job(fake, monkeypatch):
    set_b, calls, img, out = fake
    set_b(lambda n: (time.sleep(3), out)[1])
    import ai_video
    monkeypatch.setattr(ai_video, "AI_VIDEO_LIMIT", 1)
    with pytest.raises(TimeoutError) as ei:
        ai_video.run_ai_video(img, "prompt", 3)
    assert "was cancelled" in str(ei.value)
    assert FakeClient.last_job.cancelled_called
    assert calls["n"] == 1


def test_client_rebuilt_when_env_url_changes(fake, monkeypatch):
    set_b, calls, img, out = fake
    set_b(lambda n: out)
    import ai_video
    ai_video.run_ai_video(img, "p", 3)
    ai_video.run_ai_video(img, "p", 3)
    assert len(FakeClient.instances) == 1  # cached
    monkeypatch.setenv("KAGGLE_VIDEO_URL", "https://new-link.gradio.live")
    ai_video.run_ai_video(img, "p", 3)
    assert len(FakeClient.instances) == 2
    assert FakeClient.instances[-1].url == "https://new-link.gradio.live"


def test_real_client_gets_long_timeouts(monkeypatch):
    t = kaggle_client.HTTPX_TIMEOUT
    assert (t.connect, t.read, t.write, t.pool) == (60, 900, 120, 60)
    seen = {}
    monkeypatch.setattr(kaggle_client, "Client", lambda url, **kw: seen.update(url=url, **kw))
    kaggle_client.client_factory("https://x.gradio.live")  # default factory, no network
    assert seen["httpx_kwargs"]["timeout"] is t
