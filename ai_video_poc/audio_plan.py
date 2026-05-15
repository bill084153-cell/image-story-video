from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .models import Storyboard
from .providers import AutoTtsProvider, ProviderResult


def synthesize_shot_audio(
    storyboard: Storyboard,
    tts_provider: AutoTtsProvider,
    audio_dir: Path,
) -> ProviderResult:
    shot_dir = audio_dir / "shots"
    shot_dir.mkdir(parents=True, exist_ok=True)
    segments: list[Path] = []
    for shot in storyboard.shots:
        estimated = max(1.0, shot.duration_sec)
        segment = tts_provider.synthesize_to_file(shot.narration, shot_dir / f"{shot.shot_id}.mp3", estimated)
        segments.append(segment.path)
        measured = measure_audio_duration(segment.path)
        if measured:
            shot.duration_sec = round(max(1.5, measured), 3)

    output_path = audio_dir / "narration.mp3"
    if len(segments) == 1:
        shutil.copyfile(segments[0], output_path)
        return ProviderResult(output_path, "shot_tts_concat", "single segment copied")

    if _concat_audio(segments, output_path):
        return ProviderResult(output_path, "shot_tts_concat", f"segments={len(segments)}")

    total_duration = sum(shot.duration_sec for shot in storyboard.shots)
    fallback = tts_provider.synthesize(storyboard.narration, audio_dir, total_duration)
    return ProviderResult(fallback.path, fallback.provider, f"shot concat failed; {fallback.note}")


def measure_audio_duration(path: Path) -> float | None:
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        return None
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    text = proc.stderr + proc.stdout
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not match:
        return None
    hours = int(match.group(1))
    minutes = int(match.group(2))
    seconds = float(match.group(3))
    return hours * 3600 + minutes * 60 + seconds


def concat_audio_segments(segments: list[Path], output_path: Path) -> bool:
    return _concat_audio(segments, output_path)


def _concat_audio(segments: list[Path], output_path: Path) -> bool:
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        return False
    cmd = [ffmpeg, "-y"]
    for segment in segments:
        cmd.extend(["-i", str(segment)])
    cmd.extend(
        [
            "-filter_complex",
            f"concat=n={len(segments)}:v=0:a=1",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-b:a",
            "128k",
            str(output_path),
        ]
    )
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return proc.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0


def _find_ffmpeg() -> str | None:
    system = shutil.which("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None
