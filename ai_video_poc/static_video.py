from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from .render import _draw_subtitle, _resize_cover


def render_static_video(
    *,
    storyboard_path: Path,
    image_plan_path: Path,
    subtitle_plan_path: Path,
    output_path: Path,
    width: int = 720,
    height: int = 1280,
    fps: int = 24,
) -> Path:
    storyboard = _read_json(storyboard_path)
    image_plan = _read_json(image_plan_path)
    subtitle_plan = _read_json(subtitle_plan_path)
    project_dir = storyboard_path.parents[1]

    image_by_shot = {}
    for item in image_plan.get("shots", []):
        image_path = item.get("image_path") or item.get("output_path")
        if item.get("shot_id") and image_path:
            image_by_shot[item["shot_id"]] = _resolve_path(project_dir, image_path)
    subtitles_by_shot = {
        item["shot_id"]: item
        for item in subtitle_plan.get("shots", [])
        if item.get("shot_id")
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(output_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError(f"Could not open VideoWriter for {output_path}")

    try:
        for shot in storyboard.get("shots", []):
            shot_id = shot["shot_id"]
            image_path = image_by_shot.get(shot_id)
            if not image_path or not image_path.exists():
                raise FileNotFoundError(f"Missing image for {shot_id}: {image_path}")
            subtitle_shot = subtitles_by_shot.get(shot_id, {})
            duration = float(subtitle_shot.get("duration_sec") or shot.get("duration_sec") or 1.0)
            frames = max(1, math.ceil(duration * fps))
            base = _resize_cover(Image.open(image_path).convert("RGB"), width, height)
            for idx in range(frames):
                seconds = idx / fps
                text = _subtitle_at(subtitle_shot.get("units", []), seconds, shot.get("narration", ""))
                frame = _draw_subtitle(base.copy(), text)
                writer.write(cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR))
    finally:
        writer.release()
    return output_path


def _subtitle_at(units: list[dict[str, Any]], seconds: float, fallback: str) -> str:
    if not units:
        return fallback
    base_start = min(float(unit.get("start_sec", 0.0)) for unit in units)
    probe_seconds = seconds + base_start if base_start > 0 else seconds
    for unit in units:
        if float(unit.get("start_sec", 0.0)) <= probe_seconds <= float(unit.get("end_sec", 0.0)):
            return str(unit.get("text") or fallback)
    if probe_seconds < float(units[0].get("start_sec", 0.0)):
        return str(units[0].get("text") or fallback)
    return str(units[-1].get("text") or fallback)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_path(project_dir: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    if path.exists():
        return path
    return project_dir / path
