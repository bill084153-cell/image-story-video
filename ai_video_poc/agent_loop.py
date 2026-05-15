from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

from .agent_tools import AgentToolError, AgentToolRuntime
from .pipeline import load_source_text, manifest_summary
from .models import ProjectManifest
from .providers import _extract_response_text


SYSTEM_PROMPT = """
你是一个网络短视频制作专家，擅长制作“旁白 + 静态图片 + 字幕”的中文短视频。

你会收到 title/text/options。你必须自主规划并调用工具完成成片。

重要架构原则：
1. 不要假设代码里有任何题材规则。所有角色、场景、事实、分镜、图片提示词、QA 都由你基于输入文本决定。
2. 不要要求开发者为某个典故写特殊代码。换 title/text 后，流程必须复用。
3. 不要使用图生视频模型。当前视频形态是静态图片停留 + 字幕 + 旁白。
4. 图片必须静止，不要平移、缩放、抖动或 Ken Burns。
5. 中文字幕必须来自对应分镜旁白，不要另写一套字幕。
6. 如果工具失败，你应该基于工具错误修正参数并重试，或在无法完成时明确结束失败。
7. 生图必须调用 generate_image，不能用文字卡片替代。
8. 你必须落盘 manifest.json，并在最终视频完成后调用 finish。

每一轮你只能返回一个 JSON object，不要 Markdown，不要解释，不要代码块。

如果要调用工具，返回：
{"tool":"tool_name","arguments":{...}}

如果任务完成，返回：
{"tool":"finish","arguments":{"summary":"string","manifest_path":"manifest.json"}}

可用工具：

1. init_project
arguments: {"title":"string","text":"string","options":{}}

2. write_json_artifact
arguments: {"path":"script/storyboard.json","content":{}}
用途：写 facts.json、visual_bible.json、storyboard.json、image_plan.json、qa_report.json 等。

3. read_json_artifact
arguments: {"path":"script/storyboard.json"}

4. generate_image
arguments: {"shot_id":"s001","title":"string","narration":"string","prompt":"string","negative_prompt":"string","output_path":"images/s001_first_frame.png","size":"1024x1536","quality":"low"}

5. generate_tts
arguments: {"shot_id":"s001","text":"该分镜旁白","output_path":"audio/shots/s001.mp3"}
返回真实音频时长 duration_sec。

6. measure_audio
arguments: {"path":"audio/shots/s001.mp3"}

7. write_subtitles
arguments: {"plan_path":"subtitles/subtitle_plan.json","srt_path":"subtitles/storyboard.srt","content":{"language":"zh-CN","total_duration_sec":0,"shots":[{"shot_id":"s001","narration":"string","duration_sec":0,"units":[{"text":"string","start_sec":0,"end_sec":1}]}]}}

8. concat_audio
arguments: {"audio_paths":["audio/shots/s001.mp3"],"output_path":"audio/narration.mp3"}

9. render_static_video
arguments: {"storyboard_path":"script/storyboard.json","image_plan_path":"script/image_plan.json","subtitle_plan_path":"subtitles/subtitle_plan.json","output_path":"videos/storyboard_silent.mp4","width":720,"height":1280,"fps":24}

10. mux_video_audio
arguments: {"video_path":"videos/storyboard_silent.mp4","audio_path":"audio/narration.mp3","output_path":"final/output.mp4"}

11. probe_media
arguments: {"path":"final/output.mp4"}

12. write_manifest
arguments: {"path":"manifest.json","content":{}}

建议步骤：
init_project -> write facts -> write visual_bible -> write storyboard -> write image_plan -> generate_image for each shot -> generate_tts for each shot -> write_subtitles using returned durations -> concat_audio -> render_static_video -> mux_video_audio -> probe_media -> write qa_report -> write_manifest -> finish
"""


@dataclass
class AgentRunConfig:
    title: str
    source_text: str
    output_dir: Path
    shots: int = 4
    aspect_ratio: str = "9:16"
    style: str = "国风历史讲解"
    image_quality: str = "low"
    require_image_api: bool = True
    max_iterations: int = 80


