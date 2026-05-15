# Image Story Video Skill

This repository contains a Codex skill for creating narrated short videos from a title and source text.

The workflow produces:

- AI-generated still images through AIDP
- Chinese narration through Edge TTS
- Chinese subtitles burned into the video
- A final MP4 assembled from static images

## Layout

```text
SKILL.md                         Skill instructions
references/                      Artifact schemas, prompt templates, troubleshooting
agents/                          Optional agent prompt assets
scripts/video_workflow/          Step-by-step workflow scripts
ai_video_poc/                    Python package used by the workflow scripts
```

## Basic Usage

Run commands from the repository root after creating the required project artifacts under `PROJECT/script/`:

```bash
export AIDP_AK="your_aidp_key"

python scripts/video_workflow/generate_images_aidp_wait.py --project PROJECT --quality low --timeout-sec 900 --force
python scripts/video_workflow/generate_tts.py --project PROJECT
python scripts/video_workflow/build_subtitles.py --project PROJECT
python scripts/video_workflow/render_static_video.py --project PROJECT
python scripts/video_workflow/mux.py --project PROJECT
python scripts/video_workflow/probe.py --project PROJECT
python scripts/video_workflow/write_manifest.py --project PROJECT --title "TITLE"
```

The skill expects these files before execution:

```text
PROJECT/script/story_focus.json
PROJECT/script/storyboard.json
PROJECT/script/image_plan.json
```

See `references/artifact_schema.md` and `references/prompt_templates.md` for details.

## Notes

- `generate_images_aidp_wait.py` is AIDP-only and retries instead of falling back to local placeholder images.
- The final output is static-image video with narration and subtitles, not image-to-video generation.
- Do not commit generated `outputs/`, `audio/`, `videos/`, or `final/` directories unless you intentionally want to store rendered media.
