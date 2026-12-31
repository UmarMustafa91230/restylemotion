"""
ad_media.py – video helpers for the five-scene advertisement (bundled ffmpeg + OpenCV).

  validate_clip()        playable? long enough? moving? still close to the reference frame?
  extract_last_frame()   for "chain" continuity
  fallback_zoom_clip()   non-AI static zoom clip (always labelled as fallback, never as AI)
  normalize_clip()       same size / fps / codec / audio layout for every clip
  join_with_transitions()  crossfades between the clips in order
  mix_audio()            voice-over and optional background music under the joined video
All outputs go to the caller's job directory.
"""
from __future__ import annotations

import os
import subprocess
from typing import Optional

from media import H264, ffmpeg_exe, probe_duration

FPS = 24
TRANSITION = 0.5
SIZES = {"16:9": (1280, 720), "9:16": (720, 1280)}

# Validation thresholds (heuristics, documented as such in the UI). Calibrated on a real Wan 2.2 clip
# whose shirt changed colour (person box 0.56–0.73) vs. an unchanged clip (≥ 0.98).
FROZEN_MOTION = 0.8          # mean abs grey difference between sampled frames (0..255)
LOW_SIMILARITY = 0.45        # centre-strip fallback when the person box is unknown
SCENE_LOW = 0.70             # whole-frame HSV histogram correlation with the reference frame
STEADY_LOW = 0.82            # background of any frame vs. the clip's first frame (the camera never moves)
SHARP_LOW = 0.45             # background detail of the last frames vs. the first frame
SUBJECT_LOW = 0.80           # correlation inside the person's box from the reference frame


def run(args: list[str], timeout: int = 600) -> tuple[bool, str]:
    """Run ffmpeg; returns (ok, last 400 chars of stderr)."""
    try:
        r = subprocess.run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", *args],
                           capture_output=True, timeout=timeout)
        return r.returncode == 0, r.stderr.decode(errors="ignore")[-400:]
    except subprocess.TimeoutExpired:
        return False, "ffmpeg timed out"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:400]


# ── Validation ────────────────────────────────────────────────────────────────

def _hist(img):
    # Coarse, blurred hue/saturation histogram: robust to zoom, small moves and camera motion, but
    # still separates a different scene or a recoloured outfit (tuned on the scene presets).
    # Hue is meaningless for black / white / grey pixels (it jumps between bins after compression),
    # so near-grey pixels are binned by brightness instead.
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2HSV)
    colour = ((hsv[..., 1] > 40) & (hsv[..., 2] > 40)).astype(np.uint8)
    grey = (1 - colour).astype(np.uint8)
    ch = cv2.calcHist([hsv], [0, 1], colour, [12, 6], [0, 180, 0, 256]).flatten()
    gh = cv2.calcHist([hsv], [2], grey, [8], [0, 256]).flatten()
    h = np.concatenate([ch, gh]).astype(np.float32)
    return h / max(1.0, float(h.sum()))


def _similarity(a, b) -> float:
    import cv2
    return float(cv2.compareHist(_hist(a), _hist(b), cv2.HISTCMP_CORREL))


def _center(img, box=None):
    h, w = img.shape[:2]
    if box:  # normalised (x0, y0, x1, y1)
        x0, y0, x1, y1 = box
        return img[int(y0 * h):max(int(y0 * h) + 2, int(y1 * h)), int(x0 * w):max(int(x0 * w) + 2, int(x1 * w))]
    return img[:, int(w * 0.3):int(w * 0.7)]


def subject_box(reference_frame: str, background: Optional[str]) -> Optional[list[float]]:
    """Normalised box of the character in the reference frame: pixels that differ from the plain
    background (cover-cropped exactly like scenes.compose_first_frame does)."""
    if not background or not os.path.exists(background):
        return None
    try:
        import cv2
        import numpy as np
        from PIL import Image
        from pipeline import _cover_crop
        ref = cv2.imread(reference_frame)
        H, W = ref.shape[:2]
        bg = cv2.cvtColor(np.array(_cover_crop(Image.open(background).convert("RGB"), W, H)), cv2.COLOR_RGB2BGR)
        ys, xs = np.nonzero(np.abs(ref.astype(int) - bg.astype(int)).max(2) > 60)
        if len(xs) < 100:
            return None
        x0, x1 = np.percentile(xs, 1) / W, np.percentile(xs, 99) / W
        y0, y1 = np.percentile(ys, 1) / H, np.percentile(ys, 99) / H
        return [round(float(v), 4) for v in (x0, y0, x1, y1)]
    except Exception as e:
        print(f"[ad_media] subject box failed: {type(e).__name__}: {e}")
        return None


