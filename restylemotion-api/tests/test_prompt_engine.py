"""
tests/test_prompt_engine.py – the Prompt Enhancement Engine (no video model involved).
Run:  cd restylemotion-api && ..\\.venv\\Scripts\\python -m pytest tests/test_prompt_engine.py -v
"""
import re

import numpy as np
import pytest
from PIL import Image

import scenes
from prompt_engine import PromptEnhancementEngine, EnhancementRequest, analyze_action, InvalidPrompt
from prompt_engine.background import (preset_background, uploaded_background, choose_preset_id,
                                      analyze_uploaded_background)
from prompt_engine.background import BackgroundContext
from prompt_engine.lexicon import LOCATIONS
from prompt_engine.simplifier import MAX_WORDS, tidy

ENGINE = PromptEnhancementEngine(use_default_classifier=False)
PRESET_IDS = [p["id"] for p in scenes.load_presets()]


def enhance(prompt, subject="man", garment="a white linen shirt", background=None, seconds=5.0):
    a = ENGINE.analyze(prompt, subject)
    if background is None:
        pid, _ = choose_preset_id(a.location, a.primary_kind, PRESET_IDS)
        background = preset_background(scenes.get_preset(pid), auto_selected=True, prompt_location=a.location)
    return ENGINE.enhance(EnhancementRequest(prompt, subject, garment, background, seconds), a)


def park_image(path):
    """A simple park-like picture: blue sky on top, green trees and grass below."""
    arr = np.zeros((360, 640, 3), np.uint8)
    arr[:120] = (110, 170, 235)          # sky
    arr[120:240] = (40, 130, 50)         # trees
    arr[240:] = (70, 160, 60)            # grass
    arr[240:, 280:360] = (200, 185, 150)  # path
    Image.fromarray(arr).save(path)
    return str(path)


# ── Test 1: simple action prompt ──────────────────────────────────────────────

def test_simple_prompt_gives_five_connected_scenes():
    r = enhance("A man is walking while checking his phone.")
    assert r.analysis.primary == "walk" and r.analysis.supporting == "phone_check"
    assert [s["number"] for s in r.scenes] == [1, 2, 3, 4, 5]
    actions = [s["action"] for s in r.scenes]
    assert len(set(actions)) == 5, "every clip must be different"
    # logically connected: the phone is taken out/used early and put away before the closing walk
    assert "smartphone" in actions[0] and "scrolling" in actions[1]
    assert "pocket" in actions[3] and "phone" not in actions[4].split(".")[0]
    # no unrelated invented actions
    for a in actions:
        assert not re.search(r"\b(danc|sits?|sitting|wav|jump|run|drink|coffee)\w*", a.lower()), a


def test_single_action_is_varied_not_replaced():
    r = enhance("A woman walks", subject="woman")
    assert r.analysis.supporting is None
    for s in r.scenes:
        first = s["action"].split(".")[0].lower()
        assert re.search(r"walk", first), first
        assert not re.search(r"phone|coffee|bag|book|danc|sit", s["action"].lower())


def test_example_from_spec_shape():
    r = enhance("A man is walking on the road while watching his phone.")
    a = [s["action"] for s in r.scenes]
    assert a[0].startswith("The man starts walking") and "along the road" in a[0]
    assert all(x.startswith("The same man") for x in a[1:])
    assert all("Static" in x for x in a)


# ── Test 2: character preservation ────────────────────────────────────────────

def test_shared_preservation_layer_in_every_prompt():
    r = enhance("A man is walking while checking his phone.")
    shared = r.shared_instructions
    for word in ("same face", "hairstyle", "hair color", "body proportions", "white linen shirt",
                 "unchanged colors", "shoes", "accessories", "Do not redesign"):
        assert word in shared
    for s in r.scenes:
        assert s["shared"] == shared and shared in s["prompt"]
        assert s["prompt"].startswith(s["action"]), "action layer first, shared layer after"
        assert "different clothes" in s["negative_prompt"] and "identity change" in s["negative_prompt"]


