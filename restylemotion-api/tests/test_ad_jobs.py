"""
tests/test_ad_jobs.py – five-scene advertisement API end to end, with a FAKE Wan provider.

The fake provider writes a real (moving) MP4 so validation, assembly, voice-over mixing and download
run for real; no Hugging Face Space is contacted and no GPU quota is used.
Run:  cd restylemotion-api && ..\\.venv\\Scripts\\python -m pytest tests/test_ad_jobs.py -v
"""
import io
import shutil
import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import ad_jobs
import ad_media
import hf_spaces
import wan_providers
from wan_providers import WanProvider, WanProviderManager

USER, OTHER = "user-test01", "user-test02"
H = {"x-user-id": USER}


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def sample_video(tmp_path_factory):
    p = tmp_path_factory.mktemp("vid") / "sample.mp4"
    ok, err = ad_media.run(["-f", "lavfi", "-i", "testsrc=size=416x240:rate=16:duration=2",
                            "-pix_fmt", "yuv420p", str(p)])
    assert ok, err
    return str(p)


@pytest.fixture(scope="session")
def sample_voice(tmp_path_factory):
    p = tmp_path_factory.mktemp("aud") / "voice.mp3"
    ok, err = ad_media.run(["-f", "lavfi", "-i", "sine=frequency=500:duration=4", str(p)])
    assert ok, err
    return str(p)


def png(w, h, colour=(255, 255, 255), person=False) -> bytes:
    arr = np.full((h, w, 3), colour, np.uint8)
    if person:  # a simple standing figure on white, like a try-on result
        arr[int(h * .08):int(h * .18), int(w * .42):int(w * .58)] = (200, 160, 130)   # head
        arr[int(h * .18):int(h * .55), int(w * .33):int(w * .67)] = (30, 60, 160)     # shirt
        arr[int(h * .55):int(h * .92), int(w * .38):int(w * .62)] = (40, 40, 40)      # trousers
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    return buf.getvalue()


def park_png() -> bytes:
    arr = np.zeros((360, 640, 3), np.uint8)
    arr[:120], arr[120:240], arr[240:] = (110, 170, 235), (40, 130, 50), (70, 160, 60)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    return buf.getvalue()


class FakeCalls:
    def __init__(self, video):
        self.video, self.calls, self.lock = video, [], threading.Lock()
        self.fail = {}  # provider name -> exception to raise (each call)
        self.delay, self.active, self.peak = 0.0, 0, 0  # set delay to measure parallel calls

    def __call__(self, p, image, prompt, negative_prompt, seconds, seed, steps, on_status):
        with self.lock:
            self.calls.append(dict(provider=p.name, image=image, prompt=prompt, negative=negative_prompt,
                                   seconds=seconds, seed=seed))
        if on_status:
            on_status("The Space is processing on GPU…")
        if p.name in self.fail:
            raise self.fail[p.name]
        if self.delay:
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
            time.sleep(self.delay)
            with self.lock:
                self.active -= 1
        return self.video


@pytest.fixture
def env(tmp_path, monkeypatch, sample_video, sample_voice):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("AD_MEDIA_SECRET", "test-secret")
    monkeypatch.setenv("AD_QUALITY_RETRIES", "0")       # the sample video is not made from the reference frame
    monkeypatch.setenv("LATENTSYNC_ENABLED", "false")   # never contact the real lip-sync API from tests
    monkeypatch.setattr(ad_jobs, "_secret", None)
    monkeypatch.setattr(wan_providers, "RETRY_DELAY", 0.01)
    store = ad_jobs.AdJobStore(tmp_path / "ad_jobs")
    ad_jobs.set_pipeline(ad_jobs.AdPipeline(store))
    mgr = WanProviderManager([WanProvider("p1", "fake/space-1", "HF_TOKEN_VIDEO"),
                              WanProvider("p2", "fake/space-2", "HF_TOKEN_VIDEO")], max_attempts=3)
    calls = FakeCalls(sample_video)
    mgr.call_fn = calls
    mgr.check_fn = lambda p: {"input_image", "prompt", "negative_prompt", "seed", "randomize_seed",
                              "steps", "duration_seconds", "guidance_scale", "guidance_scale_2"}
    wan_providers.set_manager(mgr)
    import tts
    monkeypatch.setattr(tts, "synthesize", lambda text, lang="en", subject="person":
                        shutil.copy(sample_voice, tmp_path / f"v_{time.time_ns()}.mp3"))
    import main
    from routes import ads
    # The text-to-image background Space is never contacted: tests set bg["image"] to fake a result.
    bg = {"image": None, "scenes": []}

    def fake_background(scene, aspect):
        bg["scenes"].append((scene, aspect))
        return bg["image"], None
    monkeypatch.setattr(ads, "_generate_background_image", fake_background)
    calls.bg = bg
    client = TestClient(main.app)
    yield client, calls, store, mgr
    wan_providers.set_manager(None)
    ad_jobs.set_pipeline(None)


