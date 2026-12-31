"""
tests/test_ad_flow.py – prompt builder snapshots, first-frame composer, scenes and the background job.
No Space is called: the job tests replace the try-on / video steps with fakes.
Run:  cd restylemotion-api && ..\\.venv\\Scripts\\python -m pytest tests -v
"""
import os, sys, json, types, shutil
from pathlib import Path
import numpy as np
import pytest
from PIL import Image

import scenes

ROOT = Path(__file__).resolve().parents[2]


# ── Prompt builder snapshots ──────────────────────────────────────────────────

FIXED = ("walks with a confident, natural stride, arms swinging gently, full body visible, "
         "static shot with fixed framing, the background stays sharp and still, "
         "clothes and hair moving naturally. "
         "Face, hair and outfit stay exactly the same.")

SNAPSHOTS = {
    ("road", "toward_camera", "woman"):
        "A quiet tree-lined road in soft afternoon daylight. A woman moves toward the camera. "
        "The woman " + FIXED,
    ("campus_path", "left_to_right", "man"):
        "A university campus path between brick buildings and green lawns on a bright day. "
        "A man moves from left to right across the frame. The man " + FIXED,
    ("city_street", "right_to_left", "person"):
        "A modern city street with shop fronts and tall buildings in warm evening light. "
        "A person moves from right to left across the frame. The person " + FIXED,
}


@pytest.mark.parametrize("key", list(SNAPSHOTS))
def test_prompt_snapshots(key):
    scene_id, direction, subject = key
    desc = scenes.scene_description(scene_id, "")
    assert scenes.build_prompt(desc, direction, subject) == SNAPSHOTS[key]


def test_prompt_typed_scene_wins_and_is_tidied():
    desc = scenes.scene_description("road", "  rainy night market with neon signs ")
    assert scenes.build_prompt(desc, "toward_camera", "woman") == (
        "Rainy night market with neon signs. A woman moves toward the camera. The woman " + FIXED)


def test_prompt_without_scene_and_bad_values():
    assert scenes.build_prompt(None, "sideways", "robot") == (
        "A person moves toward the camera. The person " + FIXED)


def test_no_subtle_body_movement_prompt_left():
    hits = []
    for base in (ROOT / "restylemotion-api", ROOT / "frontend" / "app", ROOT / "frontend" / "components"):
        for p in base.rglob("*"):
            if p.suffix in (".py", ".ts", ".tsx", ".md", ".json") and "tests" not in p.parts \
                    and "node_modules" not in p.parts and ".next" not in p.parts \
                    and p.name != "results.json":  # saved history, not a default
                if "subtle body movement" in p.read_text(encoding="utf-8", errors="ignore"):
                    hits.append(str(p))
    assert hits == []


# ── Scenes ────────────────────────────────────────────────────────────────────

def test_presets_have_required_scenes():
    with open(os.path.join(scenes.SCENE_DIR, "presets.json"), encoding="utf-8") as f:
        presets = json.load(f)
    assert [p["id"] for p in presets] == [
        "road", "campus_path", "park", "city_street", "mall_entrance", "studio"]
    for p in presets:
        assert p["label"] and p["description"] and p["image"]


def test_missing_preset_image_gets_placeholder(tmp_path, monkeypatch):
    shutil.copy(os.path.join(scenes.SCENE_DIR, "presets.json"), tmp_path / "presets.json")
    monkeypatch.setattr(scenes, "SCENE_DIR", str(tmp_path))
    presets = scenes.load_presets()
    for p in presets:
        img = Image.open(tmp_path / p["image"])
        assert img.size == (1920, 1080)


# ── First-frame composer ──────────────────────────────────────────────────────

@pytest.fixture()
def tryon_img(tmp_path) -> str:
    """A fake try-on result: dark 'person' on a white background, 768×1024."""
    img = Image.new("RGB", (768, 1024), (255, 255, 255))
    arr = np.array(img)
    arr[100:980, 300:470] = (40, 60, 120)
    p = tmp_path / "tryon.png"
    Image.fromarray(arr).save(p)
    return str(p)


@pytest.fixture()
def bg_img(tmp_path) -> str:
    p = tmp_path / "bg.jpg"
    Image.new("RGB", (1920, 1080), (120, 160, 90)).save(p)
    return str(p)


