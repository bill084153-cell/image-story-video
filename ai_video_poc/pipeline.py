from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from .audio_plan import synthesize_shot_audio
from .models import ProjectManifest, ShotAsset, Storyboard
from .phase3_consistency import (
    apply_storyboard_v2_prompts,
    build_facts_document,
    build_image_plan,
    build_qa_report,
    build_storyboard_v2,
    build_visual_bible,
)
from .providers import AutoImageProvider, AutoTextProvider, AutoTtsProvider, MuxProvider
from .render import KenBurnsVideoProvider, size_for_aspect
from .subtitles import build_subtitle_plan, units_by_shot, write_srt


@dataclass
class PipelineConfig:
    title: str
    source_text: str
    output_dir: Path
    shots: int = 3
    aspect_ratio: str = "9:16"
    style_preset: str = "cinematic_historical_illustration"
    image_quality: str = "low"
    resume: bool = False
    consistency_v2: bool = False
    shot_tts: bool = False
    subtitle_max_chars: int = 18
    require_image_api: bool = False


class AiVideoPocPipeline:
    def __init__(self):
        self.text_provider = AutoTextProvider()
        self.image_provider = AutoImageProvider()
        self.tts_provider = AutoTtsProvider()
        self.video_provider = KenBurnsVideoProvider()
        self.mux_provider = MuxProvider()

    def run(self, config: PipelineConfig) -> ProjectManifest:
        output_dir = config.output_dir
        script_dir = output_dir / "script"
        image_dir = output_dir / "images"
        video_dir = output_dir / "videos"
        audio_dir = output_dir / "audio"
        final_dir = output_dir / "final"
        subtitles_dir = output_dir / "subtitles"
        for directory in [script_dir, image_dir, video_dir, audio_dir, final_dir, subtitles_dir]:
            if directory.exists() and not config.resume:
                shutil.rmtree(directory)
            directory.mkdir(parents=True, exist_ok=True)

        storyboard_path = script_dir / "storyboard.json"
        if config.resume and storyboard_path.exists():
            storyboard = Storyboard.model_validate(json.loads(storyboard_path.read_text(encoding="utf-8")))
            self.text_provider.notes.append("text_provider=existing_storyboard")
        else:
            storyboard = self.text_provider.generate(
                title=config.title,
                source_text=config.source_text,
                shots=config.shots,
                aspect_ratio=config.aspect_ratio,
                style_preset=config.style_preset,
            )
            storyboard = _normalize_storyboard(storyboard, config.shots, config.aspect_ratio)
            storyboard_path.write_text(json.dumps(storyboard.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")

        phase3_artifacts = {}
        subtitle_plan = None
        phase3_base_storyboard = storyboard.model_copy(deep=True)
        if config.consistency_v2:
            facts = build_facts_document(phase3_base_storyboard, config.source_text)
            visual_bible = build_visual_bible(phase3_base_storyboard, facts)
            subtitle_plan = build_subtitle_plan(phase3_base_storyboard, max_chars=config.subtitle_max_chars)
            storyboard_v2 = build_storyboard_v2(phase3_base_storyboard, facts, visual_bible, subtitle_plan)
            storyboard = apply_storyboard_v2_prompts(storyboard, storyboard_v2)
            storyboard_path.write_text(json.dumps(storyboard.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
            image_plan = build_image_plan(storyboard_v2, image_dir, visual_bible)
            qa_report = build_qa_report(storyboard, facts, visual_bible, storyboard_v2, subtitle_plan)
            facts.write(script_dir / "facts.json")
            visual_bible.write(script_dir / "visual_bible.json")
            storyboard_v2.write(script_dir / "storyboard_v2.json")
            image_plan.write(script_dir / "image_plan.json")
            subtitle_plan.write(subtitles_dir / "subtitle_plan.json")
            write_srt(subtitle_plan, subtitles_dir / "storyboard.srt")
            qa_report.write(script_dir / "qa_report.json")
            self.text_provider.notes.append("phase3_consistency=enabled")
            phase3_artifacts = {
                "facts_path": str(script_dir / "facts.json"),
                "visual_bible_path": str(script_dir / "visual_bible.json"),
                "storyboard_v2_path": str(script_dir / "storyboard_v2.json"),
                "image_plan_path": str(script_dir / "image_plan.json"),
                "subtitle_plan_path": str(subtitles_dir / "subtitle_plan.json"),
                "srt_path": str(subtitles_dir / "storyboard.srt"),
                "qa_report_path": str(script_dir / "qa_report.json"),
                "qa_status": qa_report.status,
            }

        width, height, image_size = size_for_aspect(storyboard.aspect_ratio)
        image_paths: dict[str, Path] = {}
        shot_assets: list[ShotAsset] = []
        for shot in storyboard.shots:
            image_path = image_dir / f"{shot.shot_id}_first_frame.png"
            if config.resume and image_path.exists() and image_path.stat().st_size > 0:
                result_path = image_path
                image_provider = "existing_image"
                image_note = "reused from previous run"
                self.image_provider.notes.append(f"{shot.shot_id}: image_provider=existing_image")
            else:
                result = self.image_provider.generate(shot, image_path, size=image_size, quality=config.image_quality)
                result_path = result.path
                image_provider = result.provider
                image_note = result.note
                if config.require_image_api and image_provider != "aidp_image":
                    raise RuntimeError(f"{shot.shot_id} required AIDP image API, got {image_provider}: {image_note}")
            image_paths[shot.shot_id] = result_path
            shot_assets.append(
                ShotAsset(
                    shot_id=shot.shot_id,
                    image_path=str(result_path),
                    image_provider=image_provider,
                    image_note=image_note,
                )
            )

        total_duration = sum(shot.duration_sec for shot in storyboard.shots)
        if config.consistency_v2 and config.shot_tts:
            audio = synthesize_shot_audio(storyboard, self.tts_provider, audio_dir)
            total_duration = sum(shot.duration_sec for shot in storyboard.shots)
            phase3_base_storyboard = phase3_base_storyboard.model_copy(deep=True)
            duration_by_id = {shot.shot_id: shot.duration_sec for shot in storyboard.shots}
            for shot in phase3_base_storyboard.shots:
                shot.duration_sec = duration_by_id.get(shot.shot_id, shot.duration_sec)
            subtitle_plan = build_subtitle_plan(phase3_base_storyboard, max_chars=config.subtitle_max_chars)
            storyboard_v2 = build_storyboard_v2(phase3_base_storyboard, facts, visual_bible, subtitle_plan)
            image_plan = build_image_plan(storyboard_v2, image_dir, visual_bible)
            qa_report = build_qa_report(phase3_base_storyboard, facts, visual_bible, storyboard_v2, subtitle_plan)
            storyboard_path.write_text(json.dumps(storyboard.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
            storyboard_v2.write(script_dir / "storyboard_v2.json")
            image_plan.write(script_dir / "image_plan.json")
            qa_report.write(script_dir / "qa_report.json")
            subtitle_plan.write(subtitles_dir / "subtitle_plan.json")
            write_srt(subtitle_plan, subtitles_dir / "storyboard.srt")
            if phase3_artifacts:
                phase3_artifacts["shot_tts"] = True
                phase3_artifacts["total_duration_after_tts_sec"] = round(total_duration, 3)
                phase3_artifacts["qa_status"] = qa_report.status
        else:
            audio = self.tts_provider.synthesize(storyboard.narration, audio_dir, total_duration)

        silent_video_path = video_dir / "storyboard_silent.mp4"
        self.video_provider.render_project(
            storyboard,
            image_paths,
            silent_video_path,
            width=width,
            height=height,
            subtitle_units=units_by_shot(subtitle_plan) if subtitle_plan else None,
        )

        final_video_path = final_dir / "output.mp4"
        mux_ok = self.mux_provider.mux(silent_video_path, audio.path, final_video_path)
        if not final_video_path.exists():
            shutil.copyfile(silent_video_path, final_video_path)

        manifest = ProjectManifest(
            project_id=uuid.uuid4().hex,
            title=storyboard.title,
            status="completed",
            output_dir=str(output_dir),
            storyboard_path=str(storyboard_path),
            silent_video_path=str(silent_video_path),
            audio_path=str(audio.path),
            final_video_path=str(final_video_path),
            mux_degraded=not mux_ok,
            provider_notes=[
                *self.text_provider.notes,
                *self.image_provider.notes,
                *self.tts_provider.notes,
                *self.video_provider.notes,
                *self.mux_provider.notes,
            ],
            shot_assets=shot_assets,
            metadata={
                "aspect_ratio": storyboard.aspect_ratio,
                "frame_size": [width, height],
                "requested_shots": config.shots,
                "actual_shots": len(storyboard.shots),
                "total_duration_sec": total_duration,
                "consistency_v2": config.consistency_v2,
                **phase3_artifacts,
            },
        )
        manifest.write(output_dir / "manifest.json")
        return manifest


def load_source_text(path: Path | None, text: str | None) -> str:
    if text:
        return text
    if path:
        return path.read_text(encoding="utf-8")
    raise ValueError("Either --source or --text is required")


def _normalize_storyboard(storyboard: Storyboard, shots: int, aspect_ratio: str) -> Storyboard:
    selected = storyboard.shots[:shots]
    for idx, shot in enumerate(selected, start=1):
        shot.shot_id = f"s{idx:03d}"
        estimated = max(5.0, min(9.0, len(shot.narration.strip()) / 4.3 + 1.0))
        shot.duration_sec = max(shot.duration_sec, estimated)
    storyboard.shots = selected
    storyboard.aspect_ratio = aspect_ratio
    return storyboard


def manifest_summary(manifest: ProjectManifest) -> str:
    return json.dumps(
        {
            "status": manifest.status,
            "title": manifest.title,
            "final_video_path": manifest.final_video_path,
            "audio_path": manifest.audio_path,
            "mux_degraded": manifest.mux_degraded,
            "provider_notes": manifest.provider_notes,
        },
        ensure_ascii=False,
        indent=2,
    )
