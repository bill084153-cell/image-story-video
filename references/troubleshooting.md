# Troubleshooting

## Image API Credentials

`generate_images.py` uses `AidpImageProvider`.

Set one of:

```bash
export AIDP_AK="your_aidp_key"
```

If credentials are missing, stop and configure them. Do not generate text-card fallback images for this workflow.

## Image Prompt Quality

If generated images are inconsistent:

- Strengthen character anchors in `image_plan.json`.
- Repeat costume, age, role, and face/hair descriptors for recurring characters.
- Keep each prompt focused on one scene.
- Avoid asking the image model to render written Chinese text.
- Regenerate only the affected shot with `--force` after editing the prompt.

Example:

```bash
python scripts/video_workflow/generate_images.py --project PROJECT --force
```

## TTS and Subtitle Timing

`generate_tts.py` writes measured durations to `script/storyboard_timed.json`.

Always run subtitles from the timed storyboard:

```bash
python scripts/video_workflow/build_subtitles.py --project PROJECT --storyboard script/storyboard_timed.json
```

If narration and subtitles feel mismatched:

- Check `storyboard_timed.json` for measured `duration_sec`.
- Confirm `subtitle_plan.json` text is copied from narration.
- Rerun `build_subtitles.py`; do not hand-edit subtitle timing unless necessary.

## Static Video Rendering

The renderer uses still images only. No pan, zoom, shake, or Ken Burns motion should be added.

If rendering fails with missing images:

- Open `script/image_plan.json`.
- Confirm `image_path` or `output_path` exists.
- Prefer project-relative paths such as `images/s001_first_frame.png`.

## Final MP4 Has No Audio

Run:

```bash
python scripts/video_workflow/probe.py --project PROJECT
```

Then inspect `script/probe.json`.

If `has_audio` is false:

- Check `audio/narration.mp3` exists and is nonzero.
- Check `final/mux_summary.json` for `mux_degraded`.
- Ensure `ffmpeg` or `imageio-ffmpeg` is available.
- Rerun `mux.py` after fixing audio or ffmpeg.

## Reuse With A New Topic

For a new title and source text, create a new project directory and new JSON artifacts. Do not edit Python scripts for story content.
