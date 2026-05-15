from __future__ import annotations

import asyncio
import base64
import json
import math
import os
import random
import re
import shutil
import subprocess
import time
import uuid
import warnings
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import numpy as np
from PIL import Image, ImageDraw
warnings.filterwarnings("ignore", message=r"urllib3 .*doesn't match.*")
import requests

from .fonts import get_font, wrap_text
from .models import Shot, Storyboard


class ProviderError(RuntimeError):
    pass


@dataclass
class ProviderResult:
    path: Path
    provider: str
    note: str = ""


def _json_from_text(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def _extract_response_text(payload: dict[str, Any]) -> str:
    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    if isinstance(payload.get("text"), str):
        return payload["text"]

    output = payload.get("output")
    if isinstance(output, list):
        chunks: list[str] = []
        for item in output:
            content = item.get("content") if isinstance(item, dict) else None
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    if isinstance(part.get("text"), str):
                        chunks.append(part["text"])
                    elif isinstance(part.get("output_text"), str):
                        chunks.append(part["output_text"])
            elif isinstance(content, str):
                chunks.append(content)
        if chunks:
            return "\n".join(chunks)

    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message", {})
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return message["content"]

    raise ProviderError(f"Cannot extract text from response keys: {sorted(payload.keys())}")


class AidpResponsesTextProvider:
    endpoint = "https://aidp.bytedance.net/api/modelhub/online/responses"

    def __init__(self, ak: str | None = None, model: str | None = None, timeout_sec: int = 180):
        self.ak = ak or os.getenv("AIDP_TEXT_AK") or os.getenv("AIDP_AK")
        self.model = model or os.getenv("AIDP_TEXT_MODEL", "gpt-5.4-2026-03-05")
        self.timeout_sec = timeout_sec
        self.max_output_tokens = int(os.getenv("AIDP_TEXT_MAX_OUTPUT_TOKENS", "4096"))

    def generate(self, title: str, source_text: str, shots: int, aspect_ratio: str, style_preset: str) -> Storyboard:
        if not self.ak:
            raise ProviderError("AIDP_TEXT_AK is not configured")

        prompt = f"""
你是短视频分镜导演。请把输入材料改写成 {shots} 个镜头的中文短视频分镜。
只返回一个合法 JSON object，不要 Markdown，不要解释，不要代码块。
所有字符串必须是单行文本，不能包含原始换行符；字符串内部如果需要引号，请改写成中文书名号或省略。

JSON schema:
{{
  "title": "string",
  "source_summary": "string",
  "style_preset": "{style_preset}",
  "visual_style": "string",
  "aspect_ratio": "{aspect_ratio}",
  "language": "zh-CN",
  "shots": [
    {{
      "shot_id": "s001",
      "title": "string",
      "duration_sec": 6,
      "narration": "中文旁白，控制在 25-45 字",
      "visual_prompt": "中文视觉描述",
      "first_frame_prompt": "适合生图的详细中文提示词",
      "motion_prompt": "镜头运动和主体动作",
      "camera_prompt": "摄影机语言",
      "negative_prompt": "不要出现的内容"
    }}
  ]
}}

要求：
1. 每个镜头只表达一个清楚动作或场景。
2. 百科/典故类内容优先保证事实准确。
3. first_frame_prompt 要包含时代、地点、人物、构图、光线、画风。
4. 不要生成现代文字水印、logo、字幕。

标题：{title}
输入材料：
{source_text}
"""
        text = self._call_text(prompt, logid_prefix="ai-video-poc")
        try:
            storyboard_data = _json_from_text(text)
        except Exception as exc:
            _write_debug_text("aidp_text_raw_invalid.jsonish", text)
            repaired = self._repair_json(text, str(exc))
            _write_debug_text("aidp_text_repaired.jsonish", repaired)
            storyboard_data = _json_from_text(repaired)
        return Storyboard.model_validate(storyboard_data)

    def _call_text(self, prompt: str, logid_prefix: str) -> str:
        logid = f"{logid_prefix}-{int(time.time())}-{uuid.uuid4().hex[:8]}"
        url = f"{self.endpoint}?{urlencode({'ak': self.ak})}"
        response = requests.post(
            url,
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
            timeout=self.timeout_sec,
        )
        response.raise_for_status()
        data = response.json()
        return _extract_response_text(data)

    def _repair_json(self, raw_text: str, parse_error: str) -> str:
        prompt = f"""
下面是一段本应为 JSON 的内容，但它不是合法 JSON。请修复成合法 JSON object。
只返回 JSON，不要 Markdown，不要解释，不要代码块。
不要改变字段语义。所有字符串必须是单行文本。

解析错误：{parse_error}

待修复内容：
{raw_text}
"""
        return self._call_text(prompt, logid_prefix="ai-video-poc-json-repair")


class RuleBasedTextProvider:
    def generate(self, title: str, source_text: str, shots: int, aspect_ratio: str, style_preset: str) -> Storyboard:
        if "孟母三迁" in title or "孟母三迁" in source_text:
            return Storyboard(
                title="孟母三迁",
                source_summary="孟母为了给孟子寻找更好的成长环境，三次搬家，最终定居学宫旁。",
                style_preset=style_preset,
                visual_style="国风历史绘本，温暖自然光，战国时期街巷与学宫，细腻人物表情",
                aspect_ratio=aspect_ratio,
                shots=[
                    Shot(
                        shot_id="s001",
                        title="墓地旁的童年",
                        duration_sec=6.0,
                        narration="孟子小时候住在墓地附近，常模仿丧葬礼仪，孟母看见后忧心忡忡。",
                        visual_prompt="战国时期郊外墓地旁，年幼的孟子在空地上模仿哭拜，母亲站在门前担忧地望着他，国风历史绘本，温暖但略显萧瑟的光线。",
                        first_frame_prompt="竖版画面，战国时期郊外墓地旁，低矮茅屋，年幼男孩模仿丧葬哭拜，母亲在门前担忧凝视，古代衣袍，国风历史绘本，电影感构图，柔和自然光，不要文字水印。",
                        motion_prompt="镜头缓慢推进，母亲从远处看向孩子，气氛安静。",
                        camera_prompt="slow push in, medium wide shot",
                        negative_prompt="现代建筑，现代服装，文字，logo，水印，恐怖画面",
                    ),
                    Shot(
                        shot_id="s002",
                        title="集市里的模仿",
                        duration_sec=6.0,
                        narration="搬到集市旁后，孟子又学商贩叫卖讨价，孟母发现这里仍不适合读书。",
                        visual_prompt="古代集市人声鼎沸，小孟子站在摊位旁学商贩叫卖，孟母在人群边观察，画面热闹但略显杂乱。",
                        first_frame_prompt="竖版画面，战国古代集市，摊贩、布匹、竹篮和路人，年幼男孩学商贩叫卖，母亲在人群一侧思索，国风历史绘本，丰富细节，暖色日光，不要文字水印。",
                        motion_prompt="镜头横向轻移，表现集市热闹与母亲的犹豫。",
                        camera_prompt="slow lateral pan, busy market ambience",
                        negative_prompt="现代招牌，现代货币，文字，logo，水印",
                    ),
                    Shot(
                        shot_id="s003",
                        title="学宫旁的定居",
                        duration_sec=6.0,
                        narration="最后孟母迁到学宫旁，孟子开始模仿读书礼仪，她终于安心定居。",
                        visual_prompt="古代学宫旁，孩子们诵读行礼，小孟子端正学习，孟母在一旁露出欣慰神情。",
                        first_frame_prompt="竖版画面，战国时期学宫门前，竹简、书案、孩子们行礼读书，年幼孟子认真学习，母亲在旁欣慰微笑，国风历史绘本，清晨暖光，庄重安宁，不要文字水印。",
                        motion_prompt="镜头缓慢拉近孟子读书，母亲微笑点头。",
                        camera_prompt="slow dolly in, calm educational atmosphere",
                        negative_prompt="现代学校，现代课桌，文字，logo，水印",
                    ),
                ],
            )

        chunks = _split_source(source_text, shots)
        shot_items: list[Shot] = []
        for idx, chunk in enumerate(chunks, start=1):
            shot_id = f"s{idx:03d}"
            short = chunk[:60]
            shot_items.append(
                Shot(
                    shot_id=shot_id,
                    title=f"镜头 {idx}",
                    duration_sec=6.0,
                    narration=short,
                    visual_prompt=f"围绕以下内容生成清晰的叙事画面：{short}",
                    first_frame_prompt=f"竖版叙事插画，围绕以下内容生成一个清晰场景：{short}，电影感构图，柔和光线，不要文字水印。",
                    motion_prompt="镜头缓慢推进，主体轻微运动。",
                    camera_prompt="slow push in",
                    negative_prompt="文字，logo，水印，低清晰度",
                )
            )
        return Storyboard(
            title=title,
            source_summary=source_text[:140],
            style_preset=style_preset,
            aspect_ratio=aspect_ratio,
            shots=shot_items,
        )


class AutoTextProvider:
    def __init__(self):
        self.aidp = AidpResponsesTextProvider()
        self.fallback = RuleBasedTextProvider()
        self.notes: list[str] = []

    def generate(self, title: str, source_text: str, shots: int, aspect_ratio: str, style_preset: str) -> Storyboard:
        try:
            storyboard = self.aidp.generate(title, source_text, shots, aspect_ratio, style_preset)
            self.notes.append("text_provider=aidp_responses")
            return storyboard
        except Exception as exc:
            self.notes.append(f"text_provider=rule_based fallback: {exc}")
            return self.fallback.generate(title, source_text, shots, aspect_ratio, style_preset)


def _split_source(source_text: str, shots: int) -> list[str]:
    parts = [p.strip() for p in re.split(r"[。！？!?；;]\s*", source_text) if p.strip()]
    if len(parts) >= shots:
        return parts[:shots]
    if not source_text:
        return ["画面展示主题。"] * shots
    step = max(1, math.ceil(len(source_text) / shots))
    chunks = [source_text[i : i + step].strip() for i in range(0, len(source_text), step)]
    return (chunks + [chunks[-1]] * shots)[:shots]


class AidpImageProvider:
    endpoint = "https://aidp.bytedance.net/api/modelhub/online/v2/crawl/openai/images/generations"

    def __init__(self, ak: str | None = None, model: str | None = None, timeout_sec: int = 240):
        self.ak = ak or os.getenv("AIDP_IMAGE_AK") or os.getenv("AIDP_AK")
        self.model = model or os.getenv("AIDP_IMAGE_MODEL", "gpt-image-2")
        self.timeout_sec = timeout_sec

    def generate(self, shot: Shot, output_path: Path, size: str, quality: str = "low") -> ProviderResult:
        if not self.ak:
            raise ProviderError("AIDP_IMAGE_AK is not configured")
        url = f"{self.endpoint}?{urlencode({'ak': self.ak})}"
        response: requests.Response | None = None
        logid = ""
        last_error: Exception | None = None
        for attempt in range(4):
            logid = f"ai-video-poc-img-{int(time.time())}-{shot.shot_id}-{uuid.uuid4().hex[:6]}"
            try:
                response = requests.post(
                    url,
                    headers={"Content-Type": "application/json", "X-TT-LOGID": logid},
                    json={
                        "model": self.model,
                        "prompt": shot.first_frame_prompt,
                        "n": 1,
                        "size": size,
                        "quality": quality,
                    },
                    timeout=self.timeout_sec,
                )
                if response.status_code == 429 and attempt < 3:
                    retry_after = response.headers.get("Retry-After")
                    sleep_sec = int(retry_after) if retry_after and retry_after.isdigit() else 8 * (attempt + 1)
                    time.sleep(sleep_sec)
                    continue
                response.raise_for_status()
                break
            except Exception as exc:
                last_error = exc
                if attempt >= 3:
                    raise
                time.sleep(5 * (attempt + 1))
        if response is None:
            raise ProviderError(f"AIDP image request failed: {last_error}")
        payload = response.json()
        data = payload.get("data") or []
        if not data:
            raise ProviderError("AIDP image response has no data")
        item = data[0]
        if item.get("b64_json"):
            output_path.write_bytes(base64.b64decode(item["b64_json"]))
        elif item.get("url"):
            image_resp = requests.get(item["url"], timeout=self.timeout_sec)
            image_resp.raise_for_status()
            output_path.write_bytes(image_resp.content)
        else:
            raise ProviderError("AIDP image response has neither b64_json nor url")
        return ProviderResult(output_path, "aidp_image", f"logid={logid}")


class CardImageProvider:
    palettes = [
        ((48, 37, 28), (225, 179, 109), (248, 238, 211)),
        ((31, 49, 45), (123, 176, 139), (232, 242, 222)),
        ((42, 43, 68), (149, 165, 210), (235, 237, 249)),
    ]

    def generate(self, shot: Shot, output_path: Path, size: str, quality: str = "low") -> ProviderResult:
        width, height = _parse_size(size)
        idx = int(re.sub(r"\D", "", shot.shot_id) or "1") - 1
        bg, accent, paper = self.palettes[idx % len(self.palettes)]
        image = Image.new("RGB", (width, height), bg)
        draw = ImageDraw.Draw(image)

        # Simple layered scene blocks so the fallback is visibly video-friendly.
        for y in range(height):
            ratio = y / max(1, height - 1)
            color = tuple(int(bg[i] * (1 - ratio) + paper[i] * ratio * 0.45) for i in range(3))
            draw.line([(0, y), (width, y)], fill=color)
        random.seed(shot.shot_id)
        for _ in range(16):
            x0 = random.randint(-width // 8, width)
            y0 = random.randint(height // 5, height)
            w = random.randint(width // 12, width // 4)
            h = random.randint(height // 18, height // 7)
            fill = tuple(max(0, min(255, accent[i] + random.randint(-25, 25))) for i in range(3))
            draw.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=18, fill=fill)

        title_font = get_font(max(42, width // 15))
        body_font = get_font(max(30, width // 26))
        small_font = get_font(max(24, width // 34))

        margin = width // 12
        draw.rounded_rectangle((margin, height // 11, width - margin, height // 11 + height // 4), radius=28, fill=(248, 238, 211))
        draw.text((margin + 36, height // 11 + 30), shot.title, font=title_font, fill=(34, 31, 28))
        lines = wrap_text(draw, shot.visual_prompt, body_font, width - 2 * margin - 72)[:5]
        y = height // 11 + 110
        for line in lines:
            draw.text((margin + 36, y), line, font=body_font, fill=(46, 42, 36))
            y += int(body_font.size * 1.35)

        footer = f"{shot.shot_id} · POC fallback first frame"
        draw.text((margin, height - margin), footer, font=small_font, fill=paper)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(output_path)
        return ProviderResult(output_path, "card_fallback", "AIDP image unavailable; generated local storyboard card")


class AutoImageProvider:
    def __init__(self):
        self.aidp = AidpImageProvider()
        self.fallback = CardImageProvider()
        self.notes: list[str] = []

    def generate(self, shot: Shot, output_path: Path, size: str, quality: str = "low") -> ProviderResult:
        try:
            result = self.aidp.generate(shot, output_path, size=size, quality=quality)
            self.notes.append(f"{shot.shot_id}: image_provider=aidp_image")
            return result
        except Exception as exc:
            self.notes.append(f"{shot.shot_id}: image_provider=card_fallback: {exc}")
            return self.fallback.generate(shot, output_path, size=size, quality=quality)


class EdgeTtsProvider:
    def __init__(self, voice: str | None = None):
        self.voice = voice or os.getenv("EDGE_TTS_VOICE", "zh-CN-XiaoxiaoNeural")

    def synthesize(self, text: str, output_path: Path, duration_sec: float) -> ProviderResult:
        try:
            import edge_tts
        except ImportError as exc:
            raise ProviderError("edge-tts is not installed") from exc

        async def _save() -> None:
            communicate = edge_tts.Communicate(text, self.voice)
            await communicate.save(str(output_path))

        asyncio.run(_save())
        return ProviderResult(output_path, "edge_tts", f"voice={self.voice}")


class ToneTtsProvider:
    def synthesize(self, text: str, output_path: Path, duration_sec: float) -> ProviderResult:
        sample_rate = 24_000
        duration_sec = max(1.0, duration_sec)
        total = int(sample_rate * duration_sec)
        audio = np.zeros(total, dtype=np.float32)
        chars = [c for c in text if not c.isspace()]
        if not chars:
            chars = ["。"]
        cursor = 0
        unit = max(600, min(2800, total // max(1, len(chars))))
        for idx, char in enumerate(chars):
            if cursor >= total:
                break
            freq = 220 + (ord(char) % 24) * 12
            n = min(unit, total - cursor)
            t = np.arange(n, dtype=np.float32) / sample_rate
            envelope = np.sin(np.linspace(0, math.pi, n, dtype=np.float32))
            audio[cursor : cursor + n] += 0.18 * np.sin(2 * math.pi * freq * t) * envelope
            cursor += n + int(sample_rate * 0.025)
        pcm = np.clip(audio, -1.0, 1.0)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes((pcm * 32767).astype(np.int16).tobytes())
        return ProviderResult(output_path, "tone_fallback", "edge-tts unavailable; generated audible placeholder narration")


class AutoTtsProvider:
    def __init__(self):
        self.edge = EdgeTtsProvider()
        self.fallback = ToneTtsProvider()
        self.notes: list[str] = []

    def synthesize_to_file(self, text: str, output_path: Path, duration_sec: float) -> ProviderResult:
        try:
            result = self.edge.synthesize(text, output_path, duration_sec)
            self.notes.append(f"tts_provider=edge_tts:{output_path.name}")
            return result
        except Exception as exc:
            wav_path = output_path.with_suffix(".wav")
            self.notes.append(f"tts_provider=tone_fallback:{wav_path.name}: {exc}")
            return self.fallback.synthesize(text, wav_path, duration_sec)

    def synthesize(self, text: str, output_dir: Path, duration_sec: float) -> ProviderResult:
        return self.synthesize_to_file(text, output_dir / "narration.mp3", duration_sec)


class MuxProvider:
    def __init__(self):
        self.notes: list[str] = []

    def mux(self, video_path: Path, audio_path: Path, output_path: Path) -> bool:
        ffmpeg = self._find_ffmpeg()
        if not ffmpeg:
            self.notes.append("mux_degraded: ffmpeg not available")
            shutil.copyfile(video_path, output_path)
            return False
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            str(output_path),
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            self.notes.append(f"mux_degraded: ffmpeg failed: {proc.stderr[-500:]}")
            shutil.copyfile(video_path, output_path)
            return False
        self.notes.append(f"mux_provider=ffmpeg:{ffmpeg}")
        return True

    def _find_ffmpeg(self) -> str | None:
        system = shutil.which("ffmpeg")
        if system:
            return system
        try:
            import imageio_ffmpeg

            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None


def _parse_size(size: str) -> tuple[int, int]:
    width, height = size.lower().split("x", 1)
    return int(width), int(height)


def _write_debug_text(filename: str, content: str) -> None:
    debug_dir = os.getenv("AI_VIDEO_POC_DEBUG_DIR")
    if not debug_dir:
        return
    path = Path(debug_dir)
    path.mkdir(parents=True, exist_ok=True)
    (path / filename).write_text(content, encoding="utf-8")
