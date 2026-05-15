from __future__ import annotations

from pathlib import Path
import json
from typing import Any

from pydantic import BaseModel, Field


class Shot(BaseModel):
    shot_id: str
    title: str
    duration_sec: float = Field(default=6.0, ge=1.0, le=30.0)
    narration: str
    visual_prompt: str
    first_frame_prompt: str
    motion_prompt: str = ""
    camera_prompt: str = ""
    negative_prompt: str = ""


class Storyboard(BaseModel):
    title: str
    source_summary: str
    style_preset: str = "cinematic_historical_illustration"
    visual_style: str = "cinematic historical illustration, warm light, detailed scene"
    aspect_ratio: str = "9:16"
    language: str = "zh-CN"
    shots: list[Shot]

    @property
    def narration(self) -> str:
        return "\n".join(shot.narration.strip() for shot in self.shots if shot.narration.strip())


class ShotAsset(BaseModel):
    shot_id: str
    image_path: str
    image_provider: str
    image_note: str = ""


class ProjectManifest(BaseModel):
    project_id: str
    title: str
    status: str
    output_dir: str
    storyboard_path: str
    silent_video_path: str | None = None
    audio_path: str | None = None
    final_video_path: str | None = None
    mux_degraded: bool = False
    provider_notes: list[str] = Field(default_factory=list)
    shot_assets: list[ShotAsset] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def write(self, path: Path) -> None:
        path.write_text(json.dumps(self.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
