"""
scenes.py – Advertisement mode: scene presets, first-frame composer and prompt builder.
No image generation: preset photos come from scene_presets/ (placeholders are drawn if a photo is missing),
typed scenes get a neutral gradient and only change the prompt.
"""
import os, json, uuid
from typing import Optional

import cv2
import numpy as np
from PIL import Image

SCENE_DIR = os.path.join(os.path.dirname(__file__), "scene_presets")
OUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")

ASPECTS = {"16:9": (1280, 720), "9:16": (720, 1280)}
DIRECTIONS = ("toward_camera", "left_to_right", "right_to_left")
SUBJECTS = ("woman", "man", "person")

PERSON_HEIGHT = 0.65   # fraction of the frame height
GROUND_Y = 0.85        # feet line, inside the lower third


# ── Presets ───────────────────────────────────────────────────────────────────

def load_presets() -> list[dict]:
    with open(os.path.join(SCENE_DIR, "presets.json"), encoding="utf-8") as f:
        presets = json.load(f)
    for p in presets:
        ensure_preset_image(p)
    return presets


def get_preset(scene_id: str) -> dict:
    for p in load_presets():
        if p["id"] == scene_id:
            return p
    raise ValueError(f"Unknown scene '{scene_id}'.")


def preset_image_path(p: dict) -> str:
    return os.path.join(SCENE_DIR, p["image"])


def ensure_preset_image(p: dict) -> str:
    """Draw a simple 16:9 placeholder if the user has not dropped a photo in yet."""
    path = preset_image_path(p)
    if not os.path.exists(path):
        _draw_placeholder(p["id"]).save(path, quality=90)
    return path


def _vgrad(h: int, w: int, top, bot) -> np.ndarray:
    t = np.linspace(0, 1, h)[:, None, None]
    return (np.array(top) * (1 - t) + np.array(bot) * t).repeat(w, axis=1).astype(np.uint8)


