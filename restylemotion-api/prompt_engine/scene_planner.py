"""
scene_planner.py – Stage 2: plan five connected beats from an ActionAnalysis.

Each beat holds exactly one primary-action phase, at most one supporting-action phase, one framing
(the camera itself never moves) and at most one gentle environmental movement. The beats form a small story arc
(opening -> development -> detail -> turn -> closing) built only from the actions the user described:
a single action is varied (start / continue / slow / resume, camera framing), never replaced by
an unrelated activity.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

from .action_understanding import ActionAnalysis
from .background import BackgroundContext
from .lexicon import PRIMARY_ACTIONS, SUPPORTING_ACTIONS, SHOT_PLANS, CAMERA_SHOTS, AMBIENT_MOTIONS

NUM_CLIPS = 5
PURPOSES = ["Opening", "Development", "Detail", "Turn", "Closing"]


@dataclass
class ScenePlan:
    number: int                         # 1..5
    purpose: str
    primary: str
    primary_phase: str
    supporting: Optional[str] = None
    supporting_phase: str = "none"
    camera: str = ""
    ambient: list[str] = field(default_factory=list)
    previous: Optional[str] = None      # short summary of the previous beat (continuity info)
    loc: Optional[str] = None           # location phrase override (" on the ground"); None = from the background
    custom: Optional[str] = None        # the user's own verb phrase for the "custom" action
    shot: str = "wide"                  # framing of the reference frame, see lexicon.SHOT_PLANS
    topic: Optional[str] = None         # what a presenter points at
    start_from: Optional[int] = None    # clip whose last frame this clip continues from (None = reference frame)

    @property
    def kind(self) -> str:
        return PRIMARY_ACTIONS[self.primary]["kind"]

    def summary(self) -> str:
        s = f"{self.primary}:{self.primary_phase}"
        if self.supporting and self.supporting_phase != "none":
            s += f" + {self.supporting}:{self.supporting_phase}"
        return s

    def to_dict(self) -> dict:
        return asdict(self)


def _support_phase(supporting: str, phase: str) -> str:
    phrases = SUPPORTING_ACTIONS[supporting]["phrases"]
    if phase == "none" or phase in phrases:
        return phase
    for alt in ("engaged", "begin"):
        if alt in phrases:
            return alt
    return "none"


def _ambient_for(index: int, background: BackgroundContext) -> list[str]:
    """At most one gentle movement in the opening and closing clip; everything else stays still."""
    if index not in (0, NUM_CLIPS - 1):
        return []
    own = background.per_clip_ambient
    usable = [k for k in (own[index] if index < len(own) else background.ambient) if k in AMBIENT_MOTIONS]
    return [usable[index % len(usable)]] if usable else []


def _framing(shot: str, start_from: Optional[int]) -> dict:
    """A clip that continues from another clip's last frame keeps that framing."""
    shot = "hold" if start_from else shot
    return {"shot": shot, "camera": CAMERA_SHOTS[shot]}


def _plan_steps(analysis: ActionAnalysis, background: BackgroundContext) -> list[ScenePlan]:
    """One clip per step of a multi-step prompt, in the order written. With fewer than five steps
    the earlier steps get two clips each (the second one continues the action)."""
    steps = analysis.steps
    # Clips per step. With its own background per clip every clip starts standing, so a second clip
    # of "sits down" would only repeat it: the spare clips go to the other steps.
    counts = [1] * len(steps)
    spare_for = [k for k, s in enumerate(steps) if not (background.independent and s["primary"] == "sit")]
    spare_for = spare_for or list(range(len(steps)))
    for j in range(NUM_CLIPS - len(steps)):
        counts[spare_for[j % len(spare_for)]] += 1
    slots = [k for k, c in enumerate(counts) for _ in range(c)]
    plans: list[ScenePlan] = []
    seated_in: Optional[int] = None      # clip in which the character sat down (same background only)
    moving: Optional[str] = None         # walk / jog / ... still going on from an earlier step
    for i, k in enumerate(slots):
        step, repeat = steps[k], i > 0 and slots[i - 1] == k
        prim, sup, custom, start_from, loc = step["primary"], step["supporting"], step["custom"], None, None
        if prim == "sit":
            loc = step["seat"] or ""
            moving = None
            if repeat and seated_in and not background.independent:
                phase, start_from = "continue", seated_in
            else:
                phase = "start"
                seated_in = None if background.independent else i + 1
        elif prim:                                   # walk / run / stand / pose / dance
            phase, seated_in = ("continue" if repeat or moving == prim else "start"), None
            moving = prim if PRIMARY_ACTIONS[prim]["kind"] == "locomotion" else None
        elif seated_in:                              # something done while still sitting
            start_from = seated_in
            if custom:
                prim, phase, custom = "custom", "start", "stays seated and " + custom
            else:
                prim, phase, loc = "sit", "continue", ""
        elif custom:
            prim, phase, moving = "custom", ("natural" if repeat else "start"), None
        elif moving and moving in SUPPORTING_ACTIONS[sup]["compatible"]:
            # "walks and waves": keeps walking while waving
            prim = moving
            phase = "stride" if repeat and "stride" in PRIMARY_ACTIONS[prim]["phrases"] else "continue"
        elif sup == "present":                       # "advertises the shop"
            prim, phase, sup = "present", ("continue" if repeat else "start"), None
        else:                                        # only an object action ("talks on the phone")
            prim, phase = "stand", "continue"
        if sup and prim not in SUPPORTING_ACTIONS[sup]["compatible"]:
            sup = None
        sphase = "none"
        if sup:   # the second clip of the same step shows the next moment of the action
            later = repeat and "focus" in SUPPORTING_ACTIONS[sup]["phrases"]
            sphase = _support_phase(sup, "focus" if later else "engaged")
        kind = PRIMARY_ACTIONS[prim]["kind"]
        plans.append(ScenePlan(
            number=i + 1, purpose=PURPOSES[i], primary=prim, primary_phase=phase,
            supporting=sup if sphase != "none" else None, supporting_phase=sphase,
            **_framing(SHOT_PLANS[kind][i], start_from), topic=analysis.topic,
            ambient=_ambient_for(i, background),
            previous=plans[-1].summary() if plans else None,
            loc=loc, custom=custom if prim == "custom" else None, start_from=start_from,
        ))
    return plans


