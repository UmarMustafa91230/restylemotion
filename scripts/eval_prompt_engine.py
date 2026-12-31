"""
eval_prompt_engine.py – evaluate the action-understanding stage of the Prompt Enhancement Engine.

    cd restylemotion-api
    ..\\.venv\\Scripts\\python ..\\scripts\\eval_prompt_engine.py            # rule-based analyser
    set ACTION_MODEL_PATH=path\\to\\distilbert && ..\\.venv\\Scripts\\python ..\\scripts\\eval_prompt_engine.py

Reports accuracy for the main action, supporting action and location, plus prompt statistics
(words per clip, issues fixed by the simplifier). Extend LABELLED with your own annotated prompts.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "restylemotion-api"))

import scenes  # noqa: E402
from prompt_engine import PromptEnhancementEngine, EnhancementRequest  # noqa: E402
from prompt_engine.background import preset_background, choose_preset_id  # noqa: E402

# (prompt, main action, supporting action, location)
LABELLED = [
    ("A man is walking on the road while watching his phone.", "walk", "phone_check", "road"),
    ("A man walks through a garden while talking on his phone.", "walk", "phone_call", "garden"),
    ("A woman is walking while checking her phone.", "walk", "phone_check", None),
    ("A girl strolls in the park holding a cup of coffee", "walk", "coffee", "park"),
    ("A woman carries shopping bags outside the mall", None, "bags", "mall"),
    ("A man jogs along the beach", "jog", None, "beach"),
    ("A man is running in the city", "run", None, "city"),
    ("A woman stands on the street and smiles", "stand", "smile", "street"),
    ("A model poses in the studio", "pose", None, "studio"),
    ("A man sits on a bench reading a book", "sit", "book", None),
    ("A woman dances happily", "dance", "smile", None),
    ("A man waves at the camera", None, "wave", None),
    ("A woman walks across campus looking around", "walk", "look_around", "campus"),
    ("A man is waiting at the station talking on the phone", "stand", "phone_call", "station"),
    ("A woman walks with an umbrella on the sidewalk", "walk", "umbrella", "sidewalk"),
    ("A guy walks and then sits down", "walk", None, None),
    ("A woman is showing off her outfit", "pose", None, None),
    ("A man listens to music while walking down the street", "walk", "music", "street"),
]
# Expected main action when the prompt names none: the engine's documented default.
DEFAULT_FOR = {"bags": "stand", "wave": "stand"}


def main():
    engine = PromptEnhancementEngine()
    src = "classifier" if engine.classifier else "rules"
    presets = [p["id"] for p in scenes.load_presets()]
    hits = {"primary": 0, "supporting": 0, "location": 0}
    words, fixed = [], 0
    for prompt, prim, sup, loc in LABELLED:
        a = engine.analyze(prompt, "person")
        exp_prim = prim or DEFAULT_FOR.get(sup, "pose")
        ok = (a.primary == exp_prim, a.supporting == sup, a.location == loc)
        for k, v in zip(hits, ok):
            hits[k] += v
        pid, _ = choose_preset_id(a.location, a.primary_kind, presets)
        bg = preset_background(scenes.get_preset(pid), auto_selected=True, prompt_location=a.location)
        r = engine.enhance(EnhancementRequest(prompt, a.subject, "", bg, 5.0), a)
        words += [s["word_count"] for s in r.scenes]
        fixed += sum(1 for i in r.issues if i["fixed"])
        mark = "OK " if all(ok) else "ERR"
        print(f"{mark} {prompt[:55]:55} -> {a.primary:6} {str(a.supporting):12} {str(a.location):9}")
    n = len(LABELLED)
    print(f"\nanalyser: {src}   prompts: {n}")
    for k, v in hits.items():
        print(f"  {k:10} accuracy: {v}/{n} = {v / n:.0%}")
    print(f"  words per clip prompt: min {min(words)}, mean {sum(words) / len(words):.0f}, max {max(words)}")
    print(f"  issues fixed automatically by the simplifier: {fixed}")


if __name__ == "__main__":
    main()
