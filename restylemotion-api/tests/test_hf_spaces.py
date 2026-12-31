"""
tests/test_hf_spaces.py
Fake gradio clients only – never touches the real Hugging Face Spaces (ZeroGPU quota).
Run:  cd restylemotion-api && ..\\.venv\\Scripts\\python -m pytest tests -v
"""
import time
import httpx
import pytest
from gradio_client import handle_file

import hf_spaces


class FakeJob:
    def __init__(self, outcome, statuses=()):
        self.outcome = outcome          # value, exception, or "never" (never finishes)
        self.statuses = list(statuses)
        self.cancelled = False

    def done(self):
        if self.outcome == "never":
            return False
        return not self.statuses

    def status(self):
        return self.statuses.pop(0) if self.statuses else None

    def result(self, timeout=None):
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome

    def cancel(self):
        self.cancelled = True
        return True


class FakeClient:
    instances = []

    def __init__(self, space, token, script, endpoints):
        self.space, self.token = space, token
        self.script, self.endpoints = script, endpoints
        self.submits = []
        FakeClient.instances.append(self)

    def submit(self, *args, api_name=None, **kwargs):
        assert not args, "Space calls must use keyword arguments"
        self.submits.append({"api_name": api_name, **kwargs})
        FakeClient.all_submits.append({"space": self.space, "api_name": api_name, **kwargs})
        step = self.script.pop(0) if self.script else self.script_default
        if callable(step):
            step = step()
        job = step if isinstance(step, FakeJob) else FakeJob(step)
        FakeClient.last_job = job
        return job

    def view_api(self, print_info=False, return_format=None):
        ep = self.endpoints.get(self.space)
        if isinstance(ep, BaseException):
            raise ep
        return {"named_endpoints": {name: {} for name in (ep or [])}, "unnamed_endpoints": {}}


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    FakeClient.instances = []
    FakeClient.all_submits = []
    state = {"script": [], "endpoints": {
        "fake/idm": ["/tryon", "/other"], "fake/ootd": ["/process_dc"], "fake/video": ["/generate_video"],
    }}

    def factory(space, token):
        c = FakeClient(space, token, state["script"], state["endpoints"])
        c.script_default = state.get("default")
        return c

    monkeypatch.setattr(hf_spaces, "client_factory", factory)
    monkeypatch.setattr(hf_spaces, "RETRY_DELAY", 0.01)
    monkeypatch.setattr(hf_spaces, "POLL_INTERVAL", 0.001)
    monkeypatch.setattr(hf_spaces, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(hf_spaces, "USAGE_LOG", tmp_path / "usage_log.jsonl")
    monkeypatch.setenv("IDM_SPACE", "fake/idm")
    monkeypatch.setenv("OOTD_SPACE", "fake/ootd")
    monkeypatch.setenv("VIDEO_SPACE", "fake/video")
    monkeypatch.setenv("HF_TOKEN_TRYON", "tok-tryon")
    monkeypatch.setenv("HF_TOKEN_VIDEO_1", "tok-video")
    hf_spaces.reset_client()
    hf_spaces._health_cache.update(at=0.0, data=None)

    person = tmp_path / "person.png"; person.write_bytes(b"person")
    garment = tmp_path / "garment.png"; garment.write_bytes(b"garment")
    frame = tmp_path / "frame.jpg"; frame.write_bytes(b"frame")
    out_img = tmp_path / "remote.png"; out_img.write_bytes(b"result-image")
    out_vid = tmp_path / "remote.mp4"; out_vid.write_bytes(b"result-video")
    state.update(person=str(person), garment=str(garment), frame=str(frame),
                 out_img=str(out_img), out_vid=str(out_vid))
    yield state
    hf_spaces.reset_client()


def _read(p):
    return open(p, "rb").read()


# ── Exact argument mapping ────────────────────────────────────────────────────

def test_idm_vton_mapping(fake):
    fake["script"].append((fake["out_img"], "mask.png"))
    path = hf_spaces.tryon_upper(fake["person"], fake["garment"], "white linen shirt", "final")
    sub = FakeClient.instances[0].submits[0]
    assert sub == {
        "api_name": "/tryon",
        "dict": {"background": handle_file(fake["person"]), "layers": [], "composite": None},
        "garm_img": handle_file(fake["garment"]),
        "garment_des": "white linen shirt",
        "is_checked": True, "is_checked_crop": False,
        "denoise_steps": 30, "seed": 42,
    }
    assert FakeClient.instances[0].space == "fake/idm"
    assert _read(path) == b"result-image"


def test_idm_draft_uses_20_steps(fake):
    fake["script"].append((fake["out_img"],))
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "shirt", "draft")
    assert FakeClient.all_submits[0]["denoise_steps"] == 20


