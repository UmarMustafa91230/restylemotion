"""
moving_bg.py – a real, moving background behind the generated person.

When the video model moves the camera it repaints the surroundings (a real building changes, or looks
doubled). So the model only animates the person, in front of a plain green or blue screen. Here the
screen is removed frame by frame and the user's own photo is put behind, moving like a camera that
goes along with the person. The place stays exactly the photo: nothing in it is invented.
"""
from __future__ import annotations

import io
import os
import subprocess
from typing import Optional

import cv2
import numpy as np
from PIL import Image

from media import H264, ffmpeg_exe

FPS = 24
KEYS = {"green": (0, 190, 70), "blue": (20, 60, 210)}      # RGB of the screen
HORIZON = 0.56                                             # the photo grows / shrinks around this height
SHOT_ZOOM = {"wide": 1.0, "full": 1.04, "knee": 1.10, "waist": 1.20, "close": 1.35}
MELT_HIGH = 0.22                                           # see person_solid
OVERLAP = {"green": (1, (0, 2)), "blue": (2, (0, 1))}      # screen channel, other channels


def photo_crop(img: Image.Image, tw: int, th: int) -> Image.Image:
    """Fill (tw, th). From a photo taller than needed, more sky than ground is cut away, so the place
    and the ground the person stands on stay in the picture."""
    iw, ih = img.size
    scale = max(tw / iw, th / ih)
    nw, nh = max(tw, round(iw * scale)), max(th, round(ih * scale))
    x, y = (nw - tw) // 2, round((nh - th) * 0.71)
    return img.resize((nw, nh), Image.LANCZOS).crop((x, y, x + tw, y + th))


def _excess(rgb: np.ndarray, key: str) -> np.ndarray:
    """How much the screen colour sticks out of the other two channels (0 on white, grey, skin)."""
    c, (a, b) = OVERLAP[key]
    f = rgb.astype(np.float32)
    return f[..., c] - np.maximum(f[..., a], f[..., b])


def choose_key(rgb: np.ndarray, alpha: np.ndarray) -> str:
    """The screen colour that the person does not wear."""
    person = rgb[alpha > 127]
    if not len(person):
        return "green"
    share = {k: float((_excess(person[None], k) > 30).mean()) for k in KEYS}
    return "green" if share["green"] <= share["blue"] + 0.02 else "blue"