def test_enhancer_cannot_redesign_character():
    a = analyze_action("A man takes off his jacket and walks on the road", "man")
    assert a.primary == "walk"
    assert a.removed_phrases == ["takes off his jacket"]
    assert any("outfit or appearance" in n for n in a.notices)
    r = enhance("A man takes off his jacket and walks on the road")
    assert not any("jacket" in s["action"] for s in r.scenes)


def test_disallowed_prompt_rejected():
    with pytest.raises(InvalidPrompt):
        analyze_action("a naked man walks")


@pytest.mark.parametrize("bad", ["", "  ", "ab", "1234 5678", "x" * 400])
def test_invalid_prompts(bad):
    with pytest.raises(InvalidPrompt):
        analyze_action(bad)


def test_selected_subject_wins_over_prompt():
    a = analyze_action("A man walks on the road", "woman")
    assert a.subject == "woman" and any("selected" in n for n in a.notices)
    assert analyze_action("a girl is dancing", "person").subject == "woman"


# ── Test 3: uploaded background ───────────────────────────────────────────────

def test_uploaded_background_is_never_replaced(tmp_path):
    img = park_image(tmp_path / "park.png")
    a = ENGINE.analyze("A man is walking on the road while watching his phone.", "man")
    bg = uploaded_background(img, "", a.location)
    assert "trees" in bg.ambient and "grass" in bg.ambient
    assert any("road" in n and "uploaded background" in n for n in bg.notices)
    r = ENGINE.enhance(EnhancementRequest(a.original_prompt, "man", "", bg, 5), a)
    nouns = "|".join(LOCATIONS)
    for s in r.scenes:
        assert not re.search(rf"\b(along|through|on|in|at) the ({nouns})\b", s["action"].lower()), s["action"]
        assert "Keep the background exactly as in the reference image" in s["shared"]
        assert "different background" in s["negative_prompt"]
    joined = " ".join(s["action"] for s in r.scenes)
    assert "Leaves on the trees sway" in joined
    assert "water" not in joined.lower() and "vehicles" not in joined.lower()  # not in the image


def test_ambient_motion_only_what_the_image_has(tmp_path):
    grey = tmp_path / "wall.png"
    Image.new("RGB", (640, 360), (200, 200, 200)).save(grey)
    assert analyze_uploaded_background(str(grey), "") == ["still"]
    assert "water" in analyze_uploaded_background(str(grey), "a lake shore at sunset")


# ── Test 4: no background ─────────────────────────────────────────────────────

def test_preset_chosen_from_prompt_or_action():
    assert choose_preset_id("garden", "locomotion", PRESET_IDS)[0] == "park"
    assert choose_preset_id("road", "locomotion", PRESET_IDS)[0] == "road"
    assert choose_preset_id(None, "stationary", PRESET_IDS)[0] == "studio"
    pid, why = choose_preset_id("beach", "locomotion", PRESET_IDS)
    assert pid == "road" and "upload" in why


def test_one_background_for_all_clips():
    r = enhance("A man walks through a garden")
    assert r.background.preset_id == "park"
    assert len({s["shared"] for s in r.scenes}) == 1
    assert all("park walkway" in s["action"] for s in r.scenes)


# ── Test 5: complex prompt ────────────────────────────────────────────────────

def test_complex_prompt_is_manageable():
    r = enhance("A man walks through a garden while talking on his phone.")
    assert r.analysis.primary == "walk" and r.analysis.supporting == "phone_call"
    for s in r.scenes:
        plan = s["plan"]
        assert plan["primary"] == "walk"
        assert plan["supporting"] in (None, "phone_call")
        assert s["word_count"] <= MAX_WORDS
        assert s["action"].count("Static") == 1
        assert not re.search(r"camera|tripod|lens", s["prompt"].lower()), "the model paints them into the scene"
        assert not re.search(r"track|push|pull|arc|tilt|cloud|light shifts", s["action"].lower())
    ambient = [sum(s["action"].count(w) for w in ("sway", "move softly", "ripples")) for s in r.scenes]
    assert ambient == [1, 0, 0, 0, 1]


