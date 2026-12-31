"""
generation.py – try-on and video steps on top of the Hugging Face Spaces.

Try-on: upper -> IDM-VTON, lower / dress -> OOTDiffusion (after rembg cleanup on a white 768×1024 canvas).
Video:  VIDEO_SPACE (Wan 2.2 image-to-video).
DEMO_MODE=true skips the Spaces and uses the saved results in demo_results/ (presentation safety net).
"""
import os, shutil, tempfile, uuid
from typing import Optional

import hf_spaces
from hf_spaces import SpaceError, StatusFn

DEMO_DIR = os.path.join(os.path.dirname(__file__), "demo_results")
OUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")

OOTD_CATEGORY = {"lower": "Lower-body", "dress": "Dress", "upper": "Upper-body"}

# The try-on Spaces raise IndexError when their pose detector finds no body in the person photo.
POSE_MESSAGE = ("The try-on model could not find a body pose in the person photo. Use a clear, "
                "front-facing, full-body photo of one standing person with both arms visible "
                "and good lighting.")
DEBUG_DIR = os.path.join(OUT_DIR, "debug")


class StepFailed(RuntimeError):
    """User-friendly message; `detail` is the first 200 chars of the real error."""
    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.message = message
        self.detail = detail


def demo_mode() -> bool:
    return os.environ.get("DEMO_MODE", "").strip().lower() == "true"


def _copy_out(src: str, prefix: str) -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    dst = os.path.join(OUT_DIR, f"{prefix}_{uuid.uuid4().hex[:8]}{os.path.splitext(src)[1] or '.png'}")
    shutil.copy(src, dst)
    return dst


def demo_tryon(category: str) -> str:
    os.makedirs(DEMO_DIR, exist_ok=True)
    for fname in sorted(os.listdir(DEMO_DIR)):
        if fname.startswith(category) and fname.lower().endswith((".png", ".jpg", ".jpeg")):
            return os.path.join(DEMO_DIR, fname)
    from PIL import Image
    colours = {"upper": (100, 149, 237), "lower": (60, 179, 113), "dress": (218, 112, 214)}
    img = Image.new("RGB", (768, 1024), colours.get(category, (150, 150, 150)))
    path = os.path.join(DEMO_DIR, f"{category}_1.png")
    img.save(path)
    return path


def demo_video() -> str:
    src = os.path.join(DEMO_DIR, "aivideo_1.mp4")
    if not os.path.exists(src):
        raise StepFailed("No saved AI video found in demo_results/ (aivideo_1.mp4).")
    return _copy_out(src, "aivideo")


def _clean_inputs(person: str, garment: str) -> tuple[str, str]:
    from pipeline import fit_on_white
    tmp = tempfile.gettempdir()
    tag = uuid.uuid4().hex[:8]
    p = fit_on_white(person, os.path.join(tmp, f"tmp_upload_clean_person_{tag}.png"), "person")
    g = fit_on_white(garment, os.path.join(tmp, f"tmp_upload_clean_garment_{tag}.png"), "garment")
    return p, g


def space_tryon(person_png: str, garment_png: str, category: str, desc: str, quality: str,
                on_status: StatusFn) -> str:
    if category == "upper":
        return hf_spaces.tryon_upper(person_png, garment_png, desc or "a garment", quality, on_status)
    return hf_spaces.tryon_ootd(person_png, garment_png, OOTD_CATEGORY[category], quality, on_status)


def run_tryon(person: str, garment: str, category: str, desc: str, quality: str = "final",
              on_status: StatusFn = None) -> str:
    """Returns the try-on image path in outputs/. Raises StepFailed."""
    if demo_mode():
        return _copy_out(demo_tryon(category), "tryon")
    clean = []
    try:
        if on_status:
            on_status("Removing the backgrounds…")
        clean = list(_clean_inputs(person, garment))
        # Keep the last images sent to the Space, to see what the model received.
        try:
            os.makedirs(DEBUG_DIR, exist_ok=True)
            shutil.copy(clean[0], os.path.join(DEBUG_DIR, "last_tryon_person.png"))
            shutil.copy(clean[1], os.path.join(DEBUG_DIR, "last_tryon_garment.png"))
        except OSError:
            pass
        path = space_tryon(clean[0], clean[1], category, desc, quality, on_status)
        return _copy_out(path, "tryon")
    except SpaceError as e:
        if "IndexError" in e.detail:
            raise StepFailed(POSE_MESSAGE, e.detail) from e
        raise StepFailed(e.message, e.detail) from e
    except Exception as e:
        raise StepFailed("The try-on step failed.", hf_spaces.short(e)) from e
    finally:
        for p in clean:
            try:
                os.remove(p)
            except OSError:
                pass


def run_video(image: str, prompt: str, duration: float, quality: str = "final",
              on_status: StatusFn = None) -> str:
    """Returns a browser-playable mp4 in outputs/. Raises StepFailed."""
    if demo_mode():
        return demo_video()
    try:
        path = hf_spaces.generate_video(image, prompt, duration, quality, on_status)
    except SpaceError as e:
        raise StepFailed(e.message, e.detail) from e
    from media import reencode_h264
    out = os.path.join(OUT_DIR, f"aivideo_{uuid.uuid4().hex[:8]}.mp4")
    os.makedirs(OUT_DIR, exist_ok=True)
    if not reencode_h264(path, out):
        shutil.copy(path, out)
    return out
