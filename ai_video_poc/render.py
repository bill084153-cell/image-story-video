from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .fonts import get_font, wrap_text
from .models import Storyboard


def size_for_aspect(aspect_ratio: str) -> tuple[int, int, str]:
    if aspect_ratio == "16:9":
        return 1280, 720, "1536x1024"
    if aspect_ratio == "1:1":
        return 960, 960, "1024x1024"
    return 720, 1280, "1024x1536"


class KenBurnsVideoProvider:
    def __init__(self, fps: int = 24):
        self.fps = fps
        self.notes: list[str] = []

    def render_project(
        self,
        storyboard: Storyboard,
        image_paths: dict[str, Path],
        output_path: Path,
        width: int,
        height: int,
        subtitle_units: dict[str, list[object]] | None = None,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(output_path), fourcc, self.fps, (width, height))
        if not writer.isOpened():
            raise RuntimeError(f"Could not open VideoWriter for {output_path}")

        try:
            for shot in storyboard.shots:
                image_path = image_paths[shot.shot_id]
                base = Image.open(image_path).convert("RGB")
                base = _resize_cover(base, width, height)
                frames = max(1, math.ceil(shot.duration_sec * self.fps))
                for idx in range(frames):
                    progress = idx / max(1, frames - 1)
                    frame = _ken_burns_frame(base, width, height, progress, direction=_direction_for_shot(shot.shot_id))
                    subtitle = _subtitle_at(subtitle_units.get(shot.shot_id) if subtitle_units else None, idx / self.fps, shot.narration)
                    frame = _draw_subtitle(frame, subtitle)
                    writer.write(cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR))
        finally:
            writer.release()
        self.notes.append("video_provider=ken_burns_fallback")
        return output_path


class PackagedStoryVideoProvider:
    def __init__(self, fps: int = 24, allow_fallback: bool = True):
        self.fps = fps
        self.allow_fallback = allow_fallback
        self.notes: list[str] = []

    def render_project(
        self,
        storyboard: Storyboard,
        image_paths: dict[str, Path],
        clip_paths: dict[str, Path],
        output_path: Path,
        width: int,
        height: int,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(output_path), fourcc, self.fps, (width, height))
        if not writer.isOpened():
            raise RuntimeError(f"Could not open VideoWriter for {output_path}")

        try:
            for shot in storyboard.shots:
                frames = max(1, math.ceil(shot.duration_sec * self.fps))
                clip_path = clip_paths.get(shot.shot_id)
                if clip_path and clip_path.exists() and clip_path.stat().st_size > 0:
                    count = _write_video_clip(writer, clip_path, frames, width, height, shot.narration)
                    self.notes.append(f"{shot.shot_id}: video_provider=wan22_clip frames={count}")
                    continue

                image_path = image_paths.get(shot.shot_id)
                if image_path and image_path.exists() and self.allow_fallback:
                    base = Image.open(image_path).convert("RGB")
                    base = _resize_cover(base, width, height)
                    for idx in range(frames):
                        progress = idx / max(1, frames - 1)
                        frame = _ken_burns_frame(base, width, height, progress, direction=_direction_for_shot(shot.shot_id))
                        frame = _draw_subtitle(frame, shot.narration)
                        writer.write(cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR))
                    self.notes.append(f"{shot.shot_id}: video_provider=ken_burns_fallback_missing_wan22")
                    continue

                background = _pick_title_background(image_paths, shot.shot_id)
                for idx in range(frames):
                    progress = idx / max(1, frames - 1)
                    frame = _title_card_frame(shot.title, shot.narration, background, width, height, progress, shot.shot_id)
                    writer.write(cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR))
                self.notes.append(f"{shot.shot_id}: video_provider=local_packaging_card")
        finally:
            writer.release()
        self.notes.append("video_provider=packaged_story")
        return output_path


def _resize_cover(image: Image.Image, width: int, height: int) -> Image.Image:
    scale = max(width / image.width, height / image.height)
    resized = image.resize((int(image.width * scale) + 2, int(image.height * scale) + 2), Image.Resampling.LANCZOS)
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def _ken_burns_frame(base: Image.Image, width: int, height: int, progress: float, direction: int) -> Image.Image:
    zoom = 1.03 + 0.07 * progress
    zw = int(width * zoom)
    zh = int(height * zoom)
    resized = base.resize((zw, zh), Image.Resampling.LANCZOS)
    max_x = max(0, zw - width)
    max_y = max(0, zh - height)
    if direction % 3 == 0:
        x = int(max_x * progress)
        y = int(max_y * 0.35)
    elif direction % 3 == 1:
        x = int(max_x * (1 - progress))
        y = int(max_y * progress)
    else:
        x = int(max_x * 0.5)
        y = int(max_y * (1 - progress))
    return resized.crop((x, y, x + width, y + height))