@pytest.mark.parametrize("category", ["Lower-body", "Dress"])
def test_ootd_mapping(fake, category):
    fake["script"].append([{"image": fake["out_img"], "caption": None}])
    path = hf_spaces.tryon_ootd(fake["person"], fake["garment"], category, "final")
    assert FakeClient.all_submits[0] == {
        "space": "fake/ootd", "api_name": "/process_dc",
        "vton_img": handle_file(fake["person"]), "garm_img": handle_file(fake["garment"]),
        "category": category, "n_samples": 1, "n_steps": 20, "image_scale": 2.0, "seed": -1,
    }
    assert _read(path) == b"result-image"


def test_ootd_draft_uses_15_steps(fake):
    fake["script"].append([{"image": fake["out_img"]}])
    hf_spaces.tryon_ootd(fake["person"], fake["garment"], "Dress", "draft")
    assert FakeClient.all_submits[0]["n_steps"] == 15


def test_video_mapping_without_negative_prompt(fake):
    fake["script"].append(({"video": fake["out_vid"], "subtitles": None}, 1234))
    path = hf_spaces.generate_video(fake["frame"], "A woman walks.", 5, "final")
    assert FakeClient.all_submits[0] == {
        "space": "fake/video", "api_name": "/generate_video",
        "input_image": handle_file(fake["frame"]), "prompt": "A woman walks.",
        "steps": 4, "duration_seconds": 5, "guidance_scale": 1.0, "guidance_scale_2": 1.0,
        "seed": 42, "randomize_seed": True,
    }
    assert "negative_prompt" not in FakeClient.all_submits[0]
    assert _read(path) == b"result-video"


@pytest.mark.parametrize("shape", ["str", "video", "path", "nested"])
def test_video_result_shapes(fake, shape):
    v = fake["out_vid"]
    first = {"str": v, "video": {"video": v}, "path": {"path": v},
             "nested": {"video": {"path": v}}}[shape]
    fake["script"].append((first, 1234))
    assert _read(hf_spaces.generate_video(fake["frame"], "p", 3)) == b"result-video"


def test_video_draft_is_3_seconds_and_duration_clamped(fake):
    fake["default"] = (fake["out_vid"],)
    hf_spaces.generate_video(fake["frame"], "p", 5, "draft")
    hf_spaces.generate_video(fake["frame"], "p", 9, "final")
    assert [s["duration_seconds"] for s in FakeClient.all_submits] == [3, 5]


def test_tokens_per_account(fake):
    fake["default"] = (fake["out_img"],)
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "s")
    fake["default"] = [{"image": fake["out_img"]}]
    hf_spaces.tryon_ootd(fake["person"], fake["garment"], "Dress")
    fake["default"] = (fake["out_vid"],)
    hf_spaces.generate_video(fake["frame"], "p", 3)
    tokens = {c.space: c.token for c in FakeClient.instances}
    assert tokens == {"fake/idm": "tok-tryon", "fake/ootd": "tok-tryon", "fake/video": "tok-video"}


# ── Client construction ───────────────────────────────────────────────────────

def test_build_client_tries_variants(monkeypatch):
    seen = []

    def fake_client(space, verbose=False, **kw):
        seen.append(sorted(kw))
        if "token" in kw or "httpx_kwargs" in kw:
            raise TypeError(f"__init__() got an unexpected keyword argument '{next(iter(kw))}'")
        return ("client", space, kw)

    monkeypatch.setattr(hf_spaces, "Client", fake_client)
    c = hf_spaces._build_client("a/b", "secret")
    assert c == ("client", "a/b", {"hf_token": "secret"})
    assert seen == [["httpx_kwargs", "token"], ["hf_token", "httpx_kwargs"], ["token"], ["hf_token"]]


def test_build_client_first_variant_has_long_timeouts(monkeypatch):
    seen = {}
    monkeypatch.setattr(hf_spaces, "Client", lambda space, **kw: seen.update(kw) or "c")
    hf_spaces._build_client("a/b", "t")
    t = seen["httpx_kwargs"]["timeout"]
    assert (t.connect, t.read, t.write, t.pool) == (60, 900, 120, 60)
    assert seen["token"] == "t"


def test_build_client_other_type_errors_propagate(monkeypatch):
    def boom(space, **kw):
        raise TypeError("something else")
    monkeypatch.setattr(hf_spaces, "Client", boom)
    with pytest.raises(TypeError, match="something else"):
        hf_spaces._build_client("a/b", "t")


def test_client_is_cached(fake):
    fake["default"] = (fake["out_vid"],)
    hf_spaces.generate_video(fake["frame"], "p1", 3)
    hf_spaces.generate_video(fake["frame"], "p2", 3)
    assert len(FakeClient.instances) == 1


