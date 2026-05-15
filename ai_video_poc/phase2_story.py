from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from .models import ProjectManifest, Shot, ShotAsset, Storyboard
from .providers import AutoTtsProvider, MuxProvider
from .render import PackagedStoryVideoProvider


STORY_SHOT_IDS = ("s001", "s002", "s003")


def build_mengmu_packaged_storyboard(base: Storyboard) -> Storyboard:
    base_shots = {shot.shot_id: shot for shot in base.shots}
    story_shots: list[Shot] = []
    for shot_id in STORY_SHOT_IDS:
        if shot_id in base_shots:
            shot = base_shots[shot_id].model_copy(deep=True)
            shot.duration_sec = max(5.0, min(7.0, shot.duration_sec))
            story_shots.append(shot)

    if len(story_shots) != 3:
        raise ValueError(f"Expected 3 story shots {STORY_SHOT_IDS}, got {[shot.shot_id for shot in story_shots]}")

    intro = Shot(
        shot_id="intro",
        title="今天聊成语：孟母三迁",
        duration_sec=5.0,
        narration="今天给大家介绍一下孟母三迁这个典故。它讲的是孟子的母亲，为了孩子的成长环境，三次搬家的故事。",
        visual_prompt="古风成语故事片头，竹简、书卷、温暖光线，端庄而亲切。",
        first_frame_prompt="",
        motion_prompt="片头文字缓慢浮现，背景轻微推进。",
        camera_prompt="slow push in",
        negative_prompt="logo，水印，现代字体错乱",
    )
    outro = Shot(
        shot_id="outro",
        title="故事里的道理",
        duration_sec=9.0,
        narration="这就是孟母三迁的故事。它告诉我们，环境会悄悄影响一个人的习惯和志向。在生活中，我们也可以主动选择更好的学习圈子、更安静的工作空间，让自己更容易坚持正确的事。",
        visual_prompt="古风成语故事结尾，学宫晨光，竹简和书案，画面温暖明亮。",
        first_frame_prompt="",
        motion_prompt="镜头慢慢拉远，留下温暖安静的学习氛围。",
        camera_prompt="slow pull back",
        negative_prompt="logo，水印，现代建筑",
    )
    return Storyboard(
        title="孟母三迁",
        source_summary=base.source_summary,
        style_preset=base.style_preset,
        visual_style=base.visual_style,
        aspect_ratio=base.aspect_ratio,
        language=base.language,
        shots=[intro, *story_shots, outro],
    )