def test_too_many_actions_are_reduced():
    a = analyze_action("A woman walks while smiling and drinking coffee and waving", "woman")
    assert a.supporting == "coffee"
    assert any("Only one supporting action" in n for n in a.notices)


LONG_STORY = ("girl sit on the walking and thn sit on the bench at the road side and take phone from his "
              "pocket and listen the phone call and in next scene he started to eat some food and drink water")


def test_a_sequence_gets_one_clip_per_step_in_order():
    a = analyze_action(LONG_STORY, "man")
    assert [s["primary"] or s["supporting"] or s["custom"] for s in a.steps] == [
        "walk", "sit", "takes phone from his pocket", "phone_call", "eats some food and drinks water"]
    assert a.steps[1]["seat"] == " on the bench"
    assert not any("Only two main actions" in n for n in a.notices)

    # Same background: the later steps happen while still seated, continuing from the clip that sat down.
    same = PromptEnhancementEngine(use_default_classifier=False).enhance(
        EnhancementRequest(LONG_STORY, "man", "", BackgroundContext(mode="upload", label="x")), a)
    actions = [s["action"].split(". ")[0] for s in same.scenes]
    assert "starts walking" in actions[0] and "sits down naturally on the bench" in actions[1]
    assert "stays seated and takes phone" in actions[2] and "talking on the phone" in actions[3]
    assert "stays seated and eats some food and drinks water" in actions[4]
    assert [s["plan"]["start_from"] for s in same.scenes] == [None, None, 2, 2, 2]
    assert len(set(actions)) == 5

    # A different background per clip: every clip starts standing, and "sits down" is not repeated.
    multi = PromptEnhancementEngine(use_default_classifier=False).enhance(
        EnhancementRequest(LONG_STORY, "man", "", BackgroundContext(mode="upload", label="x", independent=True)), a)
    actions = [s["action"].split(". ")[0] for s in multi.scenes]
    assert sum("sits down" in x for x in actions) == 1 and len(set(actions)) == 5
    assert all(s["plan"]["start_from"] is None for s in multi.scenes)


def test_short_sequence_fills_five_clips_without_repeating_sitting():
    a = analyze_action("A girl walks, then sits on the bench, then reads a book", "woman")
    assert len(a.steps) == 3
    multi = PromptEnhancementEngine(use_default_classifier=False).enhance(
        EnhancementRequest(a.original_prompt, "woman", "", BackgroundContext(mode="upload", label="x", independent=True)), a)
    assert [s["plan"]["primary"] for s in multi.scenes] == ["walk", "walk", "sit", "stand", "stand"]
    assert len({s["action"] for s in multi.scenes}) == 5


def test_things_done_at_the_same_time_are_not_a_sequence():
    assert analyze_action("A woman walks while smiling and drinking coffee and waving", "woman").steps == []
    assert analyze_action("A woman walks and smiles and waves", "woman").steps == []
    assert analyze_action("A man is walking on the road while watching his phone", "man").steps == []


def test_contradictory_supporting_action_dropped():
    a = analyze_action("A man runs while reading his phone", "man")
    assert a.primary == "run" and a.supporting is None
    assert any("does not fit" in n for n in a.notices)


def test_sequence_of_two_actions():
    r = enhance("A woman walks along the street and then sits down", subject="woman")
    prims = [s["plan"]["primary"] for s in r.scenes]
    assert prims[:3] == ["walk"] * 3 and prims[3:] == ["sit", "sit"]


def test_short_clips_simplify_motion():
    r = enhance("A man is walking while checking his phone.", seconds=3.0)
    clip4 = r.scenes[3]
    assert clip4["plan"]["supporting"] == "phone_check"  # story kept: the phone is still put away
    assert clip4["plan"]["primary_phase"] != "stop"      # but the primary movement was simplified
    assert any(i["code"] == "too_much_motion" for i in r.issues)


def test_unknown_action_falls_back_to_pose():
    a = analyze_action("something cool for my brand", "person")
    assert a.primary == "pose" and a.confidence == "low"


def test_tidy_removes_repetition():
    assert tidy("The man walks. The man walks.  The the camera follows..") == "The man walks. The camera follows."


