"""
background.py – background selection and environmental motion. Kept separate from action
understanding on purpose: the user's action prompt never replaces an uploaded background.

Uploaded background  -> used as-is; location words in the action prompt are ignored for it;
                        environmental motion is limited to what the image (and the optional user
                        description of it) actually contains.
No uploaded background -> "Automatic": an image is generated from the place the prompt describes
                        (generated_background) and used for all five clips; if the prompt names no
                        place, or generation fails, one scene preset is picked instead.
                        "Preset": the scene preset the user chose.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional

from .lexicon import LOCATIONS

# preset id -> (place noun phrase, locomotion preposition, stationary preposition, ambient motion keys)
PRESET_PLACES: dict[str, tuple[str, str, str, list[str]]] = {
    "road":          ("the road", "along", "on", ["trees", "clouds"]),
    "campus_path":   ("the campus path", "along", "on", ["trees", "grass"]),
    "park":          ("the park walkway", "along", "on", ["trees", "grass"]),
    "city_street":   ("the city street", "along", "on", ["lights", "light"]),
    "mall_entrance": ("the mall entrance", "past", "at", ["light"]),
    "studio":        ("the studio", "across", "in", ["still"]),
}
DEFAULT_PRESET_BY_KIND = {"locomotion": "road", "stationary": "studio", "talking": "studio", "seated": "studio", "dance": "studio"}

_TEXT_AMBIENT = [
    ("water", r"\b(river|lake|sea|ocean|beach|pool|fountain|water|waterfall|stream|canal)\b"),
    ("traffic", r"\b(traffic|cars?|vehicles?|bus(es)?|highway|taxis?)\b"),
    ("trees", r"\b(trees?|leaves|forest|garden|park|woods)\b"),
    ("grass", r"\b(grass|lawn|field|meadow|plants?|flowers?)\b"),
    ("clouds", r"\b(sky|clouds?)\b"),
    ("lights", r"\b(neon|city lights|night|lamps?|signs?)\b"),
]


@dataclass
class BackgroundContext:
    mode: str                         # upload | preset
    label: str
    preset_id: Optional[str] = None
    place: Optional[str] = None       # noun phrase used in prompts (preset only)
    loco_prep: str = "along"
    static_prep: str = "in"
    ambient: list[str] = field(default_factory=list)
    description: str = ""             # the user's description of an uploaded photo
    auto_selected: bool = False
    generated: bool = False           # made from the prompt text by the background image Space
    independent: bool = False         # one uploaded background per clip: clips do not share a location
    per_clip_ambient: list = field(default_factory=list)   # ambient keys of each clip's own background
    image_path: Optional[str] = None
    notices: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("image_path", None)  # never expose server paths
        return d

    def location_phrase(self, kind: str) -> str:
        """Leading-space location phrase for {loc}; empty for uploaded backgrounds."""
        if self.mode != "preset" or not self.place or kind == "seated":
            return ""
        prep = self.loco_prep if kind == "locomotion" else self.static_prep
        return f" {prep} {self.place}"


# ── Uploaded image analysis (no model: colour statistics + the user's own words) ──

def analyze_uploaded_background(image_path: Optional[str], description: str = "") -> list[str]:
    """Return ambient-motion keys that make sense for this image, most reliable first (max 3)."""
    keys: list[str] = []
    text = (description or "").lower()
    for key, pat in _TEXT_AMBIENT:
        if re.search(pat, text):
            keys.append(key)

    if image_path:
        try:
            import cv2
            import numpy as np
            img = cv2.imread(image_path)
            if img is not None:
                h, w = img.shape[:2]
                img = cv2.resize(img, (320, max(1, int(h * 320 / w))))
                hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
                H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
                green = (H >= 35) & (H <= 85) & (S > 60) & (V > 40)
                blue = (H >= 90) & (H <= 130) & (S > 40) & (V > 120)
                rows = img.shape[0]
                top, bottom = slice(0, rows // 2), slice(rows // 2, rows)
                sky = slice(0, int(rows * 0.35))
                if green[top].mean() > 0.10:
                    keys.append("trees")
                if green[bottom].mean() > 0.12:
                    keys.append("grass")
                if blue[sky].mean() > 0.25:
                    keys.append("clouds")
                edges = cv2.Canny(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 80, 160).mean() / 255.0
                if not keys:
                    keys.append("still" if edges < 0.03 else "light")
        except Exception as e:
            print(f"[prompt_engine] background analysis failed: {type(e).__name__}: {e}")

    out: list[str] = []
    for k in keys:
        if k not in out:
            out.append(k)
    return out[:3] or ["light"]


# ── Context construction ─────────────────────────────────────────────────────

def uploaded_background(image_path: Optional[str], description: str = "",
                        prompt_location: Optional[str] = None) -> BackgroundContext:
    ctx = BackgroundContext(mode="upload", label="Your background", image_path=image_path,
                            description=(description or "").strip()[:200],
                            ambient=analyze_uploaded_background(image_path, description))
    if prompt_location:
        ctx.notices.append(f"Your prompt mentions '{prompt_location}', but your uploaded background is kept "
                           f"as the location in every clip.")
    return ctx


def background_image_prompt(scene: str) -> str:
    """Text-to-image prompt for an empty background plate the character is composited into."""
    scene = " ".join((scene or "").split()).strip(" .,")[:200]
    return (f"{scene}, empty scene with no people, eye-level wide-angle photograph, open flat ground in the "
            f"foreground, natural lighting, photorealistic, sharp detail")


def generated_background(image_path: Optional[str], scene: str) -> BackgroundContext:
    """A background generated from the user's own words (no upload, no preset). In the prompts it
    behaves like an uploaded photo: the image is the location, so no other place is named.
    `image_path` is None while only previewing the plan."""
    scene = " ".join((scene or "").split()).strip(" .,")[:200]
    return BackgroundContext(mode="upload", label=f"Generated: {scene}"[:80], image_path=image_path,
                             description=scene, generated=True, auto_selected=True,
                             ambient=analyze_uploaded_background(image_path, scene))


def multi_background(image_paths: list, prompt_location: Optional[str] = None) -> BackgroundContext:
    """One uploaded background per clip (clip n is composed on image n). Each image is kept exactly,
    like a single upload; environmental motion is chosen per image. Paths may be None in a preview."""
    per_clip = [analyze_uploaded_background(p, "")[:2] for p in image_paths]
    ctx = BackgroundContext(mode="upload", label=f"{len(image_paths)} different backgrounds",
                            image_path=image_paths[0] if image_paths else None,
                            ambient=per_clip[0] if per_clip else ["light"],
                            independent=True, per_clip_ambient=per_clip)
    ctx.notices.append("Each clip uses its own uploaded background, so the location changes from clip to clip.")
    if prompt_location:
        ctx.notices.append(f"Your prompt mentions '{prompt_location}', but your uploaded backgrounds are kept "
                           f"as the locations.")
    return ctx


def preset_background(preset: dict, *, auto_selected: bool, prompt_location: Optional[str] = None,
                      image_path: Optional[str] = None) -> BackgroundContext:
    pid = preset["id"]
    place, loco, static, ambient = PRESET_PLACES.get(
        pid, (f"the {preset.get('label', 'scene').lower()}", "through", "in", ["light"]))
    ctx = BackgroundContext(mode="preset", label=preset.get("label", pid), preset_id=pid, place=place,
                            loco_prep=loco, static_prep=static, ambient=list(ambient),
                            auto_selected=auto_selected, image_path=image_path)
    if prompt_location and not auto_selected:
        mapped = LOCATIONS.get(prompt_location, ("",))[0]
        if mapped and mapped != pid:
            ctx.notices.append(f"Your prompt mentions '{prompt_location}', but the selected "
                               f"'{ctx.label}' background is used.")
    return ctx


def choose_preset_id(prompt_location: Optional[str], primary_kind: str,
                     available: list[str]) -> tuple[str, str]:
    """Pick one preset for all five clips. Returns (preset id, human-readable reason)."""
    if prompt_location:
        mapped = LOCATIONS.get(prompt_location, ("",))[0]
        if mapped and mapped in available:
            return mapped, f"matches '{prompt_location}' in your prompt"
        fallback = DEFAULT_PRESET_BY_KIND.get(primary_kind, "studio")
        if fallback not in available:
            fallback = available[0]
        return fallback, (f"there is no '{prompt_location}' preset; upload your own photo for an exact match")
    fallback = DEFAULT_PRESET_BY_KIND.get(primary_kind, "studio")
    if fallback not in available:
        fallback = available[0]
    return fallback, "suits the described action"