def read_frames(path: str, samples: int = 8):
    """(frames sampled evenly, total frame count, fps, width, height)."""
    import cv2
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return [], 0, 0.0, 0, 0
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    cap.release()
    n = len(frames)
    if n == 0:
        return [], 0, fps, w, h
    idx = sorted({round(i * (n - 1) / max(1, samples - 1)) for i in range(samples)})
    return [frames[i] for i in idx], n, fps, w, h


def background_steadiness(frames: list, box: Optional[list] = None) -> Optional[dict]:
    """
    How well the background (everything outside the character's box) holds still and stays sharp.
    The camera does not move, so a background that shifts, doubles, fades or is repainted is the
    "ghosting" fault of the video model. Calibrated on 45 real clips: steady ones keep 0.84-1.0,
    ghosted ones mostly fall to 0.0-0.6 (an object fading in: 0.77) or lose most of their detail. None when there is too little to compare.
    """
    import cv2
    import numpy as np
    if len(frames) < 3:
        return None
    W, H = 320, 180
    x0, y0, x1, y1 = box or (0.30, 0.0, 0.70, 1.0)
    margin = (x1 - x0) * 0.6 if box else 0.0            # arms and steps reach outside the box
    mask = np.ones((H, W), np.uint8)
    mask[int(max(0.0, y0 - 0.06) * H):, int(max(0.0, x0 - margin) * W):int(min(1.0, x1 + margin) * W)] = 0
    if mask.mean() < 0.12:
        return None
    sel = mask > 0
    big = cv2.resize(mask, (832, 468), interpolation=cv2.INTER_NEAREST) > 0

    def flat(f):
        g = cv2.cvtColor(cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(g, (0, 0), 1.2).astype(np.float32)[sel]

    def detail(f):
        g = cv2.cvtColor(cv2.resize(f, (832, 468)), cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(g, cv2.CV_32F)[big].var())

    first = flat(frames[0])
    if first.std() < 6:                                  # a plain wall: nothing that could drift
        return None
    norm = lambda v: (v - v.mean()) / (v.std() + 1e-6)
    steady = min(float((norm(first) * norm(flat(f))).mean()) for f in frames[1:])
    sharp = min(1.0, float(np.mean([detail(f) for f in frames[-2:]])) / (detail(frames[0]) + 1e-6))
    return {"steady": round(steady, 3), "sharp": round(sharp, 3),
            "ok": steady >= STEADY_LOW and sharp >= SHARP_LOW}


def validate_clip(path: str, reference_frame: Optional[str], *, ai: bool = True,
                  expected_seconds: Optional[float] = None, box: Optional[list] = None,
                  check_subject: bool = True, shot_box: Optional[list] = None) -> dict:
    """
    Heuristic checks; never claims identity is verified. Returns
    {ok, warnings[], errors[], metrics{...}}. Warnings do not fail the clip – the user decides
    whether to regenerate it.
    """
    import cv2
    import numpy as np
    out = {"ok": True, "warnings": [], "errors": [], "metrics": {}}
    if not path or not os.path.exists(path) or os.path.getsize(path) == 0:
        out["ok"] = False
        out["errors"].append("The clip file is missing or empty.")
        return out
    frames, n, fps, w, h = read_frames(path)
    duration = (n / fps) if fps else (probe_duration(path) or 0.0)
    m = out["metrics"]
    m.update(frames=n, fps=round(fps, 2), width=w, height=h, duration=round(duration, 2))
    if n < 2:
        out["ok"] = False
        out["errors"].append("The clip has no playable frames.")
        return out
    if duration < 1.0:
        out["ok"] = False
        out["errors"].append(f"The clip is too short ({duration:.1f} s).")
    if expected_seconds and duration < expected_seconds * 0.5:
        out["warnings"].append(f"The clip is shorter than requested ({duration:.1f} s of {expected_seconds:g} s).")

    small = [cv2.resize(f, (160, 90)) for f in frames]
    grey = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in small]
    motion = float(np.mean([np.abs(a - b).mean() for a, b in zip(grey, grey[1:])])) if len(grey) > 1 else 0.0
    m["motion"] = round(motion, 2)
    if ai and motion < FROZEN_MOTION:
        out["warnings"].append("Almost no movement was detected; the clip may look frozen.")

    held = background_steadiness(frames, shot_box or box) if ai else None
    if held:
        m["background_steady"], m["background_sharp"] = held["steady"], held["sharp"]
        m["ghosting"] = not held["ok"]
        if not held["ok"]:
            out["warnings"].append("The background did not stay solid (it drifts, doubles or fades).")

    if reference_frame and os.path.exists(reference_frame):
        ref = cv2.imread(reference_frame)
        if ref is not None:
            later = frames[1:]
            scene = min(_similarity(cv2.resize(ref, (160, 90)), cv2.resize(f, (160, 90))) for f in later)
            subject = min(_similarity(cv2.resize(_center(ref, box), (64, 128)),
                                      cv2.resize(_center(f, box), (64, 128))) for f in later)
            m["scene_similarity"] = round(scene, 3)
            m["subject_area_similarity"] = round(subject, 3)
            m["subject_check"] = "person_box" if box else "centre_strip"
            if scene < SCENE_LOW:
                out["warnings"].append("The scene changed noticeably compared with the reference; "
                                       "the background may have drifted.")
            # check_subject=False: the action itself moves the character out of the place it had in
            # the reference (sitting down), so different colours there do not mean the outfit changed.
            if check_subject and subject < (SUBJECT_LOW if box else LOW_SIMILARITY):
                out["warnings"].append("The colours around the character changed a lot; the outfit or "
                                       "character may have drifted.")
    return out


