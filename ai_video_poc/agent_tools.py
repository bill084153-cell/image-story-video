from __future__ import annotations

import json
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2

from .audio_plan import measure_audio_duration
from .models import Shot
from .providers import AidpImageProvider, EdgeTtsProvider, MuxProvider, ProviderResult
from .static_video import render_static_video
from .subtitles import _srt_time


class AgentToolError(RuntimeError):
    pass


@dataclass
class AgentToolRuntime:
    output_dir: Path
    title: str
    source_text: str
    image_quality: str = "low"
    require_image_api: bool = True
    width: int = 720
    height: int = 1280
    fps: int = 24
    max_agent_depth: int = 1
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        for name in ["script", "images", "audio/shots", "subtitles", "videos", "final"]:
            (self.output_dir / name).mkdir(parents=True, exist_ok=True)

    def execute(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool == "init_project":
            return self.init_project(arguments)
        if tool == "write_json_artifact":
            return self.write_json_artifact(arguments)
        if tool == "read_json_artifact":
            return self.read_json_artifact(arguments)
        if tool == "generate_image":
            return self.generate_image(arguments)
        if tool == "generate_tts":
            return self.generate_tts(arguments)
        if tool == "measure_audio":
            return self.measure_audio(arguments)
        if tool == "write_subtitles":
            return self.write_subtitles(arguments)
        if tool == "concat_audio":
            return self.concat_audio(arguments)
        if tool == "render_static_video":
            return self.render_static_video(arguments)
        if tool == "mux_video_audio":
            return self.mux_video_audio(arguments)
        if tool == "probe_media":
            return self.probe_media(arguments)
        if tool == "write_manifest":
            return self.write_manifest(arguments)
        if tool == "finish":
            return self.finish(arguments)
        raise AgentToolError(f"Unknown tool: {tool}")

    def init_project(self, arguments: dict[str, Any]) -> dict[str, Any]:
        request = {
            "title": arguments.get("title") or self.title,
            "text": arguments.get("text") or self.source_text,
            "options": arguments.get("options") or {},
            "created_at": int(time.time()),
        }
        self._write_json(self.output_dir / "script" / "request.json", request)
        return {
            "project_dir": str(self.output_dir),
            "script_dir": str(self.output_dir / "script"),
            "image_dir": str(self.output_dir / "images"),
            "audio_dir": str(self.output_dir / "audio"),
            "subtitle_dir": str(self.output_dir / "subtitles"),
            "video_dir": str(self.output_dir / "videos"),
            "final_dir": str(self.output_dir / "final"),
            "max_agent_depth": self.max_agent_depth,
        }

    def write_json_artifact(self, arguments: dict[str, Any]) -> dict[str, Any]:
        relative_path = arguments.get("path") or arguments.get("relative_path")
        content = arguments.get("content")
        if not relative_path:
            raise AgentToolError("write_json_artifact requires path")
        if content is None:
            raise AgentToolError("write_json_artifact requires content")
        path = self._path(relative_path)
        self._write_json(path, content)
        return {"path": str(path), "bytes": path.stat().st_size}

    def read_json_artifact(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = self._path(arguments.get("path") or arguments.get("relative_path") or "")
        if not path.exists():
            raise AgentToolError(f"JSON artifact not found: {path}")
        return {"path": str(path), "content": json.loads(path.read_text(encoding="utf-8"))}

    def generate_image(self, arguments: dict[str, Any]) -> dict[str, Any]:
        shot_id = str(arguments.get("shot_id") or "")
        prompt = str(arguments.get("prompt") or "")
        if not shot_id or not prompt:
            raise AgentToolError("generate_image requires shot_id and prompt")
        output_path = self._path(arguments.get("output_path") or f"images/{shot_id}_first_frame.png")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shot = Shot(
            shot_id=shot_id,
            title=str(arguments.get("title") or shot_id),
            narration=str(arguments.get("narration") or ""),
            visual_prompt=prompt,
            first_frame_prompt=prompt,
            negative_prompt=str(arguments.get("negative_prompt") or ""),
        )
        result = AidpImageProvider().generate(
            shot,
            output_path,
            size=str(arguments.get("size") or "1024x1536"),
            quality=str(arguments.get("quality") or self.image_quality),
        )
        if self.require_image_api and result.provider != "aidp_image":
            raise AgentToolError(f"Image API required, got {result.provider}")
        self.notes.append(f"{shot_id}: image_provider={result.provider}")
        return {
            "shot_id": shot_id,
            "image_path": str(result.path),
            "provider": result.provider,
            "note": result.note,
            "bytes": result.path.stat().st_size,
        }

    def generate_tts(self, arguments: dict[str, Any]) -> dict[str, Any]:
        shot_id = str(arguments.get("shot_id") or "")
        text = str(arguments.get("text") or arguments.get("narration") or "")
        if not shot_id or not text:
            raise AgentToolError("generate_tts requires shot_id and text")
        output_path = self._path(arguments.get("output_path") or f"audio/shots/{shot_id}.mp3")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        result = EdgeTtsProvider().synthesize(text, output_path, float(arguments.get("duration_sec") or 1.0))
        duration = measure_audio_duration(result.path)
        self.notes.append(f"{shot_id}: tts_provider={result.provider}")
        return {
            "shot_id": shot_id,
            "audio_path": str(result.path),
            "provider": result.provider,
            "duration_sec": round(duration or 0.0, 3),
            "bytes": result.path.stat().st_size,
        }

    def measure_audio(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = self._path(arguments.get("path") or arguments.get("audio_path") or "")
        duration = measure_audio_duration(path)
        if duration is None:
            raise AgentToolError(f"Could not measure audio duration: {path}")
        return {"path": str(path), "duration_sec": round(duration, 3)}

    def write_subtitles(self, arguments: dict[str, Any]) -> dict[str, Any]:
        content = arguments.get("content") or arguments.get("subtitle_plan")
        if not isinstance(content, dict):
            raise AgentToolError("write_subtitles requires content/subtitle_plan object")
        plan_path = self._path(arguments.get("plan_path") or "subtitles/subtitle_plan.json")
        srt_path = self._path(arguments.get("srt_path") or "subtitles/storyboard.srt")
        self._write_json(plan_path, content)
        self._write_srt(content, srt_path)
        return {"subtitle_plan_path": str(plan_path), "srt_path": str(srt_path), "bytes": srt_path.stat().st_size}

    def concat_audio(self, arguments: dict[str, Any]) -> dict[str, Any]:
        audio_paths = [self._path(item) for item in arguments.get("audio_paths", [])]
        if not audio_paths:
            raise AgentToolError("concat_audio requires audio_paths")
        output_path = self._path(arguments.get("output_path") or "audio/narration.mp3")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg = self._find_ffmpeg()
        if not ffmpeg:
            raise AgentToolError("ffmpeg is not available")
        cmd = [ffmpeg, "-y"]
        for path in audio_paths:
            if not path.exists():
                raise AgentToolError(f"Missing audio segment: {path}")
            cmd.extend(["-i", str(path)])
        cmd.extend(["-filter_complex", f"concat=n={len(audio_paths)}:v=0:a=1", "-ar", "24000", "-ac", "1", "-b:a", "128k", str(output_path)])
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            raise AgentToolError(f"ffmpeg concat failed: {proc.stderr[-500:]}")
        duration = measure_audio_duration(output_path)
        return {"audio_path": str(output_path), "duration_sec": round(duration or 0.0, 3), "bytes": output_path.stat().st_size}

    def render_static_video(self, arguments: dict[str, Any]) -> dict[str, Any]:
        output_path = self._path(arguments.get("output_path") or "videos/storyboard_silent.mp4")
        render_static_video(
            storyboard_path=self._path(arguments.get("storyboard_path") or "script/storyboard.json"),
            image_plan_path=self._path(arguments.get("image_plan_path") or "script/image_plan.json"),
            subtitle_plan_path=self._path(arguments.get("subtitle_plan_path") or "subtitles/subtitle_plan.json"),
            output_path=output_path,
            width=int(arguments.get("width") or self.width),
            height=int(arguments.get("height") or self.height),
            fps=int(arguments.get("fps") or self.fps),
        )
        return {"video_path": str(output_path), "bytes": output_path.stat().st_size}

    def mux_video_audio(self, arguments: dict[str, Any]) -> dict[str, Any]:
        video_path = self._path(arguments.get("video_path") or "videos/storyboard_silent.mp4")
        audio_path = self._path(arguments.get("audio_path") or "audio/narration.mp3")
        output_path = self._path(arguments.get("output_path") or "final/output.mp4")
        mux = MuxProvider()
        ok = mux.mux(video_path, audio_path, output_path)
        self.notes.extend(mux.notes)
        return {"final_video_path": str(output_path), "mux_degraded": not ok, "notes": mux.notes, "bytes": output_path.stat().st_size}

    def probe_media(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = self._path(arguments.get("path") or "")
        if not path.exists():
            raise AgentToolError(f"Media not found: {path}")
        result: dict[str, Any] = {"path": str(path), "bytes": path.stat().st_size}
        cap = cv2.VideoCapture(str(path))
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            result.update(
                {
                    "opened": True,
                    "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                    "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                    "fps": fps,
                    "frames": int(frames),
                    "duration_sec": round(frames / max(1, fps), 3),
                }
            )
        else:
            result["opened"] = False
        cap.release()
        audio_duration = measure_audio_duration(path)
        if audio_duration:
            result["audio_or_container_duration_sec"] = round(audio_duration, 3)
        return result

    def write_manifest(self, arguments: dict[str, Any]) -> dict[str, Any]:
        content = arguments.get("content")
        if not isinstance(content, dict):
            raise AgentToolError("write_manifest requires content object")
        content.setdefault("project_id", uuid.uuid4().hex)
        content.setdefault("title", self.title)
        content.setdefault("output_dir", str(self.output_dir))
        content.setdefault("provider_notes", self.notes)
        path = self._path(arguments.get("path") or "manifest.json")
        self._write_json(path, content)
        return {"manifest_path": str(path), "bytes": path.stat().st_size}

    def finish(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"status": "finished", "summary": arguments.get("summary") or "", "manifest_path": arguments.get("manifest_path") or "manifest.json"}

    def _write_srt(self, plan: dict[str, Any], path: Path) -> None:
        lines: list[str] = []
        index = 1
        offset = 0.0
        for shot in plan.get("shots", []):
            duration = float(shot.get("duration_sec") or 0.0)
            for unit in shot.get("units", []):
                lines.append(str(index))
                lines.append(f"{_srt_time(offset + float(unit.get('start_sec', 0.0)))} --> {_srt_time(offset + float(unit.get('end_sec', 0.0)))}")
                lines.append(str(unit.get("text") or ""))
                lines.append("")
                index += 1
            offset += duration
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")

    def _write_json(self, path: Path, content: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")

    def _path(self, value: str | Path) -> Path:
        if not value:
            raise AgentToolError("Path argument is empty")
        path = Path(value)
        if path.is_absolute():
            return path
        return self.output_dir / path

    def _find_ffmpeg(self) -> str | None:
        system = shutil.which("ffmpeg")
        if system:
            return system
        try:
            import imageio_ffmpeg

            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