def test_client_rebuilt_after_exception(fake):
    fake["script"].extend([ValueError("bad input shape"), (fake["out_vid"],)])
    with pytest.raises(hf_spaces.SpaceError):
        hf_spaces.generate_video(fake["frame"], "p", 3)
    hf_spaces.generate_video(fake["frame"], "p", 3)
    assert len(FakeClient.instances) == 2


# ── Errors ────────────────────────────────────────────────────────────────────

def test_quota_error_not_retried_with_refill_time(fake):
    fake["script"].append(Exception(
        "You have exceeded your ZeroGPU quota (120s requested vs. 31s left). Try again in 0:12:34"))
    with pytest.raises(hf_spaces.QuotaError) as ei:
        hf_spaces.generate_video(fake["frame"], "p", 3)
    assert len(FakeClient.all_submits) == 1
    assert ei.value.message == "The free GPU quota of this account is used up. It refills in 0:12:34."
    assert ei.value.refill == "0:12:34"
    assert "exceeded your ZeroGPU quota" in ei.value.detail


def test_quota_error_without_time(fake):
    fake["script"].append(Exception("You have exceeded your ZeroGPU quota."))
    with pytest.raises(hf_spaces.QuotaError) as ei:
        hf_spaces.tryon_upper(fake["person"], fake["garment"], "s")
    assert ei.value.message == "The free GPU quota of this account is used up."
    assert ei.value.refill is None


def test_parse_refill():
    assert hf_spaces.parse_refill("... Try again in 1:05:09.") == "1:05:09"
    assert hf_spaces.parse_refill("nothing here") is None


@pytest.mark.parametrize("err", [
    httpx.ReadTimeout("The read operation timed out"),
    httpx.ConnectTimeout("_ssl.c:993: The handshake operation timed out"),
    ConnectionResetError("Connection reset by peer"),
    Exception("Could not fetch config for https://fake.hf.space"),
])
def test_connection_error_retried_once_then_success(fake, err):
    fake["script"].extend([err, (fake["out_vid"],)])
    path = hf_spaces.generate_video(fake["frame"], "p", 3)
    assert len(FakeClient.all_submits) == 2
    assert len(FakeClient.instances) == 2  # client rebuilt before the retry
    assert _read(path) == b"result-video"


def test_connection_error_twice_gives_friendly_message(fake):
    fake["default"] = lambda: httpx.ConnectError("Could not fetch config for https://fake")
    with pytest.raises(hf_spaces.SpaceError) as ei:
        hf_spaces.tryon_upper(fake["person"], fake["garment"], "s")
    assert len(FakeClient.all_submits) == 2
    assert ei.value.message == "Could not reach the IDM-VTON Space."
    assert ei.value.detail.startswith("ConnectError: Could not fetch config")


def test_connection_retry_waits_retry_delay(fake, monkeypatch):
    monkeypatch.setattr(hf_spaces, "RETRY_DELAY", 0.3)
    fake["script"].extend([httpx.ReadTimeout("timed out"), (fake["out_vid"],)])
    t0 = time.monotonic()
    hf_spaces.generate_video(fake["frame"], "p", 3)
    assert time.monotonic() - t0 >= 0.3


def test_retry_delay_default_is_5_seconds():
    assert hf_spaces.RETRY_DELAY == 5


def test_generic_error_short_detail(fake):
    fake["script"].append(RuntimeError("x" * 1000))
    with pytest.raises(hf_spaces.SpaceError) as ei:
        hf_spaces.generate_video(fake["frame"], "p", 3)
    assert len(FakeClient.all_submits) == 1
    assert ei.value.message == "The Wan 2.2 video Space returned an error."
    assert len(ei.value.detail) == 200


def test_timeout_cancels_job(fake, monkeypatch):
    monkeypatch.setattr(hf_spaces, "VIDEO_LIMIT", 0.2)
    fake["script"].append(FakeJob("never"))
    with pytest.raises(hf_spaces.SpaceError) as ei:
        hf_spaces.generate_video(fake["frame"], "p", 3)
    assert "took longer" in ei.value.message
    assert FakeClient.last_job.cancelled
    assert len(FakeClient.all_submits) == 1


def test_space_result_without_file(fake):
    fake["script"].append((None, 1))
    with pytest.raises(hf_spaces.SpaceError, match="returned no file"):
        hf_spaces.generate_video(fake["frame"], "p", 3)


# ── Queue status reporting ────────────────────────────────────────────────────

class _Code:
    def __init__(self, name): self.name = name


