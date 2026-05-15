from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import cv2

from _common import artifact_path, print_summary, project_path, relpath, write_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe an MP4 and write machine-readable media metadata.")
    parser.add_argument("--project", required=True, help="Project output directory.")
    parser.add_argument("--media", default="final/output.mp4", help="Media path to inspect.")
    parser.add_argument("--out", default="script/probe.json", help="Probe JSON path.")
    args = parser.parse_args()

    project = project_path(args.project)
    media_path = artifact_path(project, args.media)
    out_path = artifact_path(project, args.out)
    if not media_path.exists():
        raise FileNotFoundError(media_path)

    cv2_data = _probe_with_cv2(media_path)
    ffprobe_data = _probe_with_ffprobe(media_path)
    ffmpeg_data = _probe_with_ffmpeg(media_path)
    summary = {
        "tool": "probe",
        "project": str(project),
        "media_path": relpath(project, media_path),
        "exists": media_path.exists(),
        "size_bytes": media_path.stat().st_size,
        "cv2": cv2_data,
        "ffprobe": ffprobe_data,
        "ffmpeg": ffmpeg_data,
    }
    summary["has_audio"] = _has_audio(ffprobe_data) or bool((ffmpeg_data or {}).get("has_audio"))
    write_json(out_path, summary)
    print_summary(summary)


def _probe_with_cv2(path: Path) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(path))
    try:
        opened = bool(cap.isOpened())
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        return {
            "opened": opened,
            "width": width,
            "height": height,
            "fps": round(fps, 3),
            "frame_count": frame_count,
            "duration_sec": round(frame_count / fps, 3) if fps else None,
        }
    finally:
        cap.release()


def _probe_with_ffprobe(path: Path) -> dict[str, Any] | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        return {"error": proc.stderr[-500:]}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"error": "ffprobe returned invalid JSON", "stdout": proc.stdout[-500:]}


def _probe_with_ffmpeg(path: Path) -> dict[str, Any] | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        try:
            import imageio_ffmpeg

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    text = proc.stderr + proc.stdout
    return {
        "tool": ffmpeg,
        "has_audio": "Audio:" in text,
        "has_video": "Video:" in text,
    }


def _has_audio(payload: dict[str, Any] | None) -> bool:
    if not payload:
        return False
    streams = payload.get("streams")
    if not isinstance(streams, list):
        return False
    return any(isinstance(item, dict) and item.get("codec_type") == "audio" for item in streams)


if __name__ == "__main__":
    main()
