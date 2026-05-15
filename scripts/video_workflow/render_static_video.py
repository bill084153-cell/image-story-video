from __future__ import annotations

import argparse

from _common import artifact_path, print_summary, project_path, relpath, write_json
from ai_video_poc.static_video import render_static_video


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a silent static-image video with burned-in subtitles.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--storyboard", default="script/storyboard_timed.json", help="Storyboard JSON path.")
    parser.add_argument("--image-plan", default="script/image_plan.json", help="Image plan JSON path.")
    parser.add_argument("--subtitle-plan", default="subtitles/subtitle_plan.json", help="Subtitle plan JSON path.")
    parser.add_argument("--out", default="videos/storyboard_silent.mp4", help="Silent video output path.")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1280)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--summary", default="videos/render_summary.json", help="Summary JSON path.")
    args = parser.parse_args()

    project = project_path(args.project)
    storyboard_path = artifact_path(project, args.storyboard)
    image_plan_path = artifact_path(project, args.image_plan)
    subtitle_plan_path = artifact_path(project, args.subtitle_plan)
    output_path = artifact_path(project, args.out)
    summary_path = artifact_path(project, args.summary)

    render_static_video(
        storyboard_path=storyboard_path,
        image_plan_path=image_plan_path,
        subtitle_plan_path=subtitle_plan_path,
        output_path=output_path,
        width=args.width,
        height=args.height,
        fps=args.fps,
    )
    summary = {
        "tool": "render_static_video",
        "project": str(project),
        "storyboard_path": relpath(project, storyboard_path),
        "image_plan_path": relpath(project, image_plan_path),
        "subtitle_plan_path": relpath(project, subtitle_plan_path),
        "video_path": relpath(project, output_path),
        "width": args.width,
        "height": args.height,
        "fps": args.fps,
        "motion": "static",
    }
    write_json(summary_path, summary)
    print_summary(summary)


if __name__ == "__main__":
    main()