class _Status:
    def __init__(self, code, rank=None, queue_size=None, eta=None):
        self.code, self.rank, self.queue_size, self.eta = _Code(code), rank, queue_size, eta


def test_queue_status_reported(fake):
    fake["script"].append(FakeJob((fake["out_vid"],), statuses=[
        _Status("JOINING_QUEUE"), _Status("IN_QUEUE", rank=2, queue_size=5, eta=40.2),
        _Status("PROCESSING"),
    ]))
    seen = []
    hf_spaces.generate_video(fake["frame"], "p", 3, on_status=seen.append)
    assert seen == [
        "Connecting to the Space…",
        "Waiting in the Space queue: position 3 of 5, about 40 s",
        "The Space is processing on GPU…",
    ]


# ── Cache and usage log ───────────────────────────────────────────────────────

def test_cache_prevents_second_call(fake):
    fake["default"] = (fake["out_img"],)
    a = hf_spaces.tryon_upper(fake["person"], fake["garment"], "shirt", "final")
    msgs = []
    b = hf_spaces.tryon_upper(fake["person"], fake["garment"], "shirt", "final", on_status=msgs.append)
    assert len(FakeClient.all_submits) == 1
    assert a == b
    assert "cached" in msgs[0]


def test_cache_key_depends_on_inputs_and_params(fake):
    fake["default"] = (fake["out_img"],)
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "shirt", "final")
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "shirt", "draft")      # other params
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "red shirt", "final")  # other text
    open(fake["garment"], "wb").write(b"another garment")
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "shirt", "final")      # other file
    assert len(FakeClient.all_submits) == 4


def test_failed_calls_are_not_cached(fake):
    fake["script"].extend([ValueError("boom"), (fake["out_img"],)])
    with pytest.raises(hf_spaces.SpaceError):
        hf_spaces.tryon_upper(fake["person"], fake["garment"], "s")
    hf_spaces.tryon_upper(fake["person"], fake["garment"], "s")
    assert len(FakeClient.all_submits) == 2


def test_usage_log_counts_today(fake):
    fake["default"] = (fake["out_vid"],)
    hf_spaces.generate_video(fake["frame"], "p1", 3)
    hf_spaces.generate_video(fake["frame"], "p2", 3)
    hf_spaces.generate_video(fake["frame"], "p2", 3)  # cache hit: no Space call
    fake["script"].append(Exception("You have exceeded your ZeroGPU quota."))
    with pytest.raises(hf_spaces.QuotaError):
        hf_spaces.tryon_upper(fake["person"], fake["garment"], "s")
    counts = hf_spaces.usage_today()
    assert counts == {"fake/idm": 1, "fake/ootd": 0, "fake/video": 2}
    log = open(hf_spaces.USAGE_LOG, encoding="utf-8").read()
    assert "tok-" not in log  # tokens never logged


# ── /api/health/spaces ────────────────────────────────────────────────────────

def test_health_check_ok_and_missing_endpoint(fake):
    fake["endpoints"]["fake/video"] = ["/something_else"]
    data = hf_spaces.check_spaces()
    by = {s["key"]: s for s in data["spaces"]}
    assert by["idm"]["ok"] and by["ootd"]["ok"]
    assert not by["video"]["ok"]
    assert "/generate_video not found" in by["video"]["reason"]
    assert FakeClient.all_submits == []  # no GPU call
    assert data["cached"] is False


def test_health_check_reports_exception_and_is_cached(fake):
    fake["endpoints"]["fake/ootd"] = httpx.ConnectError("Could not fetch config")
    first = hf_spaces.check_spaces()
    n = len(FakeClient.instances)
    second = hf_spaces.check_spaces()
    assert second["cached"] is True
    assert len(FakeClient.instances) == n  # nothing reloaded within 60 s
    ootd = next(s for s in first["spaces"] if s["key"] == "ootd")
    assert not ootd["ok"] and "Could not fetch config" in ootd["reason"]
    assert hf_spaces.check_spaces(force=True)["cached"] is False


def test_health_check_mentions_missing_token(fake, monkeypatch):
    monkeypatch.delenv("HF_TOKEN_VIDEO_1")
    video = next(s for s in hf_spaces.check_spaces()["spaces"] if s["key"] == "video")
    assert video["ok"] and "HF_TOKEN_VIDEO_1" in video["reason"]


def test_health_endpoint_route(fake):
    from fastapi.testclient import TestClient
    from fastapi import FastAPI
    from routes.generate import router
    app = FastAPI(); app.include_router(router, prefix="/api")
    r = TestClient(app).get("/api/health/spaces")
    assert r.status_code == 200
    assert {s["key"] for s in r.json()["spaces"]} == {"idm", "ootd", "video"}