@pytest.fixture(autouse=True)
def outputs_to_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(scenes, "OUT_DIR", str(tmp_path / "out"))


@pytest.mark.parametrize("aspect,size", [("16:9", (1280, 720)), ("9:16", (720, 1280))])
def test_composer_output_size(tryon_img, bg_img, aspect, size):
    out = scenes.compose_first_frame(tryon_img, bg_img, "toward_camera", aspect)
    assert Image.open(out).size == size


def test_composer_typed_scene_uses_gradient(tryon_img):
    out = scenes.compose_first_frame(tryon_img, None, "left_to_right", "16:9")
    assert Image.open(out).size == (1280, 720)


def _person_box(path):
    arr = np.array(Image.open(path).convert("RGB")).astype(int)
    blue = (arr[..., 2] - arr[..., 0] > 40)  # the fake person is blue-ish, the bg is green
    ys, xs = np.nonzero(blue)
    return ys.min(), ys.max(), xs.min(), xs.max()


def test_composer_places_person_for_walking(tryon_img, bg_img):
    W, H = 1280, 720
    y0, y1, x0, x1 = _person_box(scenes.compose_first_frame(tryon_img, bg_img, "left_to_right"))
    assert abs((y1 - y0) / H - 0.65) < 0.03          # about 65 % of the frame height
    assert abs(y1 / H - scenes.GROUND_Y) < 0.02       # feet on the ground line (lower third)
    assert (x0 + x1) / 2 < W * 0.4                    # room to walk to the right
    y0, y1, x0, x1 = _person_box(scenes.compose_first_frame(tryon_img, bg_img, "right_to_left"))
    assert (x0 + x1) / 2 > W * 0.6


def test_composer_finds_the_ground_in_an_unknown_photo(tryon_img, tmp_path):
    """Uploaded photo: plain ground at the bottom, but a busy flower bed in the bottom middle.
    The feet go to the bottom strip (not over the 'buildings' higher up) and beside the flower bed."""
    W, H = 1280, 720
    rng = np.random.default_rng(1)
    arr = np.full((H, W, 3), (120, 160, 90), np.uint8)
    arr[int(H * .30):int(H * .78)] = rng.integers(60, 200, (int(H * .78) - int(H * .30), W, 1))   # buildings
    arr[int(H * .78):, 520:760] = rng.integers(60, 200, (H - int(H * .78), 240, 1))                # flower bed
    arr[..., 2] = np.minimum(arr[..., 2], arr[..., 0])   # nothing blue-ish except the fake person
    bg = tmp_path / "busy.png"
    Image.fromarray(arr).save(bg)
    y0, y1, x0, x1 = _person_box(scenes.compose_first_frame(tryon_img, str(bg), "toward_camera",
                                                            auto_ground=True))
    assert abs(y1 / H - scenes.AUTO_GROUND_Y) < 0.02
    assert not (520 < (x0 + x1) / 2 < 760)
    # Built-in scenes keep the fixed spot.
    y0, y1, x0, x1 = _person_box(scenes.compose_first_frame(tryon_img, str(bg), "toward_camera"))
    assert abs(y1 / H - scenes.GROUND_Y) < 0.02 and abs((x0 + x1) / 2 - W / 2) < 12


def test_composer_draws_contact_shadow(tryon_img, bg_img):
    out = np.array(Image.open(scenes.compose_first_frame(tryon_img, bg_img, "toward_camera")))
    feet_y = int(720 * scenes.GROUND_Y)
    beside_feet = out[feet_y + 3, 640 + 30].astype(int)   # next to the feet, inside the shadow
    far_away = out[feet_y + 3, 40].astype(int)
    assert beside_feet.sum() < far_away.sum() - 15


# ── Background job (fake steps) ───────────────────────────────────────────────

