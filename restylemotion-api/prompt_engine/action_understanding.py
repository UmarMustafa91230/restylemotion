"""
action_understanding.py – Stage 1: understand the user's short action prompt.

Output is a structured ActionAnalysis (main action, optional supporting action, optional follow-up
action, objects, location, camera wish, subject, notices). The default analyser is rule-based on
top of lexicon.py. The *primary action label* can come from a pluggable classifier instead
(e.g. a fine-tuned DistilBERT sequence classifier, see `TransformersActionClassifier`); the
classifier only labels – it never writes prompt text.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, asdict
from typing import Optional, Protocol

from .lexicon import (PRIMARY_ACTIONS, SUPPORTING_ACTIONS, DEFAULT_PRIMARY, APPEARANCE_CHANGE_PATTERNS,
                      DISALLOWED_PATTERNS, LOCATIONS, CAMERA_HINTS, GROUND_WORDS, SEAT_WORDS, NOT_A_PLACE,
                      PLACE_TOPICS, OUTFIT_TOPICS)

MIN_LEN, MAX_LEN = 3, 300

_SUBJECT_WORDS = {
    "man": r"\b(man|guy|boy|gentleman|male|he|his|him)\b",
    "woman": r"\b(woman|girl|lady|female|she|her)\b",
}
_SEQUENCE_WORDS = r"\b(then|and then|after that|afterwards|before|finally|later|and)\b"
_SIMULTANEOUS_WORDS = r"\b(while|as|whilst)\b"


class InvalidPrompt(ValueError):
    """The prompt cannot be used; the message is safe to show to the user."""


@dataclass
class ActionAnalysis:
    original_prompt: str
    subject: str                          # man | woman | person
    primary: str                          # key in PRIMARY_ACTIONS
    primary_kind: str
    supporting: Optional[str] = None      # key in SUPPORTING_ACTIONS
    follow_up: Optional[str] = None       # second primary action in a sequence ("walks ... then sits")
    objects: list[str] = field(default_factory=list)
    location: Optional[str] = None        # location noun from the prompt ("road")
    camera_hint: Optional[str] = None     # shot name (lexicon.CAMERA_SHOTS)
    confidence: str = "high"              # high | medium | low
    primary_source: str = "rules"         # rules | classifier | default
    notices: list[str] = field(default_factory=list)
    removed_phrases: list[str] = field(default_factory=list)
    seat: Optional[str] = None            # where the character sits, with a leading space (" on the ground")
    custom_action: Optional[str] = None   # the user's own verb phrase when primary == "custom"
    scene: Optional[str] = None           # the place described in the prompt ("a snowy village at sunset")
    # Three or more things done one after the other ("walks, then sits, then eats"): one entry per
    # step, in the order written: {primary, supporting, custom, seat}. Empty for simpler prompts.
    steps: list[dict] = field(default_factory=list)
    topic: Optional[str] = None           # what a presenter points at: "the building behind {obj}"

    def to_dict(self) -> dict:
        return asdict(self)


# ── Pluggable classifier for the primary action label ────────────────────────

class ActionClassifier(Protocol):
    def predict(self, text: str) -> tuple[Optional[str], float]:
        """Return (primary action key or None, confidence 0..1)."""


class RuleBasedActionClassifier:
    """Earliest primary-action pattern in the text."""

    def predict(self, text: str) -> tuple[Optional[str], float]:
        hits = _primary_hits(text)
        return (hits[0][1], 1.0) if hits else (None, 0.0)


class TransformersActionClassifier:
    """
    Optional: a fine-tuned DistilBERT (or any HF sequence-classification model) whose labels are the
    keys of PRIMARY_ACTIONS. Enabled by ACTION_MODEL_PATH; needs `transformers` + `torch`.
    It is a *classifier*: it only labels the main action. Prompt text always comes from the planner.
    NOTE: no such model ships with ReStyleMotion yet – this adapter is the integration point.
    """

    def __init__(self, model_path: str, threshold: float = 0.6):
        from transformers import pipeline  # lazy, optional dependency
        self._pipe = pipeline("text-classification", model=model_path, tokenizer=model_path)
        self.threshold = threshold

    def predict(self, text: str) -> tuple[Optional[str], float]:
        out = self._pipe(text, truncation=True)[0]
        label, score = str(out["label"]).lower(), float(out["score"])
        if label in PRIMARY_ACTIONS and score >= self.threshold:
            return label, score
        return None, score


_default_classifier: Optional[ActionClassifier] = None


def default_classifier() -> Optional[ActionClassifier]:
    """The DistilBERT classifier when ACTION_MODEL_PATH is set and loads, else None (rules only)."""
    global _default_classifier
    path = os.environ.get("ACTION_MODEL_PATH", "").strip()
    if not path:
        return None
    if _default_classifier is None:
        try:
            _default_classifier = TransformersActionClassifier(path)
        except Exception as e:  # missing package / bad path: fall back to rules, never crash a request
            print(f"[prompt_engine] action classifier not loaded ({type(e).__name__}: {e}); using rules")
            return None
    return _default_classifier


# ── Helpers ───────────────────────────────────────────────────────────────────

def _primary_hits(text: str) -> list[tuple[int, str, int]]:
    """(start, key, end) for every primary-action match, earliest first, one per key."""
    hits = {}
    for key, spec in PRIMARY_ACTIONS.items():
        for pat in spec["patterns"]:
            m = re.search(pat, text)
            if m and (key not in hits or m.start() < hits[key][0]):
                hits[key] = (m.start(), key, m.end())
    return sorted(hits.values())


def _supporting_hits(text: str) -> list[tuple[int, str, int]]:
    hits = []
    for key, spec in SUPPORTING_ACTIONS.items():
        for pat in spec["patterns"]:
            m = re.search(pat, text)
            if m:
                hits.append((m.start(), key, m.end()))
                break
    if any(k == "phone_call" for _, k, _ in hits):      # "talks on the phone" is not talking to the viewer
        hits = [h for h in hits if h[1] != "present"]
    return hits


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


def _detect_subject(text: str, hint: str) -> tuple[str, Optional[str]]:
    found = [s for s, pat in _SUBJECT_WORDS.items() if re.search(pat, text)]
    from_prompt = found[0] if len(found) == 1 else None
    if hint in ("man", "woman"):
        if from_prompt and from_prompt != hint:
            return hint, (f"The prompt describes a {from_prompt}, but '{hint}' was selected for the "
                          f"reference image; the selected '{hint}' is used.")
        return hint, None
    return from_prompt or "person", None


def _detect_location(text: str) -> Optional[str]:
    best = None
    for noun in sorted(LOCATIONS, key=len, reverse=True):
        m = re.search(rf"\b{re.escape(noun)}s?\b", text)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), noun)
    return best[1] if best else None


_SEAT_RE = re.compile(r"\b(?:sit|sits|sitting|seated|sat)\s+(?:down\s+)?(on|in|at|upon|by|beside)\s+"
                      r"(?:the|a|an|some|his|her|their)\s+((?:[\w-]+\s+){0,2}[\w-]+)")


def _detect_seat(text: str) -> Optional[str]:
    """Where the character sits: " on the ground" for open ground, " on the bench" for a seat."""
    m = _SEAT_RE.search(text)
    if not m:
        return None
    for word in m.group(2).split():
        w = word[:-1] if word.endswith("s") and word[:-1] in GROUND_WORDS else word
        if w in GROUND_WORDS:
            return " on the ground"
        if word in SEAT_WORDS:
            return f" on the {word}"
    return None


_SUBJECT_RE = re.compile(
    r"^(?:(?:a|an|the|one|my|our)\s+)?(?:[\w-]+\s+){0,2}?"
    r"(?:man|woman|girl|boy|lady|guy|gentleman|person|model|male|female|character|he|she|they)\s+"
    r"(?:(?:who|that)\s+)?(?:(?:is|are|was|will be|should be|should|will|must)\s+)?")
_NOT_A_VERB = {"in", "on", "at", "with", "near", "by", "of", "from", "for", "and", "the", "a", "an", "to",
               "wearing", "wears", "wear", "dressed", "very", "so", "really", "quite", "happy", "beautiful",
               "pretty", "young", "old", "tall", "handsome", "cool", "nice", "stylish", "looks", "looking"}
MAX_CUSTOM_WORDS = 18
_DANGLING = {"by", "and", "with", "to", "in", "on", "at", "of", "for", "the", "a", "an", "while", "then", "his", "her"}


def _custom_action(text: str) -> Optional[str]:
    """The user's own verb phrase ("is jumping with joy") when no known action matched.
    None when the sentence has no usable action ("a beautiful girl", "something cool")."""
    t = re.sub(r"\s+", " ", text).strip(" .!?,;:")
    m = _SUBJECT_RE.match(t)
    if not m:
        return None
    rest = re.sub(r"[^\w\s,'-]", "", t[m.end():]).strip(" ,")
    words = rest.split()
    if not words or words[0] in _NOT_A_VERB:
        return None
    verb_like = bool(re.search(r"(ing|s|ed)$", words[0]))
    if not verb_like and len(words) < 2:
        return None
    words = words[:MAX_CUSTOM_WORDS]
    while len(words) > 1 and words[-1].strip(",") in _DANGLING:   # "points at the sky by" -> "points at the sky"
        words.pop()
    rest = " ".join(words).strip(" ,")
    return f"is {rest}" if words[0].endswith("ing") else rest


_SCENE_RE = re.compile(
    r"\b(?:in front of|next to|on|in|at|along|through|across|inside|outside|near|beside|behind|by|around|"
    r"under|past|down|into|over|toward|towards)\s+"
    r"((?:the|a|an|some)\s+.+?)(?=\s+(?:while|and|then|as|with|before|after|who|but|when)\b|[.,;!?]|$)")
MAX_SCENE_WORDS = 12


def _detect_scene(text: str) -> Optional[str]:
    """The place the prompt describes, in the user's words ("a snowy mountain village at sunset").
    Used to generate a background when none is uploaded."""
    for m in _SCENE_RE.finditer(text):
        words = m.group(1).split()[:MAX_SCENE_WORDS]
        nouns = [w.strip("'") for w in words[1:]]
        if not nouns or nouns[0] in NOT_A_PLACE or nouns[-1] in NOT_A_PLACE:
            continue
        while words[-1] in _DANGLING:
            words.pop()
        return " ".join(words)
    return None


MAX_STEPS = 5            # one step per clip
MIN_STEPS = 3            # fewer than this is handled by primary + follow_up
MAX_STEP_WORDS = 10
_STEP_SPLIT = re.compile(
    r"\b(?:and (?:then|thn)|then|thn|after that|afterwards?|finally|later|and|"
    r"in (?:the )?(?:next|second|third|fourth|fifth|last|final) (?:scene|clip|shot))\b|[.;,]")
_STEP_MARKER = re.compile(
    r"\b(?:then|thn|after that|afterwards?|finally|later|"
    r"(?:next|second|third|fourth|fifth|last|final) (?:scene|clip|shot))\b")
_STEP_LEAD = re.compile(
    r"^(?:(?:(?:a|an|the)\s+)?(?:man|woman|girl|boy|lady|guy|gentleman|person|character|he|she|they)\s+|"
    r"(?:is|are|was|will|should|must|also|just|again|now|to)\s+|"
    r"(?:start|starts|started|starting|begin|begins|began|beginning)\s+(?:to\s+)?)+")


def _verb_phrase(fragment: str) -> Optional[str]:
    """A fragment of the prompt as a short third-person verb phrase ("eat some food" -> "eats some food")."""
    words = re.sub(r"[^\w\s'-]", "", fragment).split()[:MAX_STEP_WORDS]
    if not words or words[0] in _NOT_A_VERB or (len(words) < 2 and not re.search(r"(ing|s|ed)$", words[0])):
        return None
    w = words[0]
    if w.endswith("ing"):
        return "is " + " ".join(words)
    if not re.search(r"(s|ed)$", w):
        w += "es" if re.search(r"(o|ch|sh|x)$", w) else "s"
    return " ".join([w] + words[1:])


def _detect_steps(text: str) -> list[dict]:
    """The prompt as an ordered list of steps, or [] when it is not a sequence of MIN_STEPS or more."""
    steps: list[dict] = []
    for part in _STEP_SPLIT.split(text):
        frag = _STEP_LEAD.sub("", " ".join(part.split()))
        if not frag:
            continue
        sup_hits = _supporting_hits(frag)
        rest = frag
        for start, _, end in sup_hits:
            rest = _blank(rest, start, end)
        prim = [h[1] for h in _primary_hits(rest)]
        step = {"primary": prim[0] if prim else None, "supporting": sup_hits[0][1] if sup_hits else None,
                "custom": None, "seat": None, "_alts": prim[1:]}
        if not prim and not sup_hits:
            step["custom"] = _verb_phrase(frag)
            if not step["custom"]:
                continue
        if step["primary"] == "sit":
            step["seat"] = _detect_seat(frag)
        steps.append(step)
    # "sit on the walking and then sit on the bench": a muddled first part names two actions; use the
    # one that is not simply repeated by the next step.
    for a, b in zip(steps, steps[1:]):
        if a["_alts"] and a["primary"] == b["primary"]:
            a["primary"], a["seat"] = a["_alts"][0], None
    out: list[dict] = []
    for s in steps:
        s.pop("_alts")
        if not out or s != out[-1]:
            out.append(s)
    # More steps than clips: join neighbouring free-form steps ("eats some food and drinks water").
    i = len(out) - 1
    while len(out) > MAX_STEPS and i > 0:
        if out[i]["custom"] and out[i - 1]["custom"]:
            out[i - 1]["custom"] += " and " + out.pop(i)["custom"]
        i -= 1
    if len(out) < MIN_STEPS:
        return []
    # It is a sequence when the prompt says so ("then", "in the next scene") or lists several real
    # actions. "walks while smiling and waving" is one action with things done at the same time.
    explicit = bool(_STEP_MARKER.search(text))
    real = sum(1 for s in out if s["primary"] or s["custom"])
    if not explicit and (real < 2 or re.search(_SIMULTANEOUS_WORDS, text)):
        return []
    return out


def _detect_camera(text: str) -> tuple[Optional[str], Optional[str]]:
    """(shot name or None, notice when the camera wish cannot be followed)."""
    for pat, shot in CAMERA_HINTS:
        if re.search(pat, text):
            return shot, None if shot else ("The camera stays still so the picture is clean and sharp; "
                                            "the camera movement or angle in your prompt was left out.")
    return None, None


_NOT_THE_PLACE = r"(?!\s+(?:management|system|software|app|application|website|portal|service|course|brand|fees?)s?\b)"
_TOPIC_RE = re.compile(
    rf"(?<!\bin )(?<!\bat )(?<!\bon )(?<!\bnear )\b(?:the|a|an|this|my|our|his|her|their)\s+"
    rf"((?:[\w-]+\s+){{0,3}}?)((?:(?:{PLACE_TOPICS})\s+)*(?:{PLACE_TOPICS}))\b{_NOT_THE_PLACE}")


def _detect_topic(text: str) -> tuple[Optional[str], Optional[str]]:
    """(what the presenter points at, place to show behind them) from "advertises my new office building"."""
    m = _TOPIC_RE.search(text)
    if m:
        noun = f"{m.group(1)}{m.group(2)}"
        article = "an" if noun[0] in "aeiou" and not noun.startswith("uni") else "a"
        return f"the {m.group(2).split()[-1]} behind {{obj}}", f"{article} {noun}"
    m = re.search(rf"\b({OUTFIT_TOPICS})\b", text)
    return (f"{{pos}} {m.group(1)}", None) if m else (None, None)


# ── Main entry point ──────────────────────────────────────────────────────────

def analyze_action(prompt: str, subject_hint: str = "person",
                   classifier: Optional[ActionClassifier] = None) -> ActionAnalysis:
    raw = " ".join((prompt or "").split())
    if len(raw) < MIN_LEN:
        raise InvalidPrompt("Please describe what the character should do (for example: "
                            "\"A man is walking on the road while watching his phone\").")
    if len(raw) > MAX_LEN:
        raise InvalidPrompt(f"Please keep the action description under {MAX_LEN} characters.")
    if not re.search(r"[A-Za-z]{2,}", raw):
        raise InvalidPrompt("The action description must be written in words (English).")
    text = raw.lower()
    for pat in DISALLOWED_PATTERNS:
        if re.search(pat, text):
            raise InvalidPrompt("This action cannot be generated. Please describe a different action.")

    notices: list[str] = []
    removed: list[str] = []

    # Clothing / appearance changes would break character preservation: drop them.
    for pat in APPEARANCE_CHANGE_PATTERNS:
        for m in list(re.finditer(pat, text)):
            removed.append(m.group(0).strip())
            text = _blank(text, m.start(), m.end())
    if removed:
        notices.append("Actions that would change the outfit or appearance were ignored: "
                       + "; ".join(f"\"{r}\"" for r in removed) + ".")

    camera_hint, camera_notice = _detect_camera(text)
    if camera_notice:
        notices.append(camera_notice)
    for pat, _ in CAMERA_HINTS:          # "a woman dances, drone shot": the camera words are not an action
        text = re.sub(rf"(?:{pat})(\s+(shot|view|angle))?", " ", text)

    # "a model walks..." – 'model' is the subject here, not the action.
    text = re.sub(r"\b(a|the) (fashion )?model\b", "a person", text)

    subject, subj_notice = _detect_subject(text, subject_hint)
    if subj_notice:
        notices.append(subj_notice)

    # Supporting action: object interactions first (lexicon order), at most one.
    supporting = None
    sup_hits = _supporting_hits(text)
    if sup_hits:
        supporting = sup_hits[0][1]
        for _, key, _ in sup_hits[1:]:
            notices.append(f"Only one supporting action is used per scene; "
                           f"'{key.replace('_', ' ')}' was left out.")
        text_for_primary = text  # keep supporting words out of primary detection
        for start, _, end in sup_hits:
            text_for_primary = _blank(text_for_primary, start, end)
    else:
        text_for_primary = text

    hits = _primary_hits(text_for_primary)
    primary, follow_up, source, confidence, custom = None, None, "rules", "high", None

    if classifier is not None:
        label, _score = classifier.predict(raw)
        if label:
            primary, source = label, "classifier"

    if primary is None and hits:
        primary = hits[0][1]
    # "advertises my shop", "stands and talks to the camera": presenting is the main action.
    if supporting == "present" and source == "rules" and all(h[1] in ("stand", "pose") for h in hits):
        primary, supporting, hits = "present", None, []
    if hits:
        rest = [h for h in hits if h[1] != primary]
        if rest:
            first_end = next((h[2] for h in hits if h[1] == primary), hits[0][2])
            second = rest[0]
            between = text_for_primary[min(first_end, second[0]):max(first_end, second[0])]
            follow_up = second[1]
            if re.search(_SIMULTANEOUS_WORDS, between) and \
                    PRIMARY_ACTIONS[primary]["kind"] != PRIMARY_ACTIONS[follow_up]["kind"]:
                notices.append(f"'{primary}' and '{follow_up}' cannot happen at the same time, so they are "
                               f"shown one after the other.")
            if len(rest) > 1:
                notices.append("Only two main actions are used across the five scenes; "
                               + ", ".join(f"'{h[1]}'" for h in rest[1:]) + " left out.")

    if primary is None:
        if supporting:
            primary, confidence, source = "stand", "medium", "default"
            notices.append("No main movement was described, so the character stands naturally while "
                           f"{supporting.replace('_', ' ')}.")
        else:
            custom = _custom_action(text)
            if custom:
                primary, confidence, source = "custom", "medium", "custom"
                notices.append(f"Your action is used as you wrote it: \"{custom}\".")
            else:
                primary, confidence, source = DEFAULT_PRIMARY, "low", "default"
                notices.append("No specific action was recognised, so a natural advertisement pose is used. "
                               "Describe what the character does, e.g. \"A woman is sitting on the road\".")

    if supporting and primary not in SUPPORTING_ACTIONS[supporting]["compatible"]:
        notices.append(f"'{supporting.replace('_', ' ')}' does not fit well with '{primary}' in a "
                       f"five-second clip, so it was left out.")
        supporting = None

    objects = []
    if supporting and SUPPORTING_ACTIONS[supporting]["object"]:
        objects.append(SUPPORTING_ACTIONS[supporting]["object"])
    location = _detect_location(text)
    # Scene words are looked for with the supporting action removed ("talking on the phone" is not a place).
    scene_text = text
    for start, _, end in sup_hits:
        scene_text = _blank(scene_text, start, end)
    scene = _detect_scene(re.sub(r"\s+", " ", scene_text))
    said = next((start for start, k, _ in sup_hits if k == "present"), None)
    topic, topic_place = _detect_topic(text[said:]) if said is not None else (None, None)
    scene = scene or topic_place     # "advertises a modern building": that building is the place to show
    seat = _detect_seat(text) if "sit" in (primary, follow_up) else None

    # A sequence of three or more steps gets one clip per step, in the order written.
    steps = _detect_steps(text) if classifier is None or source != "classifier" else []
    if steps:
        dropped = steps[MAX_STEPS:]
        steps = steps[:MAX_STEPS]
        notices = [n for n in notices if not n.startswith(("Only two main actions", "Only one supporting action"))]
        names = [s["custom"] or " + ".join(k.replace("_", " ") for k in (s["primary"], s["supporting"]) if k)
                 for s in steps]
        notices.append("Your prompt was read as these steps, in order: " + "; ".join(names) + ".")
        if dropped:
            notices.append(f"Only {MAX_STEPS} steps fit in five clips; the last {len(dropped)} left out.")

    return ActionAnalysis(
        original_prompt=raw, subject=subject, primary=primary,
        primary_kind=PRIMARY_ACTIONS[primary]["kind"], supporting=supporting, follow_up=follow_up,
        objects=objects, location=location, camera_hint=camera_hint, topic=topic,
        confidence=confidence, primary_source=source, notices=notices, removed_phrases=removed,
        seat=seat, custom_action=custom if primary == "custom" else None, scene=scene, steps=steps,
    )