def extract_last_frame(video: str, out_jpg: str) -> Optional[str]:
    import cv2
    frames, n, *_ = read_frames(video, samples=2)
    if not frames:
        return None
    cv2.imwrite(out_jpg, frames[-1], [int(cv2.IMWRITE_JPEG_QUALITY), 93])
    return out_jpg


# ── Fallback (not AI) ─────────────────────────────────────────────────────────

def fallback_zoom_clip(image: str, out: str, seconds: float, aspect: str = "16:9", variant: int = 0) -> tuple[bool, str]:
    """A slow zoom / pan over the still reference frame. Clearly a fallback, not an animation."""
    W, H = SIZES.get(aspect, SIZES["16:9"])
    frames = max(2, int(round(seconds * FPS)))
    step = 0.08 / frames
    v = variant % 3
    if v == 0:      # slow zoom in, centred
        z, x = f"min(zoom+{step:.6f},1.08)", "iw/2-(iw/zoom/2)"
    elif v == 1:    # slow zoom out
        z, x = f"if(eq(on,0),1.08,max(zoom-{step:.6f},1.0))", "iw/2-(iw/zoom/2)"
    else:           # gentle pan left to right at a fixed zoom
        z, x = "1.06", f"(iw-iw/zoom)*on/{frames}"
    vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
          f"zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p")
    return run(["-i", image, "-vf", vf, "-frames:v", str(frames), *H264, "-movflags", "+faststart", out], timeout=300)


# ── Assembly ──────────────────────────────────────────────────────────────────

def _fps(path: str) -> float:
    import cv2
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) if cap.isOpened() else 0.0
    cap.release()
    return fps or 0.0