def submit(client, headers=H, **form):
    files = form.pop("files", None) or {"tryon_file": ("tryon.png", png(768, 1024, person=True), "image/png")}
    data = {"prompt": "A man is walking while checking his phone.", "subject": "man",
            "garment_desc": "a blue shirt", "quality": "draft", **form}
    return client.post("/api/ads/generate", data=data, files=files, headers=headers)


def wait(client, job_id, timeout=180, headers=H):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/ads/{job_id}/status", headers=headers).json()
        if s["status"] not in ("queued", "processing") and not s["running"]:
            return s
        time.sleep(0.5)
    raise AssertionError(f"job {job_id} did not finish: {s}")


# ── Tests 1, 4, 9: complete advertisement with an automatic background ───────

def test_complete_advertisement(env):
    client, calls, store, _ = env
    r = submit(client, voice_script="The new summer collection. Try it today.")
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "completed", s
    assert s["progress"]["percent"] == 100 and s["progress"]["clips_completed"] == 5
    assert [c["status"] for c in s["clips"]] == ["completed"] * 5
    assert all(c["source"] == "ai" and c["is_ai"] for c in s["clips"])
    assert [c["provider"] for c in s["clips"]] == ["p1", "p2", "p1", "p2", "p1"]  # clip n -> provider n

    # five separate generation requests, each with its own engine-built prompt + negative prompt
    assert len(calls.calls) == 5
    assert len({c["prompt"] for c in calls.calls}) == 5
    assert all("Keep the exact same man" in c["prompt"] and "identity change" in c["negative"] for c in calls.calls)
    assert all(c["seconds"] == 3.0 for c in calls.calls)
    # anchor continuity: every clip starts from the same composed picture, in its own framing
    used = {c["image"].replace("\\", "/").rsplit("/", 1)[1] for c in calls.calls}
    assert used == {"reference_frame.jpg", "reference_frame_full.jpg", "reference_frame_knee.jpg"}

    d = client.get(f"/api/ads/{job_id}", headers=H).json()
    assert d["enhancement"]["background"]["preset_id"] == "road" and d["enhancement"]["background"]["auto_selected"]
    assert d["input"]["background"]["mode"] == "preset"
    assert len(d["clips"]) == 5 and all(c["prompt"] for c in d["clips"])
    assert d["final"]["voiceover"] is True and d["final"]["video_url"]
    assert "C:\\" not in str(d) and "/Users/" not in str(d)  # no server paths leak

    dl = client.get(f"/api/ads/{job_id}/download", headers=H)
    assert dl.status_code == 200 and dl.headers["content-type"] == "video/mp4" and len(dl.content) > 10_000
    assert "attachment" in dl.headers["content-disposition"]
    assert client.get(f"/api/ads/{job_id}/download", headers={"x-user-id": OTHER}).status_code == 404
    assert client.get(f"/api/ads/{job_id}/status", headers={"x-user-id": OTHER}).status_code == 404

    # signed media links work, can be range-requested, and cannot be tampered with
    url = s["clips"][0]["video_url"]
    assert client.get(url).status_code == 200
    part = client.get(url, headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    assert client.get(url.replace("sig=", "sig=0")).status_code == 403
    assert client.get(url.replace("clip_1", "clip_2")).status_code == 403

    hist = client.get("/api/ads/history", headers=H).json()["items"]
    assert hist[0]["id"] == job_id and hist[0]["final_url"] and hist[0]["clips_completed"] == 5
    assert client.get("/api/ads/history", headers={"x-user-id": OTHER}).json()["items"] == []


# ── Test 3: uploaded background ───────────────────────────────────────────────

def test_uploaded_background_used_for_all_clips(env):
    client, calls, store, _ = env
    files = {"tryon_file": ("t.png", png(768, 1024, person=True), "image/png"),
             "background_file": ("park.png", park_png(), "image/png")}
    r = submit(client, files=files, prompt="A man walks on the road")
    job_id = r.json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "completed"
    d = client.get(f"/api/ads/{job_id}", headers=H).json()
    assert d["input"]["background"]["mode"] == "upload"
    assert "trees" in d["input"]["background"]["ambient"]
    assert any("uploaded background is kept" in n for n in d["notices"])
    for c in calls.calls:
        assert "along the road" not in c["prompt"]
        assert "Keep the background exactly as in the reference image" in c["prompt"]
    assert all("reference_frame" in c["image"] for c in calls.calls)


# ── Test 6: provider failure ──────────────────────────────────────────────────

def test_failed_provider_moves_to_next(env):
    client, calls, store, _ = env
    calls.fail["p1"] = hf_spaces.SpaceError("The Wan 2.2 (p1) Space returned an error.", "RuntimeError: boom")
    job_id = submit(client).json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "completed"
    assert all(c["provider"] == "p2" for c in s["clips"])
    d = store.get(job_id)
    first = d["clips"][0]["provider_attempts"]
    assert first[0]["provider"] == "p1" and not first[0]["ok"] and first[-1] == {**first[-1], "provider": "p2", "ok": True}


def test_quota_does_not_rotate_accounts_and_uses_labelled_fallback(env):
    client, calls, store, mgr = env
    calls.fail["p1"] = hf_spaces.QuotaError("The free GPU quota of this account is used up.", "x", "s", "0:10:00")
    job_id = submit(client).json()["job_id"]
    s = wait(client, job_id)
    # p1's clips (1, 3, 5) are not moved to p2; p2 keeps generating its own clips (2, 4).
    assert [c["source"] for c in s["clips"]] == ["fallback", "ai", "fallback", "ai", "fallback"]
    assert [c["provider"] for c in s["clips"]] == [None, "p2", None, "p2", None]
    assert all("not AI" in c["source_label"] for c in s["clips"] if c["source"] == "fallback")
    assert s["status"] == "completed" and s["final"]["fallback_clips"] == 3
    assert mgr.get("p1").in_cooldown()


def test_no_fallback_keeps_successful_clips(env):
    client, calls, store, _ = env
    original = calls.__call__
    def flaky(p, image, prompt, *a):
        if "slows the pace" in prompt:  # clip 3 fails on every provider
            raise hf_spaces.SpaceError("The Wan 2.2 Space returned an error.", "bad")
        return original(p, image, prompt, *a)
    env[3].call_fn = flaky
    job_id = submit(client, allow_fallback="false").json()["job_id"]
    s = wait(client, job_id)
    assert s["status"] == "needs_attention"
    statuses = [c["status"] for c in s["clips"]]
    assert statuses == ["completed", "completed", "failed", "completed", "completed"]
    assert s["clips"][2]["error"]["message"]
    assert s["final"]["video_url"] is None

    # Test 7: regenerate only clip 3 once the provider works again
    env[3].call_fn = original
    before = {c["number"]: c["file"] for c in store.get(job_id)["clips"]}
    n_calls = len(calls.calls)
    r = client.post(f"/api/ads/{job_id}/clips/3/regenerate", headers=H)
    assert r.status_code == 200, r.text
    s = wait(client, job_id)
    assert s["status"] == "completed"
    assert len(calls.calls) == n_calls + 1, "only clip 3 may be generated again"
    after = {c["number"]: c["file"] for c in store.get(job_id)["clips"]}
    assert all(after[n] == before[n] for n in (1, 2, 4, 5))
    assert s["final"]["video_url"]


# ── Test 7: individual clip regeneration of a completed advertisement ────────

def test_regenerate_one_clip_and_reassemble(env):
    client, calls, store, _ = env
    job_id = submit(client).json()["job_id"]
    wait(client, job_id)
    rec = store.get(job_id)
    before = {c["number"]: (c["file"], c["seed"]) for c in rec["clips"]}
    sig_before = rec["final"]["clips_signature"]
    calls.calls.clear()
    assert client.post(f"/api/ads/{job_id}/clips/3/regenerate", headers=H).status_code == 200
    s = wait(client, job_id)
    assert s["status"] == "completed"
    assert len(calls.calls) == 1 and "slows the pace" in calls.calls[0]["prompt"]
    rec = store.get(job_id)
    after = {c["number"]: (c["file"], c["seed"]) for c in rec["clips"]}
    assert after[3][0] != before[3][0] and after[3][1] != before[3][1], "new take with a new seed"
    assert all(after[n] == before[n] for n in (1, 2, 4, 5))
    assert rec["clips"][2]["attempt"] == 2 and len(rec["clips"][2]["history"]) == 2
    assert rec["final"]["clips_signature"] != sig_before and not rec["final"]["stale"]


# ── Chain continuity ──────────────────────────────────────────────────────────

def test_chain_mode_uses_previous_last_frame_when_clip_is_clean(env, monkeypatch):
    client, calls, store, _ = env
    monkeypatch.setattr(ad_media, "validate_clip", lambda *a, **k: {"ok": True, "warnings": [], "errors": [],
                                                                    "metrics": {}})
    job_id = submit(client, continuity="chain").json()["job_id"]
    assert wait(client, job_id)["status"] == "completed"
    imgs = [c["image"] for c in calls.calls]
    assert imgs[0].endswith("reference_frame.jpg")
    assert all(i.endswith(f"clip_{n}_a1_last.jpg") for n, i in zip(range(1, 5), imgs[1:]))


# ── Validation, duplicates, limits, recovery ─────────────────────────────────

def test_input_validation(env):
    client, *_ = env
    assert submit(client, prompt="ab").status_code == 400
    assert submit(client, headers={}).status_code == 401
    bad = {"tryon_file": ("t.png", b"not an image", "image/png")}
    assert submit(client, files=bad).status_code == 400
    tiny = {"tryon_file": ("t.png", png(50, 50), "image/png")}
    assert "too small" in submit(client, files=tiny).json()["detail"]
    r = client.post("/api/ads/generate", data={"prompt": "A man walks"}, headers=H)
    assert r.status_code == 400 and "try-on" in r.json()["detail"]
    assert submit(client, background_mode="upload").status_code == 400
    assert submit(client, aspect="4:3").status_code == 400
    assert client.post("/api/ads/abc/clips/9/regenerate", headers=H).status_code == 404


def test_duplicate_submission_returns_same_job(env, monkeypatch):
    client, calls, store, _ = env
    gate = threading.Event()
    original = calls.__call__
    env[3].call_fn = lambda *a: (gate.wait(30), original(*a))[1]
    a = submit(client).json()
    b = submit(client).json()
    assert b == {"job_id": a["job_id"], "duplicate": True}
    c = submit(client, prompt="A man stands and smiles")
    assert c.status_code == 200 and not c.json()["duplicate"]
    d = submit(client, prompt="A man dances")
    assert d.status_code == 429
    gate.set()
    wait(client, a["job_id"]); wait(client, c.json()["job_id"])


def test_plan_endpoint_previews_without_generating(env):
    client, calls, *_ = env
    r = client.post("/api/ads/plan", data={"prompt": "A man walks through a garden while talking on his phone.",
                                           "subject": "man"})
    assert r.status_code == 200
    body = r.json()
    assert len(body["scenes"]) == 5 and body["background"]["generated"] and body["background"]["description"] == "a garden"
    assert calls.bg["scenes"] == [], "a preview must not generate the background"
    assert calls.calls == []


def test_interrupted_job_is_marked_for_resume(env):
    client, calls, store, _ = env
    job_id = submit(client).json()["job_id"]
    wait(client, job_id)

    def interrupt(r):
        r["status"] = "processing"
        r["clips"][1]["status"] = "processing"
    store.update(job_id, interrupt)
    ad_jobs.get_pipeline().recover_interrupted()
    rec = store.get(job_id)
    assert rec["status"] == "needs_attention" and rec["clips"][1]["status"] == "failed"
    calls.calls.clear()
    assert client.post(f"/api/ads/{job_id}/resume", headers=H).status_code == 200
    assert wait(client, job_id)["status"] == "completed"
    assert len(calls.calls) == 1


def test_providers_endpoint_has_no_secrets(env, monkeypatch):
    client, *_ = env
    monkeypatch.setenv("HF_TOKEN_VIDEO", "hf_secret_value_123")
    body = client.get("/api/ads/providers").json()
    assert [p["name"] for p in body["providers"]] == ["p1", "p2"]
    assert "hf_secret_value_123" not in str(body) and body["providers"][0]["token_set"] is True
    assert body["failover_on_quota"] is False


def test_manager_from_env(monkeypatch):
    monkeypatch.setenv("WAN_PROVIDERS", "primary, backup")
    monkeypatch.setenv("WAN_PRIMARY_SPACE", "a/b")
    monkeypatch.setenv("WAN_BACKUP_SPACE", "c/d")
    monkeypatch.setenv("WAN_BACKUP_TOKEN_ENV", "HF_TOKEN_OTHER")
    monkeypatch.setenv("WAN_BACKUP_MAX_CONCURRENT", "2")
    m = WanProviderManager.from_env()
    assert [(p.name, p.space, p.token_env) for p in m.providers] == [
        ("primary", "a/b", "HF_TOKEN_VIDEO"), ("backup", "c/d", "HF_TOKEN_OTHER")]
    assert m.capacity == 3
    monkeypatch.delenv("WAN_PROVIDERS")
    m = WanProviderManager.from_env()
    assert m.providers[0].space == hf_spaces.space_name("video")


def test_generate_wan_clip_filters_params(monkeypatch, tmp_path):
    seen = {}
    def fake_cached(space, token_env, api_name, files, params, build, **kw):
        seen.update(params=params, space=space)
        return "x.mp4"
    monkeypatch.setattr(hf_spaces, "_cached_call", fake_cached)
    hf_spaces.generate_wan_clip("s/x", "T", "img.jpg", "p", negative_prompt="neg", seconds=5, seed=7,
                                supported_params={"prompt", "seed", "duration_seconds"})
    assert seen["params"] == {"prompt": "p", "seed": 7, "duration_seconds": 5.0}
    hf_spaces.generate_wan_clip("s/x", "T", "img.jpg", "p", negative_prompt="neg", seed=7)
    assert seen["params"]["negative_prompt"] == "neg" and seen["params"]["randomize_seed"] is False


# ── Consistency check (person box) ───────────────────────────────────────────

def test_subject_box_check_flags_outfit_colour_change(tmp_path):
    """Synthetic version of the real Wan 2.2 failure seen in testing: the shirt turned from dark to white."""
    import cv2
    bg = np.zeros((360, 640, 3), np.uint8); bg[:] = (60, 150, 70)
    cv2.imwrite(str(tmp_path / "bg.png"), bg)
    ref = bg.copy(); ref[80:300, 280:360] = (30, 30, 30)            # dark shirt
    cv2.imwrite(str(tmp_path / "ref.jpg"), ref)
    box = ad_media.subject_box(str(tmp_path / "ref.jpg"), str(tmp_path / "bg.png"))
    assert box and 0.4 < box[0] < 0.46 and 0.53 < box[2] < 0.58

    def write(path, shirt):
        vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 16, (640, 360))
        for i in range(40):
            f = bg.copy(); f[80:300, 280 + i // 8:360 + i // 8] = shirt
            vw.write(f)
        vw.release()
    write(tmp_path / "same.mp4", (30, 30, 30))
    write(tmp_path / "changed.mp4", (235, 235, 235))
    same = ad_media.validate_clip(str(tmp_path / "same.mp4"), str(tmp_path / "ref.jpg"), box=box)
    changed = ad_media.validate_clip(str(tmp_path / "changed.mp4"), str(tmp_path / "ref.jpg"), box=box)
    assert not any("outfit" in w for w in same["warnings"]), same
    assert any("outfit" in w for w in changed["warnings"]), changed
    assert changed["metrics"]["subject_check"] == "person_box"


# ── Five accounts, prompt-based background, pose-changing actions ─────────────

def test_five_accounts_generate_five_clips_in_parallel(env, monkeypatch):
    client, calls, store, mgr = env
    for i in range(1, 6):
        monkeypatch.setenv(f"HF_TOKEN_VIDEO_{i}", f"tok{i}")
    monkeypatch.delenv("WAN_PROVIDERS", raising=False)
    five = WanProviderManager.from_env()
    assert [(p.name, p.token_env) for p in five.providers] == [
        (f"account{i}", f"HF_TOKEN_VIDEO_{i}") for i in range(1, 6)]
    assert len({p.space for p in five.providers}) == 1 and five.capacity == 5
    five.call_fn, five.check_fn = calls, mgr.check_fn
    wan_providers.set_manager(five)
    calls.delay = 1.0
    s = wait(client, submit(client).json()["job_id"])
    assert s["status"] == "completed", s
    assert [c["provider"] for c in s["clips"]] == [f"account{i}" for i in range(1, 6)]
    assert calls.peak == 5, "the five clips must be generated at the same time"


def test_one_account_out_of_quota_only_affects_its_clips(env):
    client, calls, store, mgr = env
    calls.fail["p2"] = hf_spaces.QuotaError("The free GPU quota of this account is used up.", "x", "s", "0:10:00")
    s = wait(client, submit(client, allow_fallback="false").json()["job_id"])
    assert [c["status"] for c in s["clips"]] == ["completed", "failed", "completed", "failed", "completed"]
    assert s["clips"][1]["error"]["kind"] == "quota"
    assert [c["provider"] for c in s["clips"]] == ["p1", None, "p1", None, "p1"]


def test_sitting_continues_from_the_clip_that_sat_down(env):
    client, calls, store, _ = env
    s = wait(client, submit(client, prompt="A girl is sitting on the road", subject="woman").json()["job_id"])
    assert s["status"] == "completed", s
    d = store.get(s["id"])
    assert [c["plan"]["start_from"] for c in d["clips"]] == [None, 1, 1, 1, 1]
    assert [c["input_frame"] for c in s["clips"]] == ["reference_frame"] + ["previous_clip_last_frame"] * 4
    first = next(c for c in calls.calls if "sits down" in c["prompt"])
    assert "sits down naturally on the ground" in first["prompt"]
    later = [c for c in calls.calls if c is not first]
    assert len(later) == 4 and all("stays seated" in c["prompt"] for c in later)
    assert all(c["image"].endswith("_last.jpg") for c in later) and first["image"].endswith("reference_frame.jpg")
    assert calls.calls[0] is first, "the sitting-down clip must run before the seated clips"


def test_background_is_generated_from_the_prompt_when_none_is_uploaded(env, tmp_path):
    client, calls, store, _ = env
    img = tmp_path / "generated.webp"
    Image.open(io.BytesIO(park_png())).save(img)
    calls.bg["image"] = str(img)
    r = submit(client, prompt="A woman walks through a snowy village at sunset", subject="woman")
    s = wait(client, r.json()["job_id"])
    assert s["status"] == "completed", s
    assert calls.bg["scenes"] == [("a snowy village at sunset", "16:9")]
    d = store.get(s["id"])
    assert d["files"]["background"] == "inputs/background.jpg"
    assert d["input"]["background"]["generated"] is True
    assert "snowy village" in d["input"]["background"]["label"]
    assert all("Keep the background exactly as in the reference image" in c["prompt"] for c in calls.calls)


def test_no_scene_in_prompt_or_failed_generation_uses_a_preset(env):
    client, calls, store, _ = env
    s = wait(client, submit(client).json()["job_id"])           # "walking while checking his phone": no place
    assert calls.bg["scenes"] == [] and store.get(s["id"])["input"]["background"]["mode"] == "preset"
    s = wait(client, submit(client, prompt="A man walks on the beach").json()["job_id"])   # fake returns no image
    d = store.get(s["id"])
    assert calls.bg["scenes"] == [("the beach", "16:9")]
    assert d["input"]["background"]["mode"] == "preset" and d["input"]["background"]["generated"] is False


def test_uploaded_or_preset_background_is_never_replaced(env):
    client, calls, store, _ = env
    files = {"tryon_file": ("t.png", png(768, 1024, person=True), "image/png"),
             "background_file": ("bg.png", park_png(), "image/png")}
    wait(client, submit(client, prompt="A man walks on the beach", files=files).json()["job_id"])
    wait(client, submit(client, prompt="A man walks on the beach", background_mode="preset",
                        background_preset="park").json()["job_id"])
    assert calls.bg["scenes"] == []


def test_expired_gpu_ticket_is_retried_on_the_same_account(env):
    client, calls, store, mgr = env
    original, seen = calls.__call__, []

    def flaky(p, image, prompt, *a):
        seen.append(p.name)
        if p.name == "p2" and seen.count("p2") == 1:
            raise hf_spaces.SpaceError("The Wan 2.2 (p2) Space returned an error.",
                                       "AppError: Expired ZeroGPU proxy token")
        return original(p, image, prompt, *a)
    mgr.call_fn = flaky
    s = wait(client, submit(client).json()["job_id"])
    assert s["status"] == "completed"
    assert [c["provider"] for c in s["clips"]] == ["p1", "p2", "p1", "p2", "p1"]


# ── A different uploaded background for every clip ────────────────────────────

def colour_png(colour) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((360, 640, 3), colour, np.uint8)).save(buf, "PNG")
    return buf.getvalue()


