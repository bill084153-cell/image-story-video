from __future__ import annotations

import argparse
from pathlib import Path

from .agent_loop import AgentRunConfig, run_agent_pipeline
from .pipeline import AiVideoPocPipeline, PipelineConfig, load_source_text, manifest_summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-video-poc",
        description="Legacy POC CLI. Phase 5 mainline is the image-story-video Codex Skill.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="Run the legacy end-to-end POC pipeline")
    run.add_argument("--title", required=True, help="Project title")
    run.add_argument("--source", type=Path, help="Source text file")
    run.add_argument("--text", help="Source text literal")
    run.add_argument("--out", type=Path, required=True, help="Output directory")
    run.add_argument("--shots", type=int, default=3, help="Number of storyboard shots")
    run.add_argument("--aspect-ratio", default="9:16", choices=["9:16", "16:9", "1:1"], help="Output aspect ratio")
    run.add_argument("--style-preset", default="cinematic_historical_illustration", help="Visual style preset")
    run.add_argument("--image-quality", default="low", choices=["low", "medium", "high", "auto"], help="AIDP image quality")
    run.add_argument("--resume", action="store_true", help="Reuse existing storyboard/images in the output directory")
    run.add_argument("--consistency-v2", action="store_true", help="Write phase-3 consistency artifacts and use enriched image prompts")
    run.add_argument("--shot-tts", action="store_true", help="With --consistency-v2, synthesize TTS per shot and align subtitle durations")
    run.add_argument("--subtitle-max-chars", type=int, default=18, help="Maximum characters per subtitle unit in consistency mode")
    run.add_argument("--require-image-api", action="store_true", help="Fail instead of using local image fallback when AIDP image API is unavailable")
    run.set_defaults(func=run_pipeline)

    agent = subparsers.add_parser("agent-run", help="Experimental phase-4 agent loop; prefer the phase-5 Skill workflow")
    agent.add_argument("--title", required=True, help="Project title")
    agent.add_argument("--source", type=Path, help="Source text file")
    agent.add_argument("--text", help="Source text literal")
    agent.add_argument("--out", type=Path, required=True, help="Output directory")
    agent.add_argument("--shots", type=int, default=4, help="Target number of storyboard shots")
    agent.add_argument("--aspect-ratio", default="9:16", choices=["9:16"], help="Output aspect ratio")
    agent.add_argument("--style", default="国风历史讲解", help="High-level visual/content style for the model")
    agent.add_argument("--image-quality", default="low", choices=["low", "medium", "high", "auto"], help="AIDP image quality")
    agent.add_argument("--allow-image-fallback", action="store_true", help="Allow non-AIDP image fallback if a future tool implementation provides one")
    agent.add_argument("--max-iterations", type=int, default=80, help="Maximum agent loop iterations")
    agent.set_defaults(func=run_agent)
    return parser


def run_pipeline(args: argparse.Namespace) -> int:
    source_text = load_source_text(args.source, args.text)
    pipeline = AiVideoPocPipeline()
    manifest = pipeline.run(
        PipelineConfig(
            title=args.title,
            source_text=source_text,
            output_dir=args.out,
            shots=args.shots,
            aspect_ratio=args.aspect_ratio,
            style_preset=args.style_preset,
            image_quality=args.image_quality,
            resume=args.resume,
            consistency_v2=args.consistency_v2,
            shot_tts=args.shot_tts,
            subtitle_max_chars=args.subtitle_max_chars,
            require_image_api=args.require_image_api,
        )
    )
    print(manifest_summary(manifest))
    return 0


def run_agent(args: argparse.Namespace) -> int:
    source_text = load_source_text(args.source, args.text)
    print(
        run_agent_pipeline(
            AgentRunConfig(
                title=args.title,
                source_text=source_text,
                output_dir=args.out,
                shots=args.shots,
                aspect_ratio=args.aspect_ratio,
                style=args.style,
                image_quality=args.image_quality,
                require_image_api=not args.allow_image_fallback,
                max_iterations=args.max_iterations,
            )
        )
    )
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
