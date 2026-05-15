from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from _common import artifact_path, default_project_file, get_shots, print_summary, project_path, read_json, relpath, write_json
from ai_video_poc.models import Shot
from ai_video_poc.providers import AidpImageProvider


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate still images from an image_plan.json artifact.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--image-plan", default="script/image_plan.json", help="Path to image_plan.json.")
    parser.add_argument("--out-plan", default=None, help="Updated image plan path. Defaults to --image-plan.")
    parser.add_argument("--summary", default="script/image_summary.json", help="Summary JSON path.")
    parser.add_argument("--size", default="1024x1536", help="Default image size.")
    parser.add_argument("--quality", default="low", help="AIDP image quality.")
    parser.add_argument("--force", action="store_true", help="Regenerate images even if files exist.")
    args = parser.parse_args()

    project = project_path(args.project)
    image_plan_path = artifact_path(project, args.image_plan)
    out_plan_path = artifact_path(project, args.out_plan or args.image_plan)
    summary_path = artifact_path(project, args.summary)
    image_plan = read_json(image_plan_path)
    provider = AidpImageProvider()

    summary: dict[str, Any] = {
        "tool": "generate_images",
        "project": str(project),
        "image_plan_path": relpath(project, out_plan_path),
        "shots": [],
    }

    for item in get_shots(image_plan):
        shot_id = str(item.get("shot_id") or "").strip()
        if not shot_id:
            raise ValueError("Every image plan shot must contain shot_id")

        output_value = item.get("image_path") or item.get("output_path") or f"images/{shot_id}_first_frame.png"
        output_path = artifact_path(project, output_value)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_path.exists() and output_path.stat().st_size > 0 and not args.force:
            status = "skipped_existing"
            provider_name = item.get("image_provider") or item.get("provider") or "existing_image"
            note = "file already exists"
        else:
            shot = _shot_from_plan(item, args.size)
            result = provider.generate(
                shot,
                output_path,
                size=str(item.get("size") or args.size),
                quality=str(item.get("quality") or args.quality),
            )
            status = "generated"
            provider_name = result.provider
            note = result.note

        item["image_path"] = relpath(project, output_path)
        item["output_path"] = relpath(project, output_path)
        item["image_provider"] = provider_name
        if note:
            item["image_note"] = note

        summary["shots"].append(
            {
                "shot_id": shot_id,
                "status": status,
                "image_path": relpath(project, output_path),
                "provider": provider_name,
                "note": note,
            }
        )

    write_json(out_plan_path, image_plan)
    write_json(summary_path, summary)
    print_summary(summary)


def _shot_from_plan(item: dict[str, Any], default_size: str) -> Shot:
    prompt = (
        item.get("first_frame_prompt")
        or item.get("prompt")
        or item.get("image_prompt")
        or item.get("visual_prompt")
    )
    if not prompt:
        raise ValueError(f"Image plan shot {item.get('shot_id')} must contain prompt or first_frame_prompt")

    return Shot(
        shot_id=str(item["shot_id"]),
        title=str(item.get("title") or item["shot_id"]),
        duration_sec=float(item.get("duration_sec") or 6.0),
        narration=str(item.get("narration") or ""),
        visual_prompt=str(item.get("visual_prompt") or prompt),
        first_frame_prompt=str(prompt),
        motion_prompt=str(item.get("motion_prompt") or "static image"),
        camera_prompt=str(item.get("camera_prompt") or default_size),
        negative_prompt=str(item.get("negative_prompt") or ""),
    )


if __name__ == "__main__":
    main()
