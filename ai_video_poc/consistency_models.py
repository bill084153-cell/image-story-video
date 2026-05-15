from __future__ import annotations

from pathlib import Path
import json

from pydantic import BaseModel, Field


class FactCharacter(BaseModel):
    id: str
    name: str
    role: str = ""
    facts: list[str] = Field(default_factory=list)


class FactsDocument(BaseModel):
    title: str
    summary: str
    must_keep: list[str] = Field(default_factory=list)
    event_order: list[str] = Field(default_factory=list)
    characters: list[FactCharacter] = Field(default_factory=list)
    lesson: str = ""

    def write(self, path: Path) -> None:
        _write_json(path, self.model_dump())


class StyleBible(BaseModel):
    style: str
    palette: str = ""
    camera: str = ""
    negative_prompt: str = ""


class CharacterBibleEntry(BaseModel):
    id: str
    name: str
    appearance: str
    costume: str = ""
    consistency_anchor: str


class SceneBibleEntry(BaseModel):
    id: str
    name: str
    description: str
    consistency_anchor: str = ""


class VisualBible(BaseModel):
    style_bible: StyleBible
    character_bible: list[CharacterBibleEntry] = Field(default_factory=list)
    scene_bible: list[SceneBibleEntry] = Field(default_factory=list)

    def write(self, path: Path) -> None:
        _write_json(path, self.model_dump())


class SubtitleUnit(BaseModel):
    text: str
    start_sec: float
    end_sec: float


class SubtitlePlanShot(BaseModel):
    shot_id: str
    narration: str
    duration_sec: float
    units: list[SubtitleUnit]


class SubtitlePlan(BaseModel):
    language: str = "zh-CN"
    total_duration_sec: float
    shots: list[SubtitlePlanShot]

    def write(self, path: Path) -> None:
        _write_json(path, self.model_dump())


class StoryboardV2Shot(BaseModel):
    shot_id: str
    beat_id: str
    title: str
    duration_sec: float
    narration: str
    subtitle_units: list[SubtitleUnit] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)
    scene_id: str = ""
    image_prompt: str
    negative_prompt: str
    qa_requirements: list[str] = Field(default_factory=list)


class StoryboardV2(BaseModel):
    title: str
    narration_full: str
    shots: list[StoryboardV2Shot]

    def write(self, path: Path) -> None:
        _write_json(path, self.model_dump())


class ImagePlanShot(BaseModel):
    shot_id: str
    image_path: str
    prompt: str
    negative_prompt: str
    consistency_anchors: list[str] = Field(default_factory=list)


class ImagePlan(BaseModel):
    provider: str = "aidp_image"
    shots: list[ImagePlanShot]

    def write(self, path: Path) -> None:
        _write_json(path, self.model_dump())


class QaIssue(BaseModel):
    severity: str
    field: str
    message: str


class QaShotReport(BaseModel):
    shot_id: str
    status: str
    issues: list[QaIssue] = Field(default_factory=list)


class QaReport(BaseModel):
    status: str
    shots: list[QaShotReport]
    notes: list[str] = Field(default_factory=list)

    def write(self, path: Path) -> None:
        _write_json(path, self.model_dump())


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