@pytest.fixture()
def job_env(tmp_path, monkeypatch, tryon_img):
    import generation
    from routes import generate

    fake_pipeline = types.ModuleType("pipeline")
    fake_pipeline.validate_person_image = lambda p: None
    fake_pipeline.apply_background = lambda t, b: t
    monkeypatch.setitem(sys.modules, "pipeline", fake_pipeline)
    monkeypatch.setenv("DEMO_MODE", "false")

    stages = []
    orig_set = generate._set

    def spy_set(job_id, **kw):
        if "stage" in kw and (not stages or stages[-1] != kw["stage"]):
            stages.append(kw["stage"])
        orig_set(job_id, **kw)

    monkeypatch.setattr(generate, "_set", spy_set)
    monkeypatch.setattr(scenes, "compose_first_frame", lambda t, bg, d, a: t)
    video = tmp_path / "v.mp4"; video.write_bytes(b"v")
    calls = {}

    def fake_tryon(person, garment, category, desc, quality, cb):
        calls["tryon"] = (category, desc, quality)
        cb("Waiting in the Space queue: position 1 of 2")
        return tryon_img

    def fake_video(image, prompt, duration, quality, cb):
        calls["video"] = (prompt, duration, quality)
        return str(video)

    monkeypatch.setattr(generation, "run_tryon", fake_tryon)
    monkeypatch.setattr(generation, "run_video", fake_video)

    def params(**kw):
        p = dict(person_path=tryon_img, garment_path=tryon_img, category="upper", desc="shirt",
                 quality="draft", mode="ad", prompt="A woman walks.", duration=4.0, user_id="",
                 background_label="Road", scene_bg_path=None, direction="toward_camera",
                 aspect="16:9", subject="woman", ad_script="", voice_lang="en")
        p.update(kw)
        return p

    def run(p):
        generate._jobs["j"] = generate._new_job(p["mode"])
        generate._run_job("j", p)
        return generate._jobs["j"]

    return types.SimpleNamespace(params=params, run=run, stages=stages, calls=calls,
                                 generation=generation, monkeypatch=monkeypatch)


def test_ad_job_stages_and_result(job_env):
    job = job_env.run(job_env.params())
    assert job_env.stages == ["tryon", "scene", "ad_video", "done"]
    assert job["status"] == "done"
    assert job["tryon_url"] and job["composed_url"] and job["ai_video_url"]
    assert job["notices"] == [] and job["ai_video_error"] is None
    assert job_env.calls["tryon"] == ("upper", "shirt", "draft")
    assert job_env.calls["video"] == ("A woman walks.", 4.0, "draft")


def test_classic_job_stages(job_env):
    job = job_env.run(job_env.params(mode="classic", bg_path="x.png"))
    assert job_env.stages == ["tryon", "background", "ai_video", "done"]
    assert job["status"] == "done"


def test_video_failure_still_done_with_notice(job_env):
    from generation import StepFailed

    def failing(*a):
        raise StepFailed("The free GPU quota of this account is used up. It refills in 0:10:00.",
                         "Exception: You have exceeded your ZeroGPU quota")

    job_env.monkeypatch.setattr(job_env.generation, "run_video", failing)
    job = job_env.run(job_env.params())
    assert job["status"] == "done"
    assert job["ai_video_url"] is None and job["composed_url"]
    assert job["notices"] == ["The free GPU quota of this account is used up. It refills in 0:10:00."]
    assert job["error"].startswith("Exception: You have exceeded")


def test_tryon_failure_is_error_with_details(job_env):
    from generation import StepFailed

    def failing(*a):
        raise StepFailed("Could not reach the IDM-VTON Space.", "ConnectError: Could not fetch config")

    job_env.monkeypatch.setattr(job_env.generation, "run_tryon", failing)
    job = job_env.run(job_env.params())
    assert job["status"] == "error"
    assert job["error"] == ("Could not reach the IDM-VTON Space. "
                            "(Details: ConnectError: Could not fetch config)")


def test_voiceover_failure_keeps_silent_video(job_env, monkeypatch):
    import tts
    monkeypatch.setattr(tts, "synthesize", lambda *a: (_ for _ in ()).throw(OSError("no network")))
    job = job_env.run(job_env.params(ad_script="New summer collection."))
    assert job_env.stages == ["tryon", "scene", "ad_video", "voiceover", "done"]
    assert job["status"] == "done" and job["ai_video_url"]
    assert job["notices"][0].startswith("The voice-over could not be made, so the video is silent.")


def test_voiceover_success_replaces_video(job_env, monkeypatch, tmp_path):
    import tts
    voiced = tmp_path / "voiced.mp4"; voiced.write_bytes(b"vv")
    monkeypatch.setattr(tts, "add_voiceover", lambda v, t, l, s: (str(voiced), None))
    job = job_env.run(job_env.params(ad_script="Hello"))
    assert job["ai_video_url"] == "/outputs/voiced.mp4"
    assert job["notices"] == []


