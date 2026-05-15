from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from typing import Any

from _common import artifact_path, get_shots, print_summary, project_path, read_json, relpath, write_json
from ai_video_poc.audio_plan import concat_audio_segments, measure_audio_duration
from ai_video_poc.providers import AutoTtsProvider


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one TTS file per storyboard shot and concatenate narration.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--storyboard", default="script/storyboard.json", help="Path to storyboard JSON.")
    parser.add_argument("--out-storyboard", default="script/storyboard_timed.json", help="Storyboard with measured durations.")
    parser.add_argument("--audio-dir", default="audio", help="Audio output directory.")
    parser.add_argument("--summary", default="audio/tts_summary.json", help="Summary JSON path.")
    parser.add_argument("--force", action="store_true", help="Regenerate shot audio even if files exist.")
    args = parser.parse_args()

    project = project_path(args.project)
    storyboard_path = artifact_path(project, args.storyboard)
    out_storyboard_path = artifact_path(project, args.out_storyboard)
    audio_dir = artifact_path(project, args.audio_dir)
    summary_path = artifact_path(project, args.summary)
    storyboard = read_json(storyboard_path)
    shots = get_shots(storyboard)

    tts_provider = AutoTtsProvider()
    segments: list[Path] = []
    summary: dict[str, Any] = {
        "tool": "generate_tts",
        "project": str(project),
        "storyboard_path": relpath(project, out_storyboard_path),
        "audio_path": relpath(project, audio_dir / "narration.mp3"),
        "shots": [],
    }

    for item in shots:
        shot_id = str(item.get("shot_id") or "").strip()
        narration = str(item.get("narration") or "").strip()
        if not shot_id or not narration:
            raise ValueError("Every storyboard shot must contain shot_id and narration")

        requested_path = item.get("audio_path") or f"audio/shots/{shot_id}.mp3"
        if str(requested_path).startswith("audio/"):
            output_path = artifact_path(project, requested_path)
        else:
            output_path = audio_dir / "shots" / f"{shot_id}.mp3"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_path.exists() and output_path.stat().st_size > 0 and not args.force:
            result_path = output_path
            provider_name = "existing_audio"
            note = "file already exists"
            status = "skipped_existing"
        else:
            result = tts_provider.synthesize_to_file(
                narration,
                output_path,
                float(item.get("duration_sec") or 6.0),
            )
            result_path = result.path
            provider_name = result.provider
            note = result.note
            status = "generated"

        duration = measure_audio_duration(result_path)
        if duration:
            item["duration_sec"] = round(max(1.0, duration), 3)
        item["audio_path"] = relpath(project, result_path)
        segments.append(result_path)
        summary["shots"].append(
            {
                "shot_id": shot_id,
                "status": status,
                "audio_path": relpath(project, result_path),
                "duration_sec": item.get("duration_sec"),
                "provider": provider_name,
                "note": note,
            }
        )

    narration_path = audio_dir / "narration.mp3"
    narration_path.parent.mkdir(parents=True, exist_ok=True)
    if len(segments) == 1:
        shutil.copyfile(segments[0], narration_path)
        concat_ok = True
    else:
        concat_ok = concat_audio_segments(segments, narration_path)
    if not concat_ok:
        raise RuntimeError("Could not concatenate shot TTS audio segments")

    total_duration = measure_audio_duration(narration_path) or sum(float(item.get("duration_sec") or 0) for item in shots)
    storyboard["total_duration_sec"] = round(total_duration, 3)
    summary["total_duration_sec"] = round(total_duration, 3)
    summary["concat_ok"] = concat_ok
    summary["provider_notes"] = tts_provider.notes

    write_json(out_storyboard_path, storyboard)
    write_json(summary_path, summary)
    print_summary(summary)


if __name__ == "__main__":
    main()
