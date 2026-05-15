from __future__ import annotations

import re
from pathlib import Path

from .consistency_models import SubtitlePlan, SubtitlePlanShot, SubtitleUnit
from .models import Storyboard


def build_subtitle_plan(storyboard: Storyboard, max_chars: int = 18) -> SubtitlePlan:
    shots: list[SubtitlePlanShot] = []
    for shot in storyboard.shots:
        parts = split_subtitle_text(shot.narration, max_chars=max_chars)
        duration = max(1.0, shot.duration_sec)
        units: list[SubtitleUnit] = []
        cursor = 0.0
        total_weight = sum(max(1, len(part)) for part in parts) or 1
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
        shots.append(
            SubtitlePlanShot(
                shot_id=shot.shot_id,
                narration=shot.narration,
                duration_sec=round(duration, 3),
                units=units,
            )
        )
    return SubtitlePlan(
        total_duration_sec=round(sum(shot.duration_sec for shot in storyboard.shots), 3),
        shots=shots,
    )


def split_subtitle_text(text: str, max_chars: int = 18) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []

    clauses = [part for part in re.split(r"(?<=[。！？!?；;，,、])", cleaned) if part.strip()]
    units: list[str] = []
    current = ""
    for clause in clauses:
        clause = clause.strip()
        if not clause:
            continue
        if len(clause) > max_chars:
            if current:
                units.append(current)
                current = ""
            units.extend(_split_long_clause(clause, max_chars))
            continue
        candidate = current + clause
        if current and len(candidate) > max_chars:
            units.append(current)
            current = clause
        else:
            current = candidate
    if current:
        units.append(current)
    return units or [cleaned[:max_chars]]


def write_srt(plan: SubtitlePlan, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    index = 1
    offset = 0.0
    for shot in plan.shots:
        for unit in shot.units:
            lines.append(str(index))
            lines.append(f"{_srt_time(offset + unit.start_sec)} --> {_srt_time(offset + unit.end_sec)}")
            lines.append(unit.text)
            lines.append("")
            index += 1
        offset += shot.duration_sec
    path.write_text("\n".join(lines), encoding="utf-8")


def units_by_shot(plan: SubtitlePlan) -> dict[str, list[SubtitleUnit]]:
    return {shot.shot_id: shot.units for shot in plan.shots}


def _split_long_clause(text: str, max_chars: int) -> list[str]:
    return [text[idx : idx + max_chars] for idx in range(0, len(text), max_chars)]


def _srt_time(seconds: float) -> str:
    millis = int(round(seconds * 1000))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"
