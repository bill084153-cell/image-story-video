from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Any

from _common import artifact_path, get_shots, print_summary, project_path, read_json, relpath, write_json
from ai_video_poc.providers import AidpImageProvider
from generate_images import _shot_from_plan


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate images with AIDP only, retrying until success.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--image-plan", default="script/image_plan.json")
    parser.add_argument("--summary", default="script/image_summary.json")
    parser.add_argument("--size", default="1024x1536")
    parser.add_argument("--quality", default="high")
    parser.add_argument("--timeout-sec", type=int, default=600)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--max-attempts", type=int, default=0, help="0 means retry forever.")
    parser.add_argument("--shot-id", action="append", default=[], help="Only generate matching shot_id. Can be passed more than once.")
    args = parser.parse_args()

    project = project_path(args.project)
    image_plan_path = artifact_path(project, args.image_plan)
    summary_path = artifact_path(project, args.summary)
    image_plan = read_json(image_plan_path)
    provider = AidpImageProvider(timeout_sec=args.timeout_sec)

    summary: dict[str, Any] = {
        "tool": "generate_images_aidp_wait",
        "project": str(project),
        "image_plan_path": relpath(project, image_plan_path),
        "size": args.size,
        "quality": args.quality,
        "timeout_sec": args.timeout_sec,
        "shots": [],
    }

    selected = set(args.shot_id)
    for item in get_shots(image_plan):
        shot_id = str(item.get("shot_id") or "").strip()
        if not shot_id:
            raise ValueError("Every image plan shot must contain shot_id")
        if selected and shot_id not in selected:
            continue

        output_value = item.get("image_path") or item.get("output_path") or f"images/{shot_id}_first_frame.png"
        output_path = artifact_path(project, output_value)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_path.exists() and output_path.stat().st_size > 0 and not args.force:
            row = {
                "shot_id": shot_id,
                "status": "skipped_existing",
                "image_path": relpath(project, output_path),
                "provider": item.get("image_provider") or "existing_image",
                "note": "file already exists",
            }
            summary["shots"].append(row)
            print_summary(row)
            continue

        attempt = 0
        while True:
            attempt += 1
            print(f"[aidp] {project.name}/{shot_id} attempt={attempt}", flush=True)
            try:
                result = provider.generate(
                    _shot_from_plan(item, args.size),
                    output_path,
                    size=str(item.get("size") or args.size),
                    quality=str(item.get("quality") or args.quality),
                )
                if result.provider != "aidp_image":
                    raise RuntimeError(f"Unexpected image provider: {result.provider}")

                item["image_path"] = relpath(project, result.path)
                item["output_path"] = relpath(project, result.path)
                item["image_provider"] = "aidp_image"
                item["image_note"] = result.note
                row = {
                    "shot_id": shot_id,
                    "status": "generated",
                    "attempts": attempt,
                    "image_path": relpath(project, result.path),
                    "provider": "aidp_image",
                    "note": result.note,
                }
                summary["shots"].append(row)
                write_json(image_plan_path, image_plan)
                write_json(summary_path, summary)
                print_summary(row)
                break
            except Exception as exc:
                if args.max_attempts and attempt >= args.max_attempts:
                    raise
                wait_sec = min(90, 15 * attempt)
                print(f"[aidp] {project.name}/{shot_id} failed: {exc}; retrying in {wait_sec}s", flush=True)
                time.sleep(wait_sec)

    write_json(image_plan_path, image_plan)
    write_json(summary_path, summary)
    print_summary(summary)


if __name__ == "__main__":
    main()
