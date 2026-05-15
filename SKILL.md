---
name: image-story-video
description: Use when creating a narrated short video from a title and source text using AI-generated still images, Chinese narration, Chinese subtitles, and a final MP4 assembled from static images. Prefer this workflow over local image-to-video models unless the user explicitly asks for experimental video generation.
---

# Image Story Video

Use this skill to turn a story, idiom, encyclopedia entry, or explanatory text into a short narrated image-story video.

The default output is:

- AI-generated still images
- Chinese narration
- Chinese subtitles burned into the video
- Static image holds, one shot at a time
- A final MP4

Do not use Wan, ComfyUI, FramePack, or any local image-to-video model unless the user explicitly asks for experimental video models.

## Core Rules

- Codex is the agent loop. Do not call the project `agent-run` flow for this skill.
- Scripts are execution tools only. They should not contain story-specific logic.
- Put all content rules in prompts, `SKILL.md`, reference docs, or generated JSON artifacts.
- Never add title-specific Python branches such as `if title == ...`.
- Use API-generated images by default. If image API credentials are missing, stop and configure them; do not create text-card fallback images.
- Subtitles must be derived from narration, not rewritten independently.
- Keep images static during narration. Do not add pan, zoom, shake, or Ken Burns motion.
- Before writing the storyboard, do a story-understanding pass. Identify the emotional thesis, the real conflict beneath the events, what the story is not about, and any critical wording corrections. Use that understanding to drive narration instead of merely summarizing chronology.
- Preserve the user's intended meaning for names, schools, companies, relationships, and psychological terms. If a likely typo changes the story meaning and cannot be safely inferred, ask before generating media.
- Narration should foreground emotional color and point of view: irony, shame, ambition, collapse, relief, emptiness, or tenderness when they are central to the source. Avoid generic inspirational-summary language unless the user asks for it.
- Future nested tools are allowed behind stable script interfaces, but do not recursively call Codex from scripts without explicit user approval. If a future sub-agent is introduced, use `max_agent_depth = 1` by default.

## Workflow

1. Collect `title`, `source_text` or `source_file`, output directory, optional shot count, style, aspect ratio, and target duration.
2. Create `PROJECT/script/story_focus.json` to lock the story interpretation before drafting narration.
3. Create `storyboard.json` and `image_plan.json` under `PROJECT/script/`, using `story_focus.json` as the narrative source of truth.
4. Generate still images from `image_plan.json`.
5. Generate one TTS audio file per shot and concatenate narration.
6. Build subtitle plan and SRT from the measured narration durations.
7. Render a silent static-image video with burned-in subtitles.
8. Mux narration audio into the video.
9. Probe the final MP4 and write `manifest.json`.
10. Inspect the manifest and media probe before reporting completion.

Read `references/artifact_schema.md` when creating or validating JSON artifacts. Read `references/prompt_templates.md` when drafting the planning prompt. Read `references/troubleshooting.md` when a script or provider fails.

## Required Artifacts

Create these files before running execution scripts:

```text
PROJECT/script/story_focus.json
PROJECT/script/storyboard.json
PROJECT/script/image_plan.json
```

Recommended project layout:

```text
PROJECT/
  script/
    request.json
    story_focus.json
    storyboard.json
    image_plan.json
  images/
  audio/
  subtitles/
  videos/
  final/
  manifest.json
```

Use project-relative paths inside artifacts whenever possible, for example `images/s001_first_frame.png`.

## Script Commands

Run scripts from the repository root.

Set an AIDP key in the environment when image generation is needed:

```bash
export AIDP_AK="your_aidp_key"
```

Generate images:

```bash
python scripts/video_workflow/generate_images.py --project PROJECT
```

Generate TTS and measured timing:

```bash
python scripts/video_workflow/generate_tts.py --project PROJECT
```

Build subtitles:

```bash
python scripts/video_workflow/build_subtitles.py --project PROJECT
```

Render silent static video:

```bash
python scripts/video_workflow/render_static_video.py --project PROJECT
```

Mux final MP4:

```bash
python scripts/video_workflow/mux.py --project PROJECT
```

Probe final MP4:

```bash
python scripts/video_workflow/probe.py --project PROJECT
```

Write manifest:

```bash
python scripts/video_workflow/write_manifest.py --project PROJECT --title "TITLE"
```

Each script prints a JSON summary and writes a summary artifact. If a script fails, inspect the summary and input JSON, fix the artifact or environment, then rerun only the failed step.

## Quality Checks

Before reporting completion, verify:

- `final/output.mp4` exists and has nonzero size.
- `script/probe.json` says OpenCV can open the video.
- The probe detects an audio stream.
- The subtitle plan uses text copied from shot narration.
- Each image prompt matches its narration and keeps recurring characters visually consistent.
- `manifest.json` has no severe warnings.