def test_classifier_plugin_only_labels():
    class Fake:
        def predict(self, text):
            return "dance", 0.9
    a = PromptEnhancementEngine(classifier=Fake()).analyze("a person moves happily", "person")
    assert a.primary == "dance" and a.primary_source == "classifier"


def test_free_form_action_is_used_as_written():
    a = analyze_action("A girl is jumping with joy on the beach", "woman")
    assert a.primary == "custom" and a.custom_action == "is jumping with joy on the beach"
    assert a.scene == "the beach"
    r = enhance("A girl is jumping with joy", subject="woman")
    assert all("jumping with joy" in s["action"] for s in r.scenes)
    assert len({s["action"] for s in r.scenes}) == 5
    assert not any(i["code"] == "duplicate_clip" for i in r.issues)


def test_sitting_place_and_clip_order():
    a = analyze_action("A girl is sitting on the road", "woman")
    assert (a.primary, a.seat, a.scene) == ("sit", " on the ground", "the road")
    assert analyze_action("A girl sits on a bench in a cozy cafe", "woman").seat == " on the bench"
    r = enhance("A girl is sitting on the road", subject="woman")
    assert [s["plan"]["start_from"] for s in r.scenes] == [None, 1, 1, 1, 1]
    assert "sits down naturally on the ground" in r.scenes[0]["action"]
    r = enhance("A woman walks along the street and then sits down", subject="woman")
    assert [s["plan"]["start_from"] for s in r.scenes] == [None, None, None, None, 4]


def test_scene_words_ignore_objects():
    assert analyze_action("A woman poses and smiles at the camera", "woman").scene is None
    assert analyze_action("A woman walks through a garden while talking on her phone", "woman").scene == "a garden"


# ── Advertising / presenting ─────────────────────────────────────────────────

def test_advertising_is_talking_to_the_camera():
    r = enhance("he is advertiseing my shirt and tels about the building by signaling towards the building by")
    assert r.analysis.primary == "present" and r.analysis.custom_action is None
    assert all("advertise" not in s["action"] and "tels" not in s["action"] for s in r.scenes)
    assert "toward the building behind him" in r.scenes[2]["action"]
    assert [s["plan"]["shot"] for s in r.scenes] == ["knee", "waist", "full", "waist", "knee"]
    assert len({s["action"] for s in r.scenes}) == 5


@pytest.mark.parametrize("prompt, scene, topic", [
    ("A man is advertising a modern office building", "a modern office building", "the building behind {obj}"),
    ("A woman promotes my new restaurant", "a new restaurant", "the restaurant behind {obj}"),
    ("A woman presents a red dress", None, "{pos} dress"),
    ("A person is presenting our school management system", None, None),   # software, not a school
])
def test_what_is_advertised(prompt, scene, topic):
    a = analyze_action(prompt, "man")
    assert (a.primary, a.scene, a.topic) == ("present", scene, topic)


def test_walking_while_advertising():
    r = enhance("A woman is walking in the park while promoting a mobile app", subject="woman")
    assert r.analysis.primary == "walk" and r.analysis.supporting == "present"
    assert all("walk" in s["action"] or "stops" in s["action"] for s in r.scenes)
    assert "talking to the viewer" in r.scenes[1]["action"]


def test_talking_on_the_phone_is_not_advertising():
    a = analyze_action("A man is standing and talking on the phone", "man")
    assert (a.primary, a.supporting) == ("stand", "phone_call") and not a.notices


def test_camera_wishes():
    a = analyze_action("A woman shows off her dress, drone shot", "woman")
    assert a.primary == "pose" and any("camera stays still" in n for n in a.notices)
    r = enhance("A man walks with a close-up of his face")
    assert [s["plan"]["shot"] for s in r.scenes] == ["wide", "close", "knee", "full", "close"]


def test_the_word_camera_never_reaches_the_model():
    for p in ("A man is jumping toward the camera", "A woman waves at the camera", "A man sits down",
              "A man is advertising my shop and talking to the camera", "A woman dances"):
        for s in enhance(p).scenes:
            assert not re.search(r"camera|tripod|lens", s["prompt"].lower()), s["prompt"]