def prepare_mengmu_phase2_project(
    base_dir: Path,
    output_dir: Path,
    *,
    wan_width: int = 480,
    wan_height: int = 832,
    wan_fps: int = 16,
    wan_frames: int = 81,
    wan_steps: int = 20,
) -> Storyboard:
    script_dir = output_dir / "script"
    image_dir = output_dir / "images"
    clip_dir = output_dir / "wan22_clips"
    for directory in [script_dir, image_dir, clip_dir, output_dir / "videos", output_dir / "audio", output_dir / "final"]:
        directory.mkdir(parents=True, exist_ok=True)

    base_storyboard_path = base_dir / "script" / "storyboard.json"
    base_storyboard = Storyboard.model_validate(json.loads(base_storyboard_path.read_text(encoding="utf-8")))
    storyboard = build_mengmu_packaged_storyboard(base_storyboard)
    packaged_path = script_dir / "packaged_storyboard.json"
    packaged_path.write_text(json.dumps(storyboard.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")

    for shot_id in STORY_SHOT_IDS:
        src = base_dir / "images" / f"{shot_id}_first_frame.png"
        dst = image_dir / f"{shot_id}_first_frame.png"
        if not dst.exists() or dst.stat().st_size == 0:
            shutil.copyfile(src, dst)

    tasks = []
    for shot in storyboard.shots:
        if shot.shot_id not in STORY_SHOT_IDS:
            continue
        tasks.append(
            {
                "shot_id": shot.shot_id,
                "title": shot.title,
                "input_image": str((image_dir / f"{shot.shot_id}_first_frame.png").resolve()),
                "output_video": str((clip_dir / f"{shot.shot_id}.mp4").resolve()),
                "prompt": _wan_prompt(storyboard, shot),
                "negative_prompt": shot.negative_prompt,
                "width": wan_width,
                "height": wan_height,
                "fps": wan_fps,
                "num_frames": wan_frames,
                "num_inference_steps": wan_steps,
                "guidance_scale": 4.5,
                "seed": 4200 + int(shot.shot_id[-3:]),
            }
        )
    task_payload: dict[str, Any] = {
        "model_id": "Wan-AI/Wan2.2-TI2V-5B-Diffusers",
        "created_for": "mengmu_sanqian_phase2",
        "tasks": tasks,
    }
    (script_dir / "wan22_tasks.json").write_text(json.dumps(task_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return storyboard


def assemble_mengmu_phase2_project(
    output_dir: Path,
    *,
    allow_fallback: bool = True,
    width: int = 720,
    height: int = 1280,
    fps: int = 24,
) -> ProjectManifest:
    script_dir = output_dir / "script"
    image_dir = output_dir / "images"
    clip_dir = output_dir / "wan22_clips"
    video_dir = output_dir / "videos"
    audio_dir = output_dir / "audio"
    final_dir = output_dir / "final"
    for directory in [video_dir, audio_dir, final_dir]:
        directory.mkdir(parents=True, exist_ok=True)

    storyboard_path = script_dir / "packaged_storyboard.json"
    storyboard = Storyboard.model_validate(json.loads(storyboard_path.read_text(encoding="utf-8")))

    image_paths = {
        shot_id: image_dir / f"{shot_id}_first_frame.png"
        for shot_id in STORY_SHOT_IDS
        if (image_dir / f"{shot_id}_first_frame.png").exists()
    }
    clip_paths = {
        shot_id: clip_dir / f"{shot_id}.mp4"
        for shot_id in STORY_SHOT_IDS
        if (clip_dir / f"{shot_id}.mp4").exists() and (clip_dir / f"{shot_id}.mp4").stat().st_size > 0
    }
    missing = [shot_id for shot_id in STORY_SHOT_IDS if shot_id not in clip_paths]
    if missing and not allow_fallback:
        raise FileNotFoundError(f"Missing Wan2.2 clips: {missing}")

    total_duration = sum(shot.duration_sec for shot in storyboard.shots)
    audio = AutoTtsProvider().synthesize(storyboard.narration, audio_dir, total_duration)

    silent_path = video_dir / "packaged_silent.mp4"
    video_provider = PackagedStoryVideoProvider(fps=fps, allow_fallback=allow_fallback)
    video_provider.render_project(
        storyboard,
        image_paths=image_paths,
        clip_paths=clip_paths,
        output_path=silent_path,
        width=width,
        height=height,
    )

    final_path = final_dir / "output.mp4"
    mux_provider = MuxProvider()
    mux_ok = mux_provider.mux(silent_path, audio.path, final_path)
    if not final_path.exists():
        shutil.copyfile(silent_path, final_path)

    shot_assets = [
        ShotAsset(
            shot_id=shot_id,
            image_path=str(image_paths.get(shot_id, "")),
            image_provider="reused_aidp_image",
            image_note=f"wan22_clip={clip_paths.get(shot_id, '')}",
        )
        for shot_id in STORY_SHOT_IDS
    ]
    manifest = ProjectManifest(
        project_id=uuid.uuid4().hex,
        title=storyboard.title,
        status="completed" if not missing else "completed_with_fallback",
        output_dir=str(output_dir),
        storyboard_path=str(storyboard_path),
        silent_video_path=str(silent_path),
        audio_path=str(audio.path),
        final_video_path=str(final_path),
        mux_degraded=not mux_ok,
        provider_notes=[
            "phase=wan22_i2v_packaged_story",
            f"wan22_clips_present={sorted(clip_paths)}",
            f"wan22_clips_missing={missing}",
            *video_provider.notes,
            *mux_provider.notes,
        ],
        shot_assets=shot_assets,
        metadata={
            "aspect_ratio": storyboard.aspect_ratio,
            "frame_size": [width, height],
            "fps": fps,
            "total_duration_sec": total_duration,
            "story_shots": list(STORY_SHOT_IDS),
        },
    )
    manifest.write(output_dir / "manifest.json")
    return manifest


def _wan_prompt(storyboard: Storyboard, shot: Shot) -> str:
    parts = [
        storyboard.visual_style,
        shot.visual_prompt,
        shot.motion_prompt,
        shot.camera_prompt,
        "Chinese historical story illustration, cinematic lighting, coherent character identity, gentle natural motion, no text, no watermark.",
    ]
    return " ".join(part.strip() for part in parts if part.strip())

