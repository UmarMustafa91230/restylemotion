"""
simplifier.py – Stage 4: validate and simplify plans and prompts.

Plan level (before text is written):
  * at most one primary + one supporting action per clip
  * supporting action must be compatible with the clip's primary action (no contradictions)
  * the movements must fit in the clip duration (rough per-phrase costs in lexicon.py);
    first the primary phase is simplified, only then the supporting action is dropped
Text level (after the three layers are joined):
  * repeated sentences / words removed
  * nothing that changes the character's appearance
  * no other location when the user uploaded a background
  * contradictory movement words in one clip
  * word budget (long prompts make Wan 2.2 less consistent)
  * every clip must add something (no two identical action layers)
Every check reports an issue; `fixed=True` means the simplifier repaired it automatically.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .background import BackgroundContext
from .lexicon import PRIMARY_ACTIONS, SUPPORTING_ACTIONS, APPEARANCE_CHANGE_PATTERNS, LOCATIONS
from .prompt_builder import BuiltPrompt, technical_layer
from .scene_planner import ScenePlan

MAX_WORDS = 110
DURATION_TOLERANCE = 0.5  # seconds


@dataclass
class Issue:
    clip: int
    code: str
    severity: str     # info | warning | error
    message: str
    fixed: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


def _cost(plan: ScenePlan) -> float:
    c = PRIMARY_ACTIONS[plan.primary]["phrases"][plan.primary_phase][1]
    if plan.supporting and plan.supporting_phase != "none":
        c += SUPPORTING_ACTIONS[plan.supporting]["phrases"][plan.supporting_phase][1]
    return c


# ── Plan level ────────────────────────────────────────────────────────────────

def validate_plans(plans: list[ScenePlan], clip_seconds: float) -> list[Issue]:
    issues: list[Issue] = []
    for p in plans:
        # contradiction: supporting action that cannot go with this clip's primary action
        if p.supporting and p.primary not in SUPPORTING_ACTIONS[p.supporting]["compatible"]:
            issues.append(Issue(p.number, "contradiction", "warning",
                                f"'{p.supporting}' cannot be combined with '{p.primary}' in one clip; removed."))
            p.supporting, p.supporting_phase = None, "none"

        # feasibility within the clip duration
        if _cost(p) > clip_seconds + DURATION_TOLERANCE:
            phrases = PRIMARY_ACTIONS[p.primary]["phrases"]
            cheapest = min(phrases, key=lambda k: phrases[k][1])
            before = p.primary_phase
            keep = p.kind == "seated" and p.primary_phase == "start"  # later clips continue from this one
            if cheapest != p.primary_phase and not keep:
                p.primary_phase = cheapest
            if _cost(p) <= clip_seconds + DURATION_TOLERANCE:
                issues.append(Issue(p.number, "too_much_motion", "info",
                                    f"'{p.primary}:{before}' plus the supporting action is too much for "
                                    f"{clip_seconds:g} s; simplified to '{p.primary}:{cheapest}'."))
            else:
                p.primary_phase = before
                issues.append(Issue(p.number, "too_much_motion", "info",
                                    f"Too many movements for {clip_seconds:g} s; the supporting action "
                                    f"'{p.supporting}' was removed from this clip."))
                p.supporting, p.supporting_phase = None, "none"
    return issues


# ── Text level ────────────────────────────────────────────────────────────────

def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def tidy(text: str) -> str:
    """Collapse whitespace, remove duplicate sentences and doubled words / punctuation."""
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"\b(\w+)( \1\b)+", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"([.,!?])\1+", r"\1", text)
    text = re.sub(r"\s+([.,!?])", r"\1", text)
    seen, out = set(), []
    for s in _sentences(text):
        key = re.sub(r"\W+", " ", s.lower()).strip()
        if key and key not in seen:
            seen.add(key)
            out.append(s)
    return " ".join(out)


_LOCO = r"\b(walk\w*|jog\w*|run\w*|stroll\w*)\b"
_STILL = r"\b(sits?|sitting|seated|stands? still|lies|lying)\b"


def validate_prompts(built: list[BuiltPrompt], background: BackgroundContext) -> list[Issue]:
    issues: list[Issue] = []
    for b in built:
        n = b.number
        b.action, b.shared, b.technical = tidy(b.action), tidy(b.shared), tidy(b.technical)

        for pat in APPEARANCE_CHANGE_PATTERNS:
            if re.search(pat, b.action.lower()):
                kept = [s for s in _sentences(b.action) if not re.search(pat, s.lower())]
                b.action = " ".join(kept)
                issues.append(Issue(n, "appearance_change", "error",
                                    "A phrase that would change the character's appearance was removed."))

        if background.mode == "upload":
            nouns = "|".join(re.escape(k) for k in sorted(LOCATIONS, key=len, reverse=True))
            pat = rf"\s(along|through|across|on|in|at|past|outside)\s(the|a)\s(\w+\s)?({nouns})s?\b"
            if re.search(pat, b.action, flags=re.IGNORECASE):
                b.action = re.sub(pat, "", b.action, flags=re.IGNORECASE)
                issues.append(Issue(n, "background_override", "warning",
                                    "A location that differs from the uploaded background was removed."))

        first = _sentences(b.action)[0] if b.action else ""
        if re.search(_LOCO, first.lower()) and re.search(_STILL, first.lower()) \
                and not re.search(r"\bstops?\b|while seated", first.lower()):
            issues.append(Issue(n, "contradiction", "warning",
                                "The clip asks for walking and staying still at the same time.", fixed=False))

        if b.word_count > MAX_WORDS:
            amb = _sentences(b.action)
            if len(amb) > 2:  # action, camera, ambient -> drop ambient
                b.action = " ".join(amb[:2])
            if b.word_count > MAX_WORDS:
                b.technical = technical_layer(short=True)
            issues.append(Issue(n, "too_long", "info",
                                f"The prompt was shortened to stay near {MAX_WORDS} words.",
                                fixed=b.word_count <= MAX_WORDS))

        if not b.action:
            issues.append(Issue(n, "empty_action", "error", "The clip has no action left.", fixed=False))

    # story: every clip must contribute something different
    seen: dict[str, int] = {}
    for b in built:
        key = b.action.lower()
        if key in seen:
            issues.append(Issue(b.number, "duplicate_clip", "warning",
                                f"Clip {b.number} repeats clip {seen[key]}.", fixed=False))
        else:
            seen[key] = b.number
    return issues
