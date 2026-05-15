from __future__ import annotations

import argparse

from _common import artifact_path, get_shots, print_summary, project_path, read_json, relpath, write_json
from ai_video_poc.consistency_models import SubtitlePlan, SubtitlePlanShot, SubtitleUnit
from ai_video_poc.subtitles import split_subtitle_text, write_srt


def main() -> None:
    parser = argparse.ArgumentParser(description="Build subtitle_plan.json and SRT from storyboard narration.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--storyboard", default="script/storyboard_timed.json", help="Storyboard with measured durations.")
    parser.add_argument("--out", default="subtitles/subtitle_plan.json", help="Subtitle plan JSON path.")
    parser.add_argument("--srt", default="subtitles/storyboard.srt", help="SRT output path.")
    parser.add_argument("--max-chars", type=int, default=18, help="Maximum characters per subtitle unit.")
    args = parser.parse_args()

    project = project_path(args.project)
    storyboard_path = artifact_path(project, args.storyboard)
    out_path = artifact_path(project, args.out)
    srt_path = artifact_path(project, args.srt)
    storyboard = read_json(storyboard_path)

    subtitle_shots: list[SubtitlePlanShot] = []
    total = 0.0
    for shot in get_shots(storyboard):
        shot_id = str(shot.get("shot_id") or "").strip()
        narration = str(shot.get("narration") or "").strip()
        duration = float(shot.get("duration_sec") or 1.0)
        if not shot_id or not narration:
            raise ValueError("Every storyboard shot must contain shot_id and narration")
        units = _subtitle_units(narration, duration, args.max_chars)
        subtitle_shots.append(
            SubtitlePlanShot(
                shot_id=shot_id,
                narration=narration,
                duration_sec=round(duration, 3),
                units=units,
            )
        )
        total += duration

    plan = SubtitlePlan(total_duration_sec=round(total, 3), shots=subtitle_shots)
    write_json(out_path, plan.model_dump())
    write_srt(plan, srt_path)

    summary = {
        "tool": "build_subtitles",
        "project": str(project),
        "subtitle_plan_path": relpath(project, out_path),
        "srt_path": relpath(project, srt_path),
        "total_duration_sec": round(total, 3),
        "shots": [
            {"shot_id": shot.shot_id, "unit_count": len(shot.units), "duration_sec": shot.duration_sec}
            for shot in subtitle_shots
        ],
    }
    print_summary(summary)


def _subtitle_units(text: str, duration: float, max_chars: int) -> list[SubtitleUnit]:
    parts = split_subtitle_text(text, max_chars=max_chars) or [text]
    cursor = 0.0
    total_weight = sum(max(1, len(part)) for part in parts) or 1
    units: list[SubtitleUnit] = []
    for idx, part in enumerate(parts):
        if idx == len(parts) - 1:
            end = duration
        else:
            share = max(1, len(part)) / total_weight
            end = min(duration, cursor + duration * share)
        if end <= cursor:
            end = min(duration, cursor + 0.8)
        units.append(SubtitleUnit(text=part, start_sec=round(cursor, 3), end_sec=round(end, 3)))
        cursor = end
    return units


if __name__ == "__main__":
    main()