def plan_scenes(analysis: ActionAnalysis, background: BackgroundContext) -> list[ScenePlan]:
    if analysis.steps:
        return _plan_steps(analysis, background)
    a, sup = analysis.primary, analysis.supporting
    spec_a = PRIMARY_ACTIONS[a]

    if analysis.follow_up:
        b = analysis.follow_up
        spec_b = PRIMARY_ACTIONS[b]
        a_phases = ["start", "continue",
                    "stop" if spec_a["kind"] == "locomotion" and spec_b["kind"] != "locomotion" and "stop" in spec_a["phrases"]
                    else ("slow" if "slow" in spec_a["phrases"] else "continue")]
        b_last = "continue" if spec_b["kind"] == "locomotion" else spec_b["solo_arc"][-1]
        primaries = [(a, p) for p in a_phases] + [(b, "start"), (b, b_last)]
        if sup:
            sp = SUPPORTING_ACTIONS[sup]
            sched = (["begin", "engaged", "begin", "begin", "begin"] if sp["persistent"]
                     else ["begin", "engaged", "end", "none", "none"])
            if b not in sp["compatible"]:
                sched[3] = sched[4] = "none"
        else:
            sched = ["none"] * NUM_CLIPS
    else:
        if not sup:
            arc = spec_a["solo_arc"]
            sched = ["none"] * NUM_CLIPS
        elif SUPPORTING_ACTIONS[sup]["persistent"]:
            arc = spec_a["persistent_arc"]
            sched = list(SUPPORTING_ACTIONS[sup]["schedule"])
        else:
            arc = spec_a["support_arc"]
            sched = list(SUPPORTING_ACTIONS[sup]["schedule"])
        primaries = [(a, p) for p in arc]

    plans: list[ScenePlan] = []
    seated_in: Optional[int] = None     # clip in which the character sat down
    for i, (prim, phase) in enumerate(primaries[:NUM_CLIPS]):
        kind = PRIMARY_ACTIONS[prim]["kind"]
        # Sitting changes the pose: the clip that sits down starts from the standing reference, and
        # every later seated clip continues from that clip's last frame (they can run in parallel).
        start_from = None
        if kind == "seated" and background.independent:
            phase = "start"   # every clip is in a different place and starts from its own standing frame
        elif kind == "seated":
            if phase == "start" or seated_in is None:
                phase, seated_in = "start", i + 1
            else:
                start_from = seated_in
        else:
            seated_in = None
        framing = {"stationary": "talking", "locomotion": "walk_talk"}.get(kind, kind) if sup == "present" else kind
        shot = SHOT_PLANS[framing][i]
        if analysis.camera_hint and i in (1, NUM_CLIPS - 1):
            shot = analysis.camera_hint
        sphase = _support_phase(sup, sched[i]) if sup else "none"
        plans.append(ScenePlan(
            number=i + 1, purpose=PURPOSES[i], primary=prim, primary_phase=phase,
            supporting=sup if sphase != "none" else None, supporting_phase=sphase,
            **_framing(shot, start_from), topic=analysis.topic,
            ambient=_ambient_for(i, background),
            previous=plans[-1].summary() if plans else None,
            loc=(analysis.seat or "") if kind == "seated" else None,
            custom=analysis.custom_action if prim == "custom" else None,
            start_from=start_from,
        ))
    return plans
