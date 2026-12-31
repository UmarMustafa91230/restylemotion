"""
continuity.py – shared generation context for the five clips.

What the configured Wan 2.2 Space can actually take (checked with view_api): ONE input image,
prompt, negative_prompt, seed, steps, guidance and duration. It has no extra reference images and
no separate first/last-frame inputs. So consistency is driven by:

  1. the same reference frame (try-on result composed into the background) for every clip
     ("anchor" mode, default), or the last frame of the previous clip ("chain" mode, optional);
  2. the identical shared preservation layer in every prompt and the same negative prompt;
  3. the same model, steps, guidance, duration and base seed for all clips, and preferring the
     provider that generated the earlier clips.

Chain mode gives smoother cuts but lets drift accumulate (a slightly wrong face in clip 2 is the
input for clip 3) and forces clips to run one after another. Anchor mode restarts every clip from
the original reference, which keeps identity and background closest to the try-on result. Neither
mode *guarantees* consistency; clips are checked afterwards (clip_validation.py) and can be
regenerated one by one.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from typing import Optional

CONTINUITY_MODES = ("anchor", "chain")
SEED_STEP = 1009  # regeneration attempt n uses seed_base + (n-1)*SEED_STEP


@dataclass
class ContinuityContext:
    job_dir: str
    reference_frame: str                      # file name inside job_dir
    character_reference: str                  # try-on result (file name)
    character_description: str
    shared_instructions: str
    negative_prompt: str
    person_reference: Optional[str] = None    # original person photo, if uploaded
    outfit_reference: Optional[str] = None    # garment photo, if uploaded
    background_reference: Optional[str] = None
    mode: str = "anchor"
    seed_base: int = 42
    settings: dict = field(default_factory=dict)
    scene_order: list[int] = field(default_factory=lambda: [1, 2, 3, 4, 5])
    reference_frames: list = field(default_factory=list)   # one per clip when each clip has its own background

    def reference_for(self, clip_number: int) -> str:
        if 1 <= clip_number <= len(self.reference_frames) and self.reference_frames[clip_number - 1]:
            return self.reference_frames[clip_number - 1]
        return self.reference_frame

    def path(self, name: Optional[str]) -> Optional[str]:
        return os.path.join(self.job_dir, name) if name else None

    def input_frame(self, clip_number: int, previous_last_frame: Optional[str] = None,
                    previous_ok: bool = True, from_clip: bool = False) -> tuple[str, str]:
        """(absolute image path, label) to condition this clip on. `from_clip`: the scene plan says
        this clip continues from another clip's last frame (the pose changed, e.g. sat down)."""
        chained = from_clip or (self.mode == "chain" and clip_number > 1)
        if chained and previous_last_frame and previous_ok and os.path.exists(self.path(previous_last_frame)):
            return self.path(previous_last_frame), "previous_clip_last_frame"
        return self.path(self.reference_for(clip_number)), "reference_frame"

    def seed_for(self, attempt: int) -> int:
        return int(self.seed_base + max(0, attempt - 1) * SEED_STEP) % 2_147_483_647

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("job_dir", None)  # never expose server paths
        return d
