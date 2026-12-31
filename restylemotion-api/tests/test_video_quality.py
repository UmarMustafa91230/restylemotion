"""Framing, cut-out, background check and the automatic better take."""
import cv2
import numpy as np
import pytest
from PIL import Image

import ad_jobs
import ad_media
import pipeline
import scenes


def street(w=1280, h=720, seed=4):
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), 150, np.uint8)
    for _ in range(90):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        cv2.rectangle(img, (x, y), (x + 70, y + 50), [int(v) for v in rng.integers(0, 255, 3)], -1)
    return img


BOX = [0.42, 0.2, 0.58, 0.9]


def test_steady_background_passes_even_when_the_person_moves():
    bg, frames = street(), []
    for i in range(8):
        f = bg.copy()
        cv2.rectangle(f, (560 + i * 8, 150), (700 + i * 8, 640), (40, 60, 200), -1)
        frames.append(f)
    assert ad_media.background_steadiness(frames, BOX)["ok"]


def test_ghosting_and_fading_are_found():
    a, b = street(), street(seed=9)
    ghost = [cv2.addWeighted(a, 1 - i / 10, b, i / 10, 0) for i in range(8)]
    fade = [a] + [cv2.GaussianBlur(a, (0, 0), 1 + i * 2) for i in range(1, 8)]
    assert not ad_media.background_steadiness(ghost, BOX)["ok"]
    assert not ad_media.background_steadiness(fade, BOX)["ok"]


def test_plain_studio_background_is_not_judged():
    assert ad_media.background_steadiness([np.full((720, 1280, 3), 220, np.uint8)] * 5, BOX) is None


@pytest.mark.parametrize("size", [(2560, 1440), (1440, 2560)])
@pytest.mark.parametrize("shot", list(scenes.SHOTS))
def test_shots_keep_proportions_and_the_head(size, shot):
    frame = Image.new("RGB", size)
    person = (0.42, 0.28, 0.58, 0.93) if size[0] > size[1] else (0.3, 0.28, 0.7, 0.93)
    picture, box = scenes.crop_shot(frame, person, shot)
    assert abs(picture.width / picture.height - size[0] / size[1]) < 0.02
    assert box[1] > 0, "the head is inside the frame"
    assert 0 <= box[0] < box[2] <= 1
    if shot != "full":
        assert picture.height < size[1] and box[3] - box[1] > person[3] - person[1]


def test_side_walker_keeps_room_to_walk():
    _, box = scenes.crop_shot(Image.new("RGB", (2560, 1440)), (0.22, 0.28, 0.38, 0.93), "knee")
    assert abs((box[0] + box[2]) / 2 - 0.30) < 0.03


def test_mask_prefers_rembg_and_falls_back_to_colour(monkeypatch):
    img = np.full((300, 200, 3), 255, np.uint8)
    img[60:280, 70:130] = (40, 60, 120)
    import io

    def fake(box):
        m = np.zeros((300, 200), np.uint8)
        m[box] = 255
        buf = io.BytesIO()
        Image.fromarray(m).save(buf, "PNG")
        return lambda data, **k: buf.getvalue()
    monkeypatch.setattr(pipeline, "remove", fake(np.s_[20:280, 60:140]))       # white collar included
    assert pipeline._extract_person_mask(img)[30, 100] == 255
    monkeypatch.setattr(pipeline, "remove", fake(np.s_[0:10, 0:10]))           # missed the person
    assert pipeline._extract_person_mask(img)[150, 100] == 255

    def broken(*a, **k):
        raise RuntimeError("no model")
    monkeypatch.setattr(pipeline, "remove", broken)
    assert pipeline._extract_person_mask(img)[150, 100] == 255


# ── Better take ──────────────────────────────────────────────────────────────

def take(attempt, steady, ghosting, status="completed"):
    return {"number": 1, "status": status, "source": "ai" if status == "completed" else None, "file": f"a{attempt}",
            "provider": "p", "space": "s", "last_frame": None, "seed": attempt, "input_frame": "reference_frame",
            "error": None, "detail": "", "provider_attempts": [], "completed_at": "t", "attempt": attempt,
            "validation": {"metrics": {"background_steady": steady, "background_sharp": 1.0, "ghosting": ghosting}}}


@pytest.mark.parametrize("takes, kept, calls", [
    ([take(1, 0.95, False)], "a1", 1),                                  # good: no extra GPU time
    ([take(1, 0.3, True), take(2, 0.95, False)], "a2", 2),              # the second one is better
    ([take(1, 0.6, True), take(2, 0.2, True)], "a1", 2),                # the second one is worse
    ([take(1, 0.3, True), take(2, 0, False, "failed")], "a1", 2),       # no quota left
])
def test_better_take_is_kept(tmp_path, monkeypatch, takes, kept, calls):
    monkeypatch.setenv("AD_QUALITY_RETRIES", "1")
    store = ad_jobs.AdJobStore(tmp_path)
    store.create({"id": "j", "user_id": "u", "clips": [take(0, 0, False, "pending")]})
    pipe, made = ad_jobs.AdPipeline(store), []

    def generate(job_id, n, retry=False):
        t = takes[len(made)]
        made.append(retry)
        store.update(job_id, lambda r: r["clips"][0].update(t))
    monkeypatch.setattr(pipe, "_generate_clip", generate)
    pipe._run_clip("j", 1)
    clip = store.get("j")["clips"][0]
    assert clip["file"] == kept and clip["status"] == "completed" and len(made) == calls