class AgentLoop:
    endpoint = "https://aidp.bytedance.net/api/modelhub/online/responses"

    def __init__(self, config: AgentRunConfig):
        self.config = config
        self.ak = os.getenv("AIDP_TEXT_AK") or os.getenv("AIDP_AK")
        if not self.ak:
            raise RuntimeError("AIDP_AK or AIDP_TEXT_AK is required for agent-run")
        self.model = os.getenv("AIDP_TEXT_MODEL", "gpt-5.4-2026-03-05")
        self.max_output_tokens = int(os.getenv("AIDP_AGENT_MAX_OUTPUT_TOKENS", "8192"))
        self.runtime = AgentToolRuntime(
            output_dir=config.output_dir,
            title=config.title,
            source_text=config.source_text,
            image_quality=config.image_quality,
            require_image_api=config.require_image_api,
        )
        self.trace_path = config.output_dir / "script" / "agent_trace.jsonl"
        self.history: list[dict[str, Any]] = []

    def run(self) -> dict[str, Any]:
        self.history.append(
            {
                "role": "user",
                "content": {
                    "title": self.config.title,
                    "text": self.config.source_text,
                    "options": {
                        "shots": self.config.shots,
                        "aspect_ratio": self.config.aspect_ratio,
                        "style": self.config.style,
                        "image_quality": self.config.image_quality,
                        "require_image_api": self.config.require_image_api,
                    },
                },
            }
        )
        last_result: dict[str, Any] = {}
        for iteration in range(1, self.config.max_iterations + 1):
            model_text = self._request_model()
            action = self._parse_action(model_text)
            trace: dict[str, Any] = {
                "iteration": iteration,
                "model_text": model_text,
                "parsed_action": action,
                "time": int(time.time()),
            }
            if not action:
                tool_result = {"ok": False, "error": "Model response was not a valid JSON tool action. Return exactly one JSON object."}
                self.history.append({"role": "assistant", "content": model_text})
                self.history.append({"role": "tool", "content": tool_result})
                trace["tool_result"] = tool_result
                self._write_trace(trace)
                continue

            tool = action.get("tool")
            arguments = action.get("arguments") or {}
            self.history.append({"role": "assistant", "content": action})
            try:
                result = self.runtime.execute(str(tool), arguments)
                tool_result = {"ok": True, "tool": tool, "result": result}
            except Exception as exc:
                tool_result = {"ok": False, "tool": tool, "error": str(exc)}
            self.history.append({"role": "tool", "content": tool_result})
            trace["tool_result"] = tool_result
            self._write_trace(trace)
            last_result = tool_result

            if tool == "finish" and tool_result.get("ok"):
                manifest_path = self.config.output_dir / str((arguments or {}).get("manifest_path") or "manifest.json")
                if manifest_path.exists():
                    return {"status": "completed", "manifest_path": str(manifest_path), "last_result": last_result}
                self.history.append(
                    {
                        "role": "tool",
                        "content": {
                            "ok": False,
                            "error": "finish called before manifest.json exists. Write manifest first.",
                        },
                    }
                )
        return {"status": "max_iterations_reached", "last_result": last_result}

    def _request_model(self) -> str:
        prompt = self._build_prompt()
        logid = f"ai-video-agent-{int(time.time())}-{uuid.uuid4().hex[:8]}"
        response = requests.post(
            f"{self.endpoint}?{urlencode({'ak': self.ak})}",
            headers={"Content-Type": "application/json", "X-TT-LOGID": logid},
            json={
                "model": self.model,
                "max_output_tokens": self.max_output_tokens,
                "input": [
                    {
                        "role": "user",
                        "content": [{"type": "input_text", "text": prompt}],
                    }
                ],
            },
            timeout=240,
        )
        response.raise_for_status()
        return _extract_response_text(response.json())

    def _build_prompt(self) -> str:
        compact_history = self.history[-30:]
        return (
            SYSTEM_PROMPT
            + "\n\n当前对话历史 JSON：\n"
            + json.dumps(compact_history, ensure_ascii=False, indent=2)
            + "\n\n请返回下一步 JSON action。"
        )

    def _parse_action(self, text: str) -> dict[str, Any] | None:
        cleaned = text.strip()
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
        decoder = json.JSONDecoder()
        try:
            data, _ = decoder.raw_decode(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{", cleaned)
            if not match:
                return None
            fragment = cleaned[match.start() :]
            try:
                data, _ = decoder.raw_decode(fragment)
            except json.JSONDecodeError:
                return None
        if isinstance(data, dict) and isinstance(data.get("tool"), str):
            data.setdefault("arguments", {})
            return data
        if isinstance(data, dict) and "final" in data:
            return {"tool": "finish", "arguments": data.get("final") or {}}
        return None

    def _write_trace(self, payload: dict[str, Any]) -> None:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(payload, ensure_ascii=False) + "\n")


def run_agent_pipeline(config: AgentRunConfig) -> str:
    result = AgentLoop(config).run()
    manifest_path = Path(result.get("manifest_path") or config.output_dir / "manifest.json")
    if manifest_path.exists():
        manifest = ProjectManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))
        return manifest_summary(manifest)
    return json.dumps(result, ensure_ascii=False, indent=2)