def test_five_different_backgrounds_one_per_clip(env):
    client, calls, store, _ = env
    colours = [(200, 60, 60), (60, 200, 60), (60, 60, 200), (200, 200, 60), (200, 60, 200)]
    files = [("tryon_file", ("t.png", png(768, 1024, person=True), "image/png"))]
    files += [("background_files", (f"bg{i}.png", colour_png(c), "image/png")) for i, c in enumerate(colours, 1)]
    r = submit(client, prompt="A girl is sitting on the road", subject="woman", background_mode="multi",
               continuity="chain", files=files)
    assert r.status_code == 200, r.text
    s = wait(client, r.json()["job_id"])
    assert s["status"] == "completed", s
    d = store.get(s["id"])
    assert len(d["files"]["backgrounds"]) == 5 and d["input"]["background"]["per_clip"] is True
    assert d["files"]["reference_frames"] == [f"reference_frame_{i}.jpg" for i in range(1, 6)]
    assert d["continuity"]["mode"] == "anchor", "different backgrounds cannot be chained"
    # every clip was generated from its own reference frame, on its own background
    images = sorted(c["image"] for c in calls.calls)
    assert [i.replace("\\", "/").rsplit("/", 1)[1] for i in images] == d["files"]["reference_frames"]
    for img, colour in zip(images, colours):
        corner = np.array(Image.open(img).convert("RGB"))[5, 5].astype(int)
        assert np.abs(corner - np.array(colour)).max() < 30
    assert all(c["input_frame"] == "reference_frame" and c["reference_url"] for c in s["clips"])
    assert all("sits down" in c["prompt"] for c in calls.calls), "each place starts from a standing frame"
    assert calls.bg["scenes"] == []


def test_different_backgrounds_need_exactly_five(env):
    client, *_ = env
    files = [("tryon_file", ("t.png", png(768, 1024, person=True), "image/png"))]
    files += [("background_files", (f"bg{i}.png", colour_png((10 * i, 90, 90)), "image/png")) for i in range(1, 4)]
    r = submit(client, background_mode="multi", files=files)
    assert r.status_code == 400 and "exactly 5" in r.json()["detail"]
