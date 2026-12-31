"""
prompt_builder.py – Stage 3: turn a ScenePlan into a Wan 2.2 prompt from three layers.

Layer 1  shared preservation   same character, same outfit, same background (identical in all clips)
Layer 2  clip action           primary action [+ supporting action], framing (fixed camera), environment motion
Layer 3  technical             realistic body mechanics, temporal consistency, visual quality
Negative instructions go to the provider's `negative_prompt` parameter, not into the prompt.

The action layer comes first: the video model weighs the start of the prompt most, and the
shared layers are the same in every clip anyway.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional

from .background import BackgroundContext
from .lexicon import (PRIMARY_ACTIONS, SUPPORTING_ACTIONS, AMBIENT_MOTIONS, BASE_NEGATIVE,
                      CONSISTENCY_NEGATIVE, UPLOADED_BG_NEGATIVE)
from .scene_planner import ScenePlan

PRONOUNS = {"man": ("he", "his", "him"), "woman": ("she", "her", "her"), "person": ("they", "their", "them")}
GENERIC_GARMENTS = {"", "a garment", "garment", "outfit", "clothes"}

TECHNICAL_FULL = ("Realistic, natural body mechanics, smooth and temporally consistent motion, "
                  "stable lighting, sharp detail.")
TECHNICAL_SHORT = "Realistic natural motion, temporally consistent, sharp detail."


@dataclass
class CharacterProfile:
    subject: str = "person"            # man | woman | person
    garment_desc: str = ""             # "a white linen shirt"

    @property
    def outfit(self) -> str:
        g = " ".join((self.garment_desc or "").split()).strip(" .")
        if g.lower() in GENERIC_GARMENTS:
            return "outfit"
        g = re.sub(r"^(a|an|the)\s+", "", g, flags=re.IGNORECASE)
        return f"{g[:80]} and outfit" if len(g) < 60 else g[:80]

    def description(self) -> str:
        return f"the {self.subject} wearing the same {self.outfit}"


@dataclass
class BuiltPrompt:
    number: int
    purpose: str
    action: str
    shared: str
    technical: str
    negative_prompt: str
    plan: dict = field(default_factory=dict)

    @property
    def prompt(self) -> str:
        return " ".join(p for p in (self.action, self.shared, self.technical) if p)

    @property
    def word_count(self) -> int:
        return len(self.prompt.split())

    def to_dict(self) -> dict:
        d = asdict(self)
        d["prompt"] = self.prompt
        d["word_count"] = self.word_count
        return d


# ── Layer 1 ───────────────────────────────────────────────────────────────────

def shared_layer(character: CharacterProfile, background: BackgroundContext) -> str:
    subj = character.subject
    text = (f"Keep the exact same {subj} from the reference image: same face, hairstyle, hair color, "
            f"skin tone and body proportions, wearing the same {character.outfit} with unchanged colors, "
            f"shoes and accessories. Do not redesign the character or the clothing.")
    if background.mode == "upload":
        text += " Keep the background exactly as in the reference image: the same place, solid, sharp and steady."
    else:
        text += f" Keep the same {background.label.lower()} background from the reference image, solid, sharp and steady."
    return text


# ── Layer 2 ───────────────────────────────────────────────────────────────────

def _no_camera(text: str) -> str:
    """The user's "looks at the camera" without the word: the model would paint a camera into the scene."""
    return re.sub(r"\b(the |a )?(camera|lens)\b", "the viewer", text)


def action_layer(plan: ScenePlan, character: CharacterProfile, background: BackgroundContext) -> str:
    _, pos, obj = PRONOUNS.get(character.subject, PRONOUNS["person"])
    subject = f"The {character.subject}" if plan.number == 1 else f"The same {character.subject}"
    loc = plan.loc if plan.loc is not None else background.location_phrase(plan.kind)
    primary = PRIMARY_ACTIONS[plan.primary]["phrases"][plan.primary_phase][0].format(
        loc=loc, pos=pos, obj=obj, act=_no_camera(plan.custom or "moves naturally"),
        topic=(plan.topic or "the side").format(pos=pos, obj=obj))
    sentence = f"{subject} {primary}"
    if plan.supporting and plan.supporting_phase != "none":
        sup = SUPPORTING_ACTIONS[plan.supporting]["phrases"][plan.supporting_phase][0].format(pos=pos, obj=obj)
        sentence += f", {sup}"
    parts = [sentence + ".", plan.camera]
    parts += [AMBIENT_MOTIONS[k] for k in plan.ambient if k in AMBIENT_MOTIONS]
    return " ".join(parts)


def screen_prompt(plan: dict, subject: str, garment_desc: str, colour: str) -> str:
    """Prompt for a clip made in front of a plain screen (the moving photo is added afterwards), so it
    must not mention the place, or the model would paint one."""
    fields = {k: v for k, v in plan.items() if k in ScenePlan.__dataclass_fields__}
    fields.update(ambient=[], topic=None, loc="")
    character = CharacterProfile(subject, garment_desc)
    plain = BackgroundContext(mode="upload", label="")
    shared = shared_layer(character, plain).split(" Keep the background")[0]
    return " ".join([action_layer(ScenePlan(**fields), character, plain), shared,
                     f"The background is one plain, evenly lit {colour} wall, empty and completely still.",
                     TECHNICAL_FULL])


# ── Layer 3 + negative ────────────────────────────────────────────────────────

def technical_layer(short: bool = False) -> str:
    return TECHNICAL_SHORT if short else TECHNICAL_FULL


def negative_prompt(background: BackgroundContext) -> str:
    parts = [BASE_NEGATIVE, CONSISTENCY_NEGATIVE]
    if background.mode == "upload":
        parts.append(UPLOADED_BG_NEGATIVE)
    return ", ".join(parts)


def build_prompt(plan: ScenePlan, character: CharacterProfile, background: BackgroundContext,
                 shared: Optional[str] = None) -> BuiltPrompt:
    return BuiltPrompt(
        number=plan.number, purpose=plan.purpose,
        action=action_layer(plan, character, background),
        shared=shared if shared is not None else shared_layer(character, background),
        technical=technical_layer(),
        negative_prompt=negative_prompt(background),
        plan=plan.to_dict(),
    )