def normalize_clip(src: str, dst: str, aspect: str = "16:9", seconds: Optional[float] = None) -> tuple[bool, str]:
    """Same size (fill + centre crop), fps, pixel format, codec and a silent stereo track (any audio
    in `src` is dropped). `seconds`: make the result exactly this long (last frame held / end cut),
    used for lip-synced clips so the advertisement's timing does not change."""
    W, H = SIZES.get(aspect, SIZES["16:9"])
    # Wan makes 16 frames a second. Repeating frames to reach 24 looks jerky, so the frames in between
    # are calculated from the movement (the last frame is held first, because the filter needs a next one).
    fps_in = _fps(src)
    smooth = (f"tpad=stop_mode=clone:stop=2,minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:"
              f"me_mode=bidir:vsbmc=1,") if fps_in and fps_in < 20 else ""
    vf = (f"{smooth}scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,"
          f"unsharp=5:5:0.35:5:5:0,fps={FPS},format=yuv420p")
    if seconds:
        vf += ",tpad=stop_mode=clone:stop_duration=3"
    length = ["-t", f"{seconds:.3f}"] if seconds else ["-shortest"]
    return run(["-i", src, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, *length,
                *H264, "-c:a", "aac", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", dst])


def cut_audio(src: str, dst: str, start: float, seconds: float) -> tuple[bool, str]:
    """`seconds` of `src` from `start` as 16 kHz mono WAV, padded with silence to the full length
    (the part of the voice-over that is heard during one clip)."""
    return run(["-ss", f"{max(0.0, start):.3f}", "-i", src, "-vn", "-af", "apad", "-t", f"{seconds:.3f}",
                "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", dst], timeout=120)


def clip_windows(durations: list[float], transition: float = TRANSITION) -> list[tuple[float, float]]:
    """(start, length) of every clip on the joined timeline, matching join_with_transitions()."""
    if not durations:
        return []
    t = min(transition, min(durations) / 3) if len(durations) > 1 else 0.0
    out, start = [], 0.0
    for d in durations:
        out.append((start, d))
        start += d - t
    return out


def join_with_transitions(clips: list[str], dst: str, transition: float = TRANSITION) -> tuple[bool, str, float]:
    """Crossfade the normalised clips in order. Returns (ok, error, total duration)."""
    durations = [probe_duration(c) or 0.0 for c in clips]
    if not clips or min(durations) <= 0:
        return False, "Could not read the duration of every clip.", 0.0
    if len(clips) == 1:
        ok, err = run(["-i", clips[0], "-c", "copy", "-movflags", "+faststart", dst])
        return ok, err, durations[0]
    t = min(transition, min(durations) / 3)
    args: list[str] = []
    for c in clips:
        args += ["-i", c]
    parts, v_prev, a_prev, offset = [], "[0:v]", "[0:a]", 0.0
    for k in range(1, len(clips)):
        offset += durations[k - 1] - t
        v_out, a_out = f"[v{k}]", f"[a{k}]"
        parts.append(f"{v_prev}[{k}:v]xfade=transition=fade:duration={t:.3f}:offset={offset:.3f}{v_out}")
        parts.append(f"{a_prev}[{k}:a]acrossfade=d={t:.3f}{a_out}")
        v_prev, a_prev = v_out, a_out
    total = sum(durations) - t * (len(clips) - 1)
    ok, err = run(args + ["-filter_complex", ";".join(parts), "-map", v_prev, "-map", a_prev,
                          *H264, "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", dst], timeout=900)
    return ok, err, total


def mix_audio(video: str, dst: str, voice: Optional[str] = None, music: Optional[str] = None,
              max_extend: float = 10.0) -> tuple[bool, str, dict]:
    """
    Put the voice-over (full volume) and/or background music (quiet, looped, faded out) under the
    video. If the voice-over is longer than the video, the last frame is held for up to max_extend s.
    Returns (ok, error, info{duration, extended, voice_cut}).
    """
    vdur = probe_duration(video) or 0.0
    adur = probe_duration(voice) if voice else None
    extend = 0.0
    if adur and adur > vdur:
        extend = min(adur - vdur + 0.3, max_extend)
    total = vdur + extend
    info = {"duration": round(total, 2), "extended": round(extend, 2),
            "voice_cut": bool(adur and adur > vdur + max_extend)}

    args = ["-i", video]
    labels, filters, idx = [], [], 1
    if voice:
        args += ["-i", voice]
        filters.append(f"[{idx}:a]aresample=48000,apad[va]")
        labels.append("[va]")
        idx += 1
    if music:
        args += ["-stream_loop", "-1", "-i", music]
        vol = 0.18 if voice else 0.6
        fade_start = max(0.0, total - 1.5)
        filters.append(f"[{idx}:a]aresample=48000,volume={vol},afade=t=out:st={fade_start:.2f}:d=1.5[ma]")
        labels.append("[ma]")
    if not labels:
        ok, err = run(["-i", video, "-c", "copy", dst])
        return ok, err, info
    if len(labels) == 2:
        filters.append(f"{''.join(labels)}amix=inputs=2:duration=longest:normalize=0[aout]")
    else:
        filters.append(f"{labels[0]}anull[aout]")
    if extend > 0:
        filters.append(f"[0:v]tpad=stop_mode=clone:stop_duration={extend:.2f}[vout]")
        vmap, vcodec = "[vout]", [*H264, "-pix_fmt", "yuv420p"]
    else:
        vmap, vcodec = "0:v:0", ["-c:v", "copy"]
    ok, err = run(args + ["-filter_complex", ";".join(filters), "-map", vmap, "-map", "[aout]", *vcodec,
                          "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", "-movflags", "+faststart", dst],
                  timeout=600)
    return ok, err, info