def test_classic_single_clip_gets_a_voiceover_too(job_env, monkeypatch, tmp_path):
    import tts
    voiced = tmp_path / "voiced.mp4"; voiced.write_bytes(b"vv")
    seen = []
    monkeypatch.setattr(tts, "add_voiceover", lambda v, t, l, s: (seen.append((t, l, s)), (str(voiced), None))[1])
    job = job_env.run(job_env.params(mode="classic", bg_path="x.png", ad_script="Try it today.",
                                     voice_lang="ur", subject="man"))
    assert job_env.stages == ["tryon", "background", "ai_video", "voiceover", "done"]
    assert job["ai_video_url"] == "/outputs/voiced.mp4" and seen == [("Try it today.", "ur", "man")]


def test_queue_status_goes_into_stage_detail(job_env, monkeypatch):
    from routes import generate
    seen = []
    orig = generate._set
    monkeypatch.setattr(generate, "_set", lambda j, **kw: (seen.append(kw.get("stage_detail")), orig(j, **kw)))
    job_env.run(job_env.params())
    assert "Waiting in the Space queue: position 1 of 2" in seen


# ── generation.py routing (fake hf_spaces) ────────────────────────────────────

def test_category_routing(monkeypatch, tmp_path):
    import generation, hf_spaces
    calls = []
    out = tmp_path / "r.png"; out.write_bytes(b"r")
    monkeypatch.setattr(generation, "OUT_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(generation, "_clean_inputs", lambda p, g: (p, g))
    monkeypatch.setattr(hf_spaces, "tryon_upper", lambda p, g, d, q, cb: calls.append(("idm", d, q)) or str(out))
    monkeypatch.setattr(hf_spaces, "tryon_ootd", lambda p, g, c, q, cb: calls.append(("ootd", c, q)) or str(out))
    monkeypatch.setenv("DEMO_MODE", "false")
    for cat in ("upper", "lower", "dress"):
        generation.run_tryon("p.png", "g.png", cat, "shirt", "draft")
    assert calls == [("idm", "shirt", "draft"), ("ootd", "Lower-body", "draft"), ("ootd", "Dress", "draft")]


def test_space_error_becomes_step_failed(monkeypatch, tmp_path):
    import generation, hf_spaces
    monkeypatch.setattr(generation, "_clean_inputs", lambda p, g: (p, g))

    def quota(*a):
        raise hf_spaces.QuotaError("The free GPU quota of this account is used up.", "detail")

    monkeypatch.setattr(hf_spaces, "tryon_upper", quota)
    monkeypatch.setenv("DEMO_MODE", "false")
    with pytest.raises(generation.StepFailed) as ei:
        generation.run_tryon("p", "g", "upper", "s")
    assert ei.value.message == "The free GPU quota of this account is used up."
    assert ei.value.detail == "detail"


def test_demo_mode_never_calls_spaces(monkeypatch, tmp_path):
    import generation, hf_spaces
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setattr(generation, "DEMO_DIR", str(tmp_path / "demo"))
    monkeypatch.setattr(generation, "OUT_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(hf_spaces, "call_space", lambda *a, **k: pytest.fail("Space called in demo mode"))
    path = generation.run_tryon("p", "g", "dress", "s")
    assert os.path.exists(path)


def test_index_error_becomes_pose_message(monkeypatch, tmp_path):
    import generation, hf_spaces
    monkeypatch.setattr(generation, "_clean_inputs", lambda p, g: (p, g))
    monkeypatch.setattr(generation, "DEBUG_DIR", str(tmp_path / "debug"))
    person = tmp_path / "p.png"; person.write_bytes(b"p")

    def boom(*a):
        raise hf_spaces.SpaceError("The IDM-VTON Space returned an error.", "AppError: 'IndexError'")

    monkeypatch.setattr(hf_spaces, "tryon_upper", boom)
    monkeypatch.setenv("DEMO_MODE", "false")
    with pytest.raises(generation.StepFailed) as ei:
        generation.run_tryon(str(person), str(person), "upper", "s")
    assert ei.value.message == generation.POSE_MESSAGE
    assert (tmp_path / "debug" / "last_tryon_person.png").exists()
