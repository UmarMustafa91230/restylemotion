"""
prompt_engine – ReStyleMotion's Prompt Enhancement Engine.

Turns one short action description ("A man is walking on the road while watching his phone")
into five connected, concise Wan 2.2 scene prompts. The stages are separate modules so each can be
evaluated (and replaced) on its own:

    action_understanding  ->  scene_planner  ->  prompt_builder  ->  simplifier
                                   ^                   ^
                             background            continuity

Nothing in this package calls a video model; it only produces text and plans.
"""
from .engine import PromptEnhancementEngine, EnhancementRequest, EnhancementResult  # noqa: F401
from .action_understanding import analyze_action, ActionAnalysis, InvalidPrompt  # noqa: F401
