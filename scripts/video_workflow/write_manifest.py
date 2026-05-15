from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from _common import artifact_path, get_shots, print_summary, project_path, read_json, relpath, write_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a final video workflow manifest.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--title", default=None, help="Video title. Defaults to storyboard title.")
    parser.add_argument("--storyboard", default="script/storyboard_timed.json")
    parser.add_argument("--image-plan", default="script/image_plan.json")
    parser.add_argument("--subtitle-plan", default="subtitles/subtitle_plan.json")
    parser.add_argument("--silent-video", default="videos/storyboard_silent.mp4")
    parser.add_argument("--audio", default="audio/narration.mp3")
    parser.add_argument("--final-video", default="final/output.mp4")
    parser.add_argument("--image-summary", default="script/image_summary.json")
    parser.add_argument("--tts-summary", default="audio/tts_summary.json")
    parser.add_argument("--render-summary", default="videos/render_summary.json")
    parser.add_argument("--mux-summary", default="final/mux_summary.json")
    parser.add_argument("--probe", default="script/probe.json")
    parser.add_argument("--out", default="manifest.json")
    args = parser.parse_args()

    project = project_path(args.project)
    storyboard_path = artifact_path(project, args.storyboard)
    image_plan_path = artifact_path(project, args.image_plan)
    subtitle_plan_path = artifact_path(project, args.subtitle_plan)
    silent_video_path = artifact_path(project, args.silent_video)
    audio_path = artifact_path(project, args.audio)
    final_video_path = artifact_path(project, args.final_video)

    storyboard = _read_optional(storyboard_path) or {}
    image_plan = _read_optional(image_plan_path) or {}
    probe = _read_optional(artifact_path(project, args.probe))
    image_summary = _read_optional(artifact_path(project, args.image_summary))
    tts_summary = _read_optional(artifact_path(project, args.tts_summary))
    render_summary = _read_optional(artifact_path(project, args.render_summary))
    mux_summary = _read_optional(artifact_path(project, args.mux_summary))

    final_exists = final_video_path.exists() and final_video_path.stat().st_size > 0
    manifest = {
        "schema_version": "image-story-video-manifest-v1",
        "title": args.title or storyboard.get("title") or project.name,
        "status": "completed" if final_exists else "partial",
        "output_dir": str(project),
        "artifacts": {
            "storyboard": relpath(project, storyboard_path),
            "image_plan": relpath(project, image_plan_path),
            "subtitle_plan": relpath(project, subtitle_plan_path),
            "silent_video": relpath(project, silent_video_path),
            "audio": relpath(project, audio_path),
            "final_video": relpath(project, final_video_path),
            "probe": relpath(project, artifact_path(project, args.probe)),
        },
        "providers": {
            "image_summary": image_summary,
            "tts_summary": tts_summary,
            "render_summary": render_summary,
            "mux_summary": mux_summary,
        },
        "media": probe,
        "shots": _merge_shot_manifest(storyboard, image_plan, tts_summary),
        "warnings": _warnings(final_exists, probe, mux_summary),
    }
    out_path = artifact_path(project, args.out)
    write_json(out_path, manifest)
    print_summary(manifest)


def _read_optional(path: Path) -> dict[str, Any] | None:
    if path.exists() and path.stat().st_size > 0:
        return read_json(path)
    return None


def _merge_shot_manifest(
    storyboard: dict[str, Any],
    image_plan: dict[str, Any],
    tts_summary: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    image_by_shot = {str(item.get("shot_id")): item for item in image_plan.get("shots", []) if isinstance(item, dict)}
    tts_by_shot = {
        str(item.get("shot_id")): item
        for item in (tts_summary or {}).get("shots", [])
        if isinstance(item, dict)
    }
    rows: list[dict[str, Any]] = []
    for shot in get_shots(storyboard):
        shot_id = str(shot.get("shot_id"))
        image = image_by_shot.get(shot_id, {})
        tts = tts_by_shot.get(shot_id, {})
        rows.append(
            {
                "shot_id": shot_id,
                "title": shot.get("title"),
                "duration_sec": shot.get("duration_sec"),
                "image_path": image.get("image_path") or image.get("output_path"),
                "image_provider": image.get("image_provider") or image.get("provider"),
                "audio_path": shot.get("audio_path") or tts.get("audio_path"),
                "tts_provider": tts.get("provider"),
            }
        )
    return rows


def _warnings(
    final_exists: bool,
    probe: dict[str, Any] | None,
    mux_summary: dict[str, Any] | None,
) -> list[str]:
    warnings: list[str] = []
    if not final_exists:
        warnings.append("final video is missing or empty")
    if mux_summary and mux_summary.get("mux_degraded"):
        warnings.append("mux was degraded; final video may not contain narration audio")
    if probe and not probe.get("has_audio"):
        warnings.append("probe did not detect an audio stream")
    cv2_data = (probe or {}).get("cv2") if probe else None
    if isinstance(cv2_data, dict) and not cv2_data.get("opened"):
        warnings.append("OpenCV could not open the final video")
    return warnings


if __name__ == "__main__":
    main()