def _draw_subtitle(frame: Image.Image, text: str) -> Image.Image:
    draw = ImageDraw.Draw(frame, "RGBA")
    width, height = frame.size
    font = get_font(max(26, width // 24))
    margin_x = max(32, width // 18)
    max_width = width - margin_x * 2
    lines = wrap_text(draw, text, font, max_width)[:3]
    if not lines:
        return frame
    line_h = int(font.size * 1.35)
    box_h = line_h * len(lines) + 34
    y0 = height - box_h - max(40, height // 24)
    draw.rounded_rectangle((margin_x - 18, y0, width - margin_x + 18, y0 + box_h), radius=18, fill=(0, 0, 0, 150))
    y = y0 + 16
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_w = bbox[2] - bbox[0]
        x = (width - line_w) // 2
        draw.text((x + 2, y + 2), line, font=font, fill=(0, 0, 0, 220))
        draw.text((x, y), line, font=font, fill=(255, 250, 235, 255))
        y += line_h
    return frame


def _subtitle_at(units: list[object] | None, seconds: float, fallback: str) -> str:
    if not units:
        return fallback
    for unit in units:
        start = float(getattr(unit, "start_sec", 0.0))
        end = float(getattr(unit, "end_sec", 0.0))
        if start <= seconds <= end:
            return str(getattr(unit, "text", fallback))
    if seconds < float(getattr(units[0], "start_sec", 0.0)):
        return str(getattr(units[0], "text", fallback))
    return str(getattr(units[-1], "text", fallback))


def _write_video_clip(
    writer: cv2.VideoWriter,
    clip_path: Path,
    target_frames: int,
    width: int,
    height: int,
    subtitle: str,
) -> int:
    cap = cv2.VideoCapture(str(clip_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open generated clip {clip_path}")
    frames: list[Image.Image] = []
    try:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            frame = Image.fromarray(rgb).convert("RGB")
            frame = _resize_cover(frame, width, height)
            frames.append(frame)
    finally:
        cap.release()
    if not frames:
        raise RuntimeError(f"Generated clip has no frames: {clip_path}")

    for idx in range(target_frames):
        src_idx = min(len(frames) - 1, int(idx * len(frames) / max(1, target_frames)))
        frame = _draw_subtitle(frames[src_idx].copy(), subtitle)
        writer.write(cv2.cvtColor(np.array(frame), cv2.COLOR_RGB2BGR))
    return len(frames)


def _pick_title_background(image_paths: dict[str, Path], shot_id: str) -> Image.Image | None:
    preferred = "s003" if shot_id == "outro" else "s001"
    path = image_paths.get(preferred)
    if path and path.exists():
        return Image.open(path).convert("RGB")
    for path in image_paths.values():
        if path.exists():
            return Image.open(path).convert("RGB")
    return None


def _title_card_frame(
    title: str,
    narration: str,
    background: Image.Image | None,
    width: int,
    height: int,
    progress: float,
    shot_id: str,
) -> Image.Image:
    if background is not None:
        base = _resize_cover(background, width, height)
        base = _ken_burns_frame(base, width, height, min(1.0, progress * 0.8), direction=_direction_for_shot(shot_id))
        base = base.filter(ImageFilter.GaussianBlur(radius=6))
    else:
        base = Image.new("RGB", (width, height), (44, 36, 28))

    overlay = Image.new("RGBA", (width, height), (28, 20, 12, 120))
    frame = Image.alpha_composite(base.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(frame, "RGBA")

    for y in range(height):
        alpha = int(130 * (y / max(1, height - 1)))
        draw.line([(0, y), (width, y)], fill=(0, 0, 0, alpha))

    label_font = get_font(max(24, width // 30))
    title_font = get_font(max(52, width // 10))
    body_font = get_font(max(28, width // 24))
    small_font = get_font(max(22, width // 34))

    label = "成语故事"
    label_bbox = draw.textbbox((0, 0), label, font=label_font)
    label_w = label_bbox[2] - label_bbox[0]
    label_x = (width - label_w) // 2
    label_y = int(height * 0.23)
    draw.rounded_rectangle((label_x - 28, label_y - 12, label_x + label_w + 28, label_y + label_font.size + 16), radius=18, fill=(217, 172, 100, 210))
    draw.text((label_x, label_y), label, font=label_font, fill=(40, 28, 18, 255))

    title_lines = wrap_text(draw, title, title_font, int(width * 0.78))[:2]
    y = int(height * 0.34)
    for line in title_lines:
        bbox = draw.textbbox((0, 0), line, font=title_font)
        line_w = bbox[2] - bbox[0]
        x = (width - line_w) // 2
        draw.text((x + 3, y + 3), line, font=title_font, fill=(0, 0, 0, 180))
        draw.text((x, y), line, font=title_font, fill=(255, 246, 222, 255))
        y += int(title_font.size * 1.25)

    summary_lines = wrap_text(draw, narration, body_font, int(width * 0.78))[:4]
    y = int(height * 0.58)
    for line in summary_lines:
        bbox = draw.textbbox((0, 0), line, font=body_font)
        line_w = bbox[2] - bbox[0]
        x = (width - line_w) // 2
        draw.text((x + 2, y + 2), line, font=body_font, fill=(0, 0, 0, 190))
        draw.text((x, y), line, font=body_font, fill=(255, 250, 236, 255))
        y += int(body_font.size * 1.35)

    footer = "AI 成语讲解"
    footer_bbox = draw.textbbox((0, 0), footer, font=small_font)
    draw.text(((width - (footer_bbox[2] - footer_bbox[0])) // 2, height - int(height * 0.11)), footer, font=small_font, fill=(255, 236, 196, 210))
    return frame.convert("RGB")


def _direction_for_shot(shot_id: str) -> int:
    return sum(ord(ch) for ch in shot_id)
