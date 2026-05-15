from __future__ import annotations

import argparse

from _common import artifact_path, print_summary, project_path, relpath, write_json
from ai_video_poc.providers import MuxProvider


def main() -> None:
    parser = argparse.ArgumentParser(description="Mux silent video and narration audio into final MP4.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--video", default="videos/storyboard_silent.mp4", help="Silent video path.")
    parser.add_argument("--audio", default="audio/narration.mp3", help="Narration audio path.")
    parser.add_argument("--out", default="final/output.mp4", help="Final MP4 path.")
    parser.add_argument("--summary", default="final/mux_summary.json", help="Summary JSON path.")
    args = parser.parse_args()

    project = project_path(args.project)
    video_path = artifact_path(project, args.video)
    audio_path = artifact_path(project, args.audio)
    output_path = artifact_path(project, args.out)
    summary_path = artifact_path(project, args.summary)

    provider = MuxProvider()
    mux_ok = provider.mux(video_path, audio_path, output_path)
    summary = {
        "tool": "mux",
        "project": str(project),
        "video_path": relpath(project, video_path),
        "audio_path": relpath(project, audio_path),
        "final_video_path": relpath(project, output_path),
        "mux_degraded": not mux_ok,
        "provider_notes": provider.notes,
    }
    write_json(summary_path, summary)
    print_summary(summary)


if __name__ == "__main__":
    main()
