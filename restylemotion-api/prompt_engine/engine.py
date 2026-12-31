"""
engine.py – the PromptEnhancementEngine facade.

    engine = PromptEnhancementEngine()
    analysis = engine.analyze("A man is walking on the road while watching his phone", subject="man")
    background = ...  # background.uploaded_background(...) or background.preset_background(...)
    result = engine.enhance(EnhancementRequest(analysis.original_prompt, "man", "a white shirt",
                                               background, clip_seconds=5), analysis)
    result.scenes[0]["prompt"], result.scenes[0]["negative_prompt"]

Every video provider receives prompts produced here; providers never write their own prompts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .action_understanding import ActionAnalysis, ActionClassifier, analyze_action, default_classifier
from .background import BackgroundContext
from .prompt_builder import CharacterProfile, build_prompt, shared_layer, negative_prompt
from .scene_planner import plan_scenes
from .simplifier import validate_plans, validate_prompts

ENGINE_VERSION = "1.0"


@dataclass
class EnhancementRequest:
    prompt: str
    subject: str = "person"
    garment_desc: str = ""
    background: Optional[BackgroundContext] = None
    clip_seconds: float = 5.0


@dataclass
class EnhancementResult:
    analysis: ActionAnalysis
    background: BackgroundContext
    character: CharacterProfile
    shared_instructions: str
    negative_prompt: str
    scenes: list[dict]
    issues: list[dict]
    notices: list[str] = field(default_factory=list)
    engine_version: str = ENGINE_VERSION

    def to_dict(self) -> dict:
        return {
            "engine_version": self.engine_version,
            "analysis": self.analysis.to_dict(),
            "background": self.background.to_dict(),
            "character_description": self.character.description(),
            "shared_instructions": self.shared_instructions,
            "negative_prompt": self.negative_prompt,
            "scenes": self.scenes,
            "issues": self.issues,
            "notices": self.notices,
        }


class PromptEnhancementEngine:
    def __init__(self, classifier: Optional[ActionClassifier] = None, use_default_classifier: bool = True):
        self.classifier = classifier if classifier is not None else (
            default_classifier() if use_default_classifier else None)

    def analyze(self, prompt: str, subject: str = "person") -> ActionAnalysis:
        return analyze_action(prompt, subject, self.classifier)

    def enhance(self, req: EnhancementRequest, analysis: Optional[ActionAnalysis] = None) -> EnhancementResult:
        if req.background is None:
            raise ValueError("EnhancementRequest.background is required")
        analysis = analysis or self.analyze(req.prompt, req.subject)
        character = CharacterProfile(subject=analysis.subject, garment_desc=req.garment_desc)
        plans = plan_scenes(analysis, req.background)
        issues = validate_plans(plans, req.clip_seconds)
        shared = shared_layer(character, req.background)
        built = [build_prompt(p, character, req.background, shared) for p in plans]
        issues += validate_prompts(built, req.background)
        return EnhancementResult(
            analysis=analysis, background=req.background, character=character,
            shared_instructions=built[0].shared if built else shared,
            negative_prompt=negative_prompt(req.background),
            scenes=[b.to_dict() for b in built],
            issues=[i.to_dict() for i in issues],
            notices=list(analysis.notices) + list(req.background.notices),
        )