def _border(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    return np.concatenate([rgb[:int(h * 0.5), :int(w * 0.05)].reshape(-1, 3),
                           rgb[:int(h * 0.5), int(w * 0.95):].reshape(-1, 3)])


def screen_ok(rgb: np.ndarray, key: str) -> bool:
    """False when the model painted something over the screen."""
    return float((_excess(_border(rgb)[None], key) > 45).mean()) > 0.9


def screen_kept(clip: str, key: str) -> bool:
    """Is the screen still plain in the whole clip?"""
    from ad_media import read_frames
    frames = read_frames(clip, samples=6)[0]
    return all(screen_ok(cv2.cvtColor(f, cv2.COLOR_BGR2RGB), key) for f in frames)


def person_solid(clip: str, key: str) -> bool:
    """Does the person stay solid? Sometimes the model lets them melt into the screen: then the
    half-transparent area grows from a thin outline (under 20 % of the person) to a large part."""
    from ad_media import read_frames
    for f in read_frames(clip, samples=8)[0]:
        rgb = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
        screen = float(np.median(_excess(_border(rgb)[None], key)))
        alpha = 1 - np.clip(_excess(rgb, key) / max(screen, 1.0), 0, 1)
        solid = int((alpha >= 0.8).sum())
        if int(((alpha > 0.2) & (alpha < 0.8)).sum()) > MELT_HIGH * max(solid, 1):
            return False
    return True


def cut_out(rgb: np.ndarray, key: str) -> tuple[np.ndarray, np.ndarray]:
    """(person without the screen's colour cast, alpha 0..1) of one frame."""
    if not screen_ok(rgb, key):
        from pipeline import remove
        buf = io.BytesIO()
        Image.fromarray(rgb).save(buf, "PNG")
        mask = np.array(Image.open(io.BytesIO(remove(buf.getvalue(), only_mask=True))).convert("L"))
        return rgb, mask.astype(np.float32) / 255.0
    excess = _excess(rgb, key)
    full = float(np.median(_excess(_border(rgb)[None], key)))
    alpha = 1.0 - np.clip((excess / full - 0.12) / 0.55, 0.0, 1.0)
    # Compression noise on the screen: nothing that small belongs to the person.
    solid = (alpha > 0.5).astype(np.uint8)
    num, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if num > 1:
        biggest = stats[1:, cv2.CC_STAT_AREA].max()
        keep = np.isin(labels, [i for i in range(1, num) if stats[i, cv2.CC_STAT_AREA] > 0.01 * biggest])
        alpha *= cv2.dilate(keep.astype(np.uint8), np.ones((7, 7), np.uint8))
    c, (a, b) = OVERLAP[key]
    out = rgb.copy()
    out[..., c] = np.minimum(rgb[..., c], np.maximum(rgb[..., a], rgb[..., b]))
    # The outermost pixels are a mix of person and screen. They get the colour found just inside the
    # person, otherwise a thin coloured line stays around the clothes.
    inside = cv2.erode((alpha > 0.97).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
    weight = cv2.GaussianBlur(inside, (0, 0), 2.0)
    near = cv2.GaussianBlur(out.astype(np.float32) * inside[..., None], (0, 0), 2.0) / (weight[..., None] + 1e-4)
    edge = (inside < 0.5) & (weight > 0.01)
    out[edge] = np.clip(near[edge], 0, 255).astype(np.uint8)
    alpha = np.clip((cv2.GaussianBlur(alpha, (0, 0), 0.7) - 0.35) / 0.6, 0, 1)      # half a pixel tighter
    return out, alpha.astype(np.float32)


def camera_path(kind: str, direction: str, clip: int, t: float) -> tuple[float, float]:
    """(zoom, sideways shift -1..1 of the spare width) of the photo at time t (0..1)."""
    if kind == "locomotion":
        if direction == "left_to_right":
            return 1.28, -0.9 + 1.8 * t
        if direction == "right_to_left":
            return 1.28, 0.9 - 1.8 * t
        return 1.30 - 0.28 * t, 0.0               # walking to the viewer: the place falls back
    if clip % 3 == 1:
        return 1.02 + 0.14 * t, 0.0               # slowly closer
    if clip % 3 == 2:
        return 1.16, -0.8 + 1.6 * t               # slowly to the right
    return 1.16, 0.8 - 1.6 * t                    # slowly to the left


def _background(plate: np.ndarray, size: tuple[int, int], zoom: float, shift: float) -> np.ndarray:
    W, H = size
    ph, pw = plate.shape[:2]
    s = W / pw * zoom
    ax, ay = pw / 2, ph * HORIZON
    spare = (pw * s - W) / 2
    m = np.float32([[s, 0, W / 2 - ax * s - shift * spare], [0, s, H * HORIZON - ay * s]])
    return cv2.warpAffine(plate, m, (W, H), flags=cv2.INTER_AREA if s < 0.7 else cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def _shadow(frame: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """A soft contact shadow under the shoes, when they are in the picture."""
    H, W = alpha.shape
    rows = np.nonzero((alpha > 0.5).sum(1) > 2)[0]
    if not len(rows) or rows.max() > 0.985 * H:
        return frame
    feet, height = int(rows.max()), int(rows.max() - rows.min())
    cols = np.nonzero((alpha[max(0, feet - height // 12):feet + 1] > 0.5).any(0))[0]
    if not len(cols):
        return frame
    sh = np.zeros((H, W), np.float32)
    cv2.ellipse(sh, (int(cols.mean()), feet - height // 80), (int(np.ptp(cols) * 0.6) + 8, max(4, height // 45)),
                0, 0, 360, 1.0, -1)
    sh = cv2.GaussianBlur(sh, (0, 0), max(2.0, height / 70))
    return frame * (1 - 0.5 * sh)[..., None]


def put_behind(clip: str, photo: str, out: str, *, size: tuple[int, int], key: str, shot: str = "wide",
               kind: str = "stationary", direction: str = "toward_camera", number: int = 1) -> tuple[bool, str]:
    """The person of `clip` in front of the moving `photo`, at 24 frames a second. (ok, error)."""
    W, H = size
    with Image.open(photo) as im:
        plate = np.array(photo_crop(im.convert("RGB"), int(W * 1.5), int(H * 1.5)))
    tmp = out + ".24.mp4"
    try:
        # In-between frames are made while the background is still plain: only the person moves there.
        r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", clip, "-an", "-vf",
                            f"tpad=stop_mode=clone:stop=2,minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:"
                            f"me_mode=bidir:vsbmc=1,format=yuv444p",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "8", tmp],
                           capture_output=True, timeout=300)
        if r.returncode:
            return False, r.stderr.decode(errors="ignore")[-300:]
        cap = cv2.VideoCapture(tmp)
        total = max(2, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        enc = subprocess.Popen([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", *H264, "-pix_fmt", "yuv420p",
                                "-movflags", "+faststart", out], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        i = 0
        try:
            while True:
                ok, bgr = cap.read()
                if not ok:
                    break
                fg, alpha = cut_out(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), key)
                fg = cv2.resize(fg, (W, H), interpolation=cv2.INTER_LANCZOS4)
                alpha = np.clip(cv2.resize(alpha, (W, H), interpolation=cv2.INTER_CUBIC), 0, 1)
                zoom, shift = camera_path(kind, direction, number, min(1.0, i / (total - 1)))
                bg = _background(plate, (W, H), zoom * SHOT_ZOOM.get(shot, 1.0), shift).astype(np.float32)
                bg = _shadow(bg, alpha)
                a = alpha[..., None]
                enc.stdin.write(np.clip(fg * a + bg * (1 - a), 0, 255).astype(np.uint8).tobytes())
                i += 1
        finally:
            cap.release()
            enc.stdin.close()
            err = enc.stderr.read().decode(errors="ignore")[-300:]
            enc.wait(timeout=120)
        return (enc.returncode == 0 and i > 1), err
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:300]
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