def test_white_gap_between_arm_and_body_is_cut_out_but_prints_stay():
    img = np.full((600, 400, 3), 255, np.uint8)
    mask = np.zeros((600, 400), np.uint8)
    img[40:560, 130:270], mask[40:560, 130:270] = (30, 40, 90), 255
    img[240:310, 148:156] = 255                  # closed gap next to the arm
    img[180:240, 180:240] = 255                  # white logo on the chest
    out = pipeline._drop_background_slivers(mask, img)
    assert out[275, 152] == 0 and out[210, 210] == 255

    shirt = img.copy()
    shirt[120:300, 130:270] = 255                # white shirt: same colour as the background
    assert (pipeline._drop_background_slivers(mask, shirt)[130:290, 165:265] == 255).all()


# ── Moving background ────────────────────────────────────────────────────────

def test_screen_is_removed_without_a_coloured_edge():
    import moving_bg
    img = np.zeros((480, 832, 3), np.uint8)
    img[:] = moving_bg.KEYS["green"]
    cv2.ellipse(img, (416, 260), (90, 180), 0, 0, 360, (235, 235, 235), -1)      # white clothes
    img = cv2.GaussianBlur(img, (0, 0), 1.2)
    fg, alpha = moving_bg.cut_out(img, "green")
    assert alpha[260, 416] == 1 and alpha[20, 20] == 0
    shown = fg[alpha > 0.1].astype(int)
    assert (shown[:, 1] - np.maximum(shown[:, 0], shown[:, 2])).max() <= 3


def test_screen_colour_is_not_worn():
    import moving_bg
    alpha = np.full((50, 50), 255, np.uint8)
    assert moving_bg.choose_key(np.full((50, 50, 3), (20, 140, 60), np.uint8), alpha) == "blue"
    assert moving_bg.choose_key(np.full((50, 50, 3), (30, 50, 150), np.uint8), alpha) == "green"


@pytest.mark.parametrize("kind, direction", [("locomotion", "toward_camera"), ("locomotion", "left_to_right"),
                                             ("talking", "toward_camera")])
@pytest.mark.parametrize("clip", [1, 2, 3, 4, 5])
def test_background_always_moves_and_never_shows_an_edge(kind, direction, clip):
    import moving_bg
    path = [moving_bg.camera_path(kind, direction, clip, t / 10) for t in range(11)]
    assert path[0] != path[-1] and all(z >= 1.0 and abs(x) <= 1.0 for z, x in path)


def test_person_is_put_in_front_of_the_moving_photo(tmp_path):
    import moving_bg
    w = cv2.VideoWriter(str(tmp_path / "c.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 16, (832, 480))
    f = np.zeros((480, 832, 3), np.uint8)
    f[:] = moving_bg.KEYS["green"][::-1]
    f[100:480, 370:460] = (40, 40, 200)
    for _ in range(16):
        w.write(f)
    w.release()
    Image.fromarray(street()).save(tmp_path / "p.jpg")
    ok, err = moving_bg.put_behind(str(tmp_path / "c.mp4"), str(tmp_path / "p.jpg"), str(tmp_path / "o.mp4"),
                                   size=(1280, 720), key="green", kind="locomotion")
    assert ok, err
    frames, n, fps, width, height = ad_media.read_frames(str(tmp_path / "o.mp4"), 5)
    assert (width, height, fps) == (1280, 720, 24) and 20 <= n <= 26
    assert frames[0][400, 640][2] > 150 and frames[0][400, 640][0] < 90           # the person
    assert np.abs(frames[0][:, :400].astype(int) - frames[-1][:, :400]).mean() > 8   # the photo moved


def test_screen_prompt_names_no_place():
    from prompt_engine.prompt_builder import screen_prompt
    plan = dict(number=3, purpose="Detail", primary="present", primary_phase="point", shot="full",
                camera="Static full-body shot with fixed framing.", ambient=["trees"], topic="the building behind {obj}")
    p = screen_prompt(plan, "man", "a blue shirt", "green")
    assert "building" not in p and "Leaves" not in p and "plain, evenly lit green wall" in p


@pytest.mark.parametrize("fade, solid", [(1.0, True), (0.5, False)])
def test_a_person_melting_into_the_screen_is_noticed(tmp_path, fade, solid):
    import cv2
    import moving_bg
    green = np.array(moving_bg.KEYS["green"][::-1], np.float32)
    w = cv2.VideoWriter(str(tmp_path / "c.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 16, (320, 192))
    for i in range(24):
        f = np.tile(green, (192, 320, 1))
        a = 1.0 if i < 12 else fade
        f[40:180, 120:200] = np.array([60, 70, 160], np.float32) * a + green * (1 - a)
        w.write(f.astype(np.uint8))
    w.release()
    assert moving_bg.person_solid(str(tmp_path / "c.mp4"), "green") is solid