def _draw_placeholder(scene_id: str, w: int = 1920, h: int = 1080) -> Image.Image:
    hz = int(h * 0.55)  # horizon
    palettes = {
        "road":           ((150, 190, 230), (225, 235, 245), (95, 140, 80), (60, 100, 55)),
        "campus_path":    ((160, 200, 235), (230, 238, 245), (110, 160, 90), (70, 120, 60)),
        "park":           ((170, 210, 240), (235, 240, 240), (100, 165, 85), (55, 115, 50)),
        "city_street":    ((120, 140, 170), (200, 205, 215), (120, 120, 125), (80, 80, 85)),
        "mall_entrance":  ((200, 210, 220), (235, 238, 240), (190, 185, 180), (150, 145, 140)),
        "studio":         ((235, 235, 238), (215, 215, 220), (205, 205, 210), (180, 180, 186)),
    }
    sky_t, sky_b, gr_t, gr_b = palettes.get(scene_id, palettes["studio"])
    img = np.zeros((h, w, 3), np.uint8)
    img[:hz] = _vgrad(hz, w, sky_t, sky_b)
    img[hz:] = _vgrad(h - hz, w, gr_t, gr_b)
    bgr = lambda c: tuple(int(v) for v in c[::-1])
    img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    cx = w // 2

    def path(top_w, bot_w, colour):
        pts = np.array([[cx - top_w, hz], [cx + top_w, hz], [cx + bot_w, h], [cx - bot_w, h]], np.int32)
        cv2.fillPoly(img, [pts], bgr(colour))

    if scene_id == "road":
        path(30, w // 2, (85, 85, 90))
        for i in range(8):
            y0, y1 = hz + int((h - hz) * (i / 8) ** 1.6), hz + int((h - hz) * ((i + 0.5) / 8) ** 1.6)
            cv2.line(img, (cx, y0), (cx, y1), bgr((240, 240, 230)), max(2, (y1 - hz) // 40))
    elif scene_id == "campus_path":
        for x in range(0, w, 260):
            cv2.rectangle(img, (x + 20, hz - 160), (x + 220, hz), bgr((190, 170, 150)), -1)
            for wx in range(x + 40, x + 210, 45):
                cv2.rectangle(img, (wx, hz - 130), (wx + 25, hz - 95), bgr((120, 140, 170)), -1)
        path(40, w // 3, (215, 200, 170))
    elif scene_id == "park":
        for x in range(60, w, 220):
            cv2.circle(img, (x, hz - 60), 90, bgr((60, 120, 60)), -1)
            cv2.rectangle(img, (x - 10, hz - 20), (x + 10, hz + 20), bgr((90, 70, 50)), -1)
        path(30, w // 4, (200, 185, 150))
    elif scene_id == "city_street":
        rng = np.random.default_rng(3)
        for x in range(0, w, 160):
            top = hz - int(rng.integers(200, 520))
            cv2.rectangle(img, (x, top), (x + 150, hz), bgr((70 + x % 50, 80, 100)), -1)
        path(60, w // 2 + 200, (150, 150, 155))
    elif scene_id == "mall_entrance":
        cv2.rectangle(img, (int(w * 0.15), int(h * 0.12)), (int(w * 0.85), hz), bgr((160, 185, 200)), -1)
        for x in range(int(w * 0.15), int(w * 0.85), 120):
            cv2.line(img, (x, int(h * 0.12)), (x, hz), bgr((90, 100, 110)), 4)
        cv2.rectangle(img, (cx - 160, hz - 300), (cx + 160, hz), bgr((60, 70, 80)), -1)
    elif scene_id == "studio":
        img = cv2.cvtColor(_vgrad(h, w, (240, 240, 243), (190, 190, 196)), cv2.COLOR_RGB2BGR)
    img = cv2.GaussianBlur(img, (0, 0), 1.5)
    return Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))


def neutral_background(size: tuple[int, int]) -> Image.Image:
    """Typed scenes: a soft neutral gradient with a slightly darker floor."""
    w, h = size
    hz = int(h * 0.6)
    arr = np.zeros((h, w, 3), np.uint8)
    arr[:hz] = _vgrad(hz, w, (226, 228, 232), (204, 206, 210))
    arr[hz:] = _vgrad(h - hz, w, (188, 186, 184), (160, 158, 156))
    return Image.fromarray(cv2.GaussianBlur(arr, (0, 0), 3))


# ── Prompt builder ────────────────────────────────────────────────────────────

FIXED_CLAUSES = (
    "walks with a confident, natural stride, arms swinging gently, full body visible, "
    "static shot with fixed framing, the background stays sharp and still, "
    "clothes and hair moving naturally. "
    "Face, hair and outfit stay exactly the same"
)

_DIRECTION_TEXT = {
    "toward_camera": "moves toward the camera",
    "left_to_right": "moves from left to right across the frame",
    "right_to_left": "moves from right to left across the frame",
}


def _sentence(text: str) -> str:
    text = " ".join((text or "").split()).rstrip(" .")
    return (text[0].upper() + text[1:] + ".") if text else ""


def build_prompt(scene: Optional[str], direction: str = "toward_camera", subject: str = "person") -> str:
    subject = subject if subject in SUBJECTS else "person"
    direction = direction if direction in DIRECTIONS else "toward_camera"
    parts = [
        _sentence(scene or ""),
        f"A {subject} {_DIRECTION_TEXT[direction]}.",
        f"The {subject} {FIXED_CLAUSES}.",
    ]
    return " ".join(p for p in parts if p)


def scene_description(scene_id: Optional[str], scene_text: Optional[str]) -> Optional[str]:
    """Typed text wins (also describes an uploaded photo); otherwise the preset sentence."""
    if scene_text and scene_text.strip():
        return scene_text.strip()
    if scene_id:
        try:
            return get_preset(scene_id)["description"]
        except ValueError:
            return None
    return None


# ── First-frame composer ──────────────────────────────────────────────────────

def _person_cutout(tryon_path: str) -> tuple[np.ndarray, np.ndarray]:
    """Return (rgb, alpha 0..255) cropped tight around the person."""
    from pipeline import _extract_person_mask
    rgb = np.array(Image.open(tryon_path).convert("RGB"))
    mask = _extract_person_mask(rgb)
    ys, xs = np.nonzero(mask > 127)
    if len(ys) == 0:
        raise ValueError("Could not find the person in the try-on result.")
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return rgb[y0:y1, x0:x1], mask[y0:y1, x0:x1]


def _match_colour(fg: np.ndarray, alpha: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """Pull the person's brightness and colour cast part of the way toward the background (LAB)."""
    fg_lab = cv2.cvtColor(fg, cv2.COLOR_RGB2LAB).astype(np.float32)
    bg_lab = cv2.cvtColor(bg, cv2.COLOR_RGB2LAB).astype(np.float32)
    sel = alpha > 127
    if not sel.any():
        return fg
    shift = (bg_lab.reshape(-1, 3).mean(0) - fg_lab[sel].mean(0)) * np.array([0.25, 0.15, 0.15])
    shift[0] = np.clip(shift[0], -25, 25)
    fg_lab = np.clip(fg_lab + shift, 0, 255).astype(np.uint8)
    return cv2.cvtColor(fg_lab, cv2.COLOR_LAB2RGB)


AUTO_GROUND_Y = 0.93      # feet line for photos we know nothing about: the ground nearest the camera
AUTO_SEARCH = 0.22        # how far (fraction of the width) the character may move sideways to find it


def find_standing_spot(bg: np.ndarray, pw: int, prefer_cx: float) -> tuple[int, int]:
    """
    (centre x, feet y) for a photo whose layout is unknown (an uploaded or generated background).
    In almost every outdoor photo the walkable ground is the strip at the bottom of the frame, while
    the middle holds buildings, trees and the horizon. So the feet go near the bottom edge, and the
    character is moved sideways to the calmest part of that strip (open paving or road rather than
    flower beds, railings, kerbs or decorations). A heuristic, not scene understanding.
    """
    H, W = bg.shape[:2]
    feet = int(H * AUTO_GROUND_Y)
    grey = cv2.GaussianBlur(cv2.cvtColor(bg.astype(np.uint8), cv2.COLOR_RGB2GRAY), (0, 0), 2).astype(np.float32)
    edges = np.abs(cv2.Sobel(grey, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(grey, cv2.CV_32F, 0, 1))
    strip = edges[int(H * 0.80):int(H * 0.98)]
    clutter = strip.mean(0)                                   # per column: how busy the ground strip is
    half = max(4, int(pw * 0.45))
    typical = float(clutter.mean()) + 1e-6
    best, best_score = prefer_cx, None
    for cx in np.arange(prefer_cx - AUTO_SEARCH * W, prefer_cx + AUTO_SEARCH * W + 1, max(1.0, W * 0.02)):
        if cx - pw / 2 < 0 or cx + pw / 2 > W:
            continue
        window = clutter[int(max(0, cx - half)):int(min(W, cx + half))]
        score = float(window.mean()) / typical + 0.6 * abs(cx - prefer_cx) / (AUTO_SEARCH * W)
        if best_score is None or score < best_score:
            best, best_score = cx, score
    return int(best), feet


# Framing of a shot: how much of the person's height is in the frame, from the head down.
# "wide" is the composed frame itself.
SHOTS = {"full": 1.0, "knee": 0.75, "waist": 0.55, "close": 0.36}


def crop_shot(frame: Image.Image, person: tuple[float, float, float, float],
              shot: str) -> tuple[Image.Image, tuple[float, float, float, float]]:
    """
    (picture, person box) of `frame` cropped to a shot, same proportions as the frame. Boxes are
    (x0, y0, x1, y1) as fractions. The person keeps their sideways position, so someone who walks from
    left to right still has room to walk into. Returns the frame unchanged when a crop would not be closer.
    """
    W, H = frame.size
    x0, y0, x1, y1 = person
    if shot not in SHOTS:
        return frame, person
    ph, pw, cx = (y1 - y0) * H, (x1 - x0) * W, (x0 + x1) / 2 * W
    ch = ph * SHOTS[shot] * (1.18 if shot == "full" else 1.10)
    ch = max(ch, pw * (0.9 if shot == "close" else 1.25) * H / W)
    if ch >= 0.95 * H:
        return frame, person
    cw = ch * W / H
    left = min(max(0.0, cx - cx / W * cw), W - cw)
    top = min(max(0.0, y0 * H - 0.08 * ch), H - ch)
    box = (int(round(left)), int(round(top)), int(round(left + cw)), int(round(top + ch)))
    bw, bh = box[2] - box[0], box[3] - box[1]
    clip = lambda v: round(float(min(1.0, max(0.0, v))), 4)
    return frame.crop(box), (clip((x0 * W - box[0]) / bw), clip((y0 * H - box[1]) / bh),
                             clip((x1 * W - box[0]) / bw), clip((y1 * H - box[1]) / bh))


def compose_first_frame(tryon_path: str, bg_path: Optional[str], direction: str = "toward_camera",
                        aspect: str = "16:9", auto_ground: bool = False) -> str:
    """Place the dressed person in the scene for a walking shot. Returns the JPG path."""
    return compose_scene(tryon_path, bg_path, direction, aspect, auto_ground)[0]


def compose_scene(tryon_path: str, bg_path: Optional[str], direction: str = "toward_camera",
                  aspect: str = "16:9", auto_ground: bool = False,
                  scale: int = 1, screen: Optional[tuple[int, int, int]] = None) -> tuple[str, tuple[float, float, float, float]]:
    """
    (JPG path, person box as fractions x0, y0, x1, y1).
    auto_ground: the background is a photo we did not prepare, so find where the ground is
    (find_standing_spot) instead of using the fixed spot the built-in scenes are drawn for.
    scale: 2 = twice the size, so closer shots cut out of it are still sharp.
    screen: put the person, placed and coloured for this background, on a plain colour instead (PNG);
    moving_bg.py adds the moving background later.
    """
    from moving_bg import photo_crop
    from pipeline import _cover_crop
    W, H = (v * scale for v in ASPECTS.get(aspect, ASPECTS["16:9"]))
    fill = photo_crop if auto_ground else _cover_crop      # our own scenes are drawn for a centre crop
    bg_img = fill(Image.open(bg_path).convert("RGB"), W, H) if bg_path else neutral_background((W, H))
    bg = np.array(bg_img).astype(np.float32)

    fg, alpha = _person_cutout(tryon_path)
    ph = int(H * PERSON_HEIGHT)
    pw = max(1, int(fg.shape[1] * ph / fg.shape[0]))
    if pw > W * 0.9:  # very wide cut-outs (arms out) – keep inside the frame
        pw = int(W * 0.9)
        ph = int(fg.shape[0] * pw / fg.shape[1])
    how = cv2.INTER_AREA if ph <= fg.shape[0] else cv2.INTER_CUBIC
    fg = cv2.resize(fg, (pw, ph), interpolation=how)
    alpha = cv2.resize(alpha, (pw, ph), interpolation=how)

    # Leave room to walk into: left_to_right starts on the left, right_to_left on the right.
    cx = {"left_to_right": 0.30, "right_to_left": 0.70}.get(direction, 0.50) * W
    feet = int(H * GROUND_Y)
    if auto_ground and bg_path:
        cx, feet = find_standing_spot(bg, pw, cx)
    x0 = int(np.clip(cx - pw / 2, 0, W - pw))
    y0 = max(0, feet - ph)

    fg = _match_colour(fg, alpha, bg.astype(np.uint8))

    if screen:
        bg[:] = np.array(screen, np.float32)

    # Soft contact shadow under the feet.
    shadow = np.zeros((H, W), np.float32)
    cv2.ellipse(shadow, (x0 + pw // 2, feet), (max(4, int(pw * 0.45)), max(3, int(ph * 0.025))),
                0, 0, 360, 1.0, -1)
    shadow = cv2.GaussianBlur(shadow, (0, 0), max(2.0, ph * 0.015))
    if not screen:
        bg *= (1 - 0.45 * shadow)[..., None]

    # Feathered edges (eroded first so the white try-on background does not leave a halo).
    alpha = cv2.erode(alpha, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (4 * scale + 1, 4 * scale + 1)))
    a = cv2.GaussianBlur(alpha.astype(np.float32) / 255.0, (0, 0), max(1.0, ph / 400))
    region = bg[y0:y0 + ph, x0:x0 + pw]
    a = a[:region.shape[0], :region.shape[1], None]
    region[:] = fg[:region.shape[0], :region.shape[1]] * a + region * (1 - a)

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"frame_{uuid.uuid4().hex[:8]}.{'png' if screen else 'jpg'}")
    Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).save(out, quality=95)
    return out, (x0 / W, y0 / H, (x0 + pw) / W, (y0 + ph) / H)
