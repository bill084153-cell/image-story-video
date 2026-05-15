# Artifact Schema

Use UTF-8 JSON. Prefer project-relative paths.

## story_focus.json

Create this before `storyboard.json`. It is a compact interpretation artifact, not a script input.

```json
{
  "title": "30岁百万年薪大厂员工觉得人生要完蛋了",
  "surface_plot": "土木转码、名校硬件、软件求职、大厂履历、亲密关系和存在主义危机。",
  "emotional_thesis": "他不是没有成功，而是成功以后发现外部评价系统无法回答自己为什么活着。",
  "real_conflict": "过去依靠学历、公司、薪水、恋人评价证明自我价值；这些评价失效后，他必须面对空洞的自我。",
  "not_about": [
    "普通逆袭励志",
    "单纯大厂焦虑",
    "恋爱八卦复盘"
  ],
  "point_of_view": "贴近主人公内心，允许尖锐、自嘲、荒诞和痛感。",
  "must_preserve": [
    "西电硬件，不是西点硬件",
    "百度和腾讯是履历节点，不要画真实logo",
    "回避亲密、恐婚、全能自恋、爱无能是自我觉察，不是诊断标签"
  ],
  "tone": "克制但锋利，带黑色幽默和精神崩塌后的清醒。",
  "narration_guidance": "用事件服务心理转折；每个镜头都要推进外部成功与内部空洞的反差。"
}
```

Recommended fields:

- `surface_plot`: events in plain chronological order
- `emotional_thesis`: the one-sentence emotional point of the video
- `real_conflict`: the deeper conflict under the facts
- `not_about`: traps to avoid, such as generic success-story framing
- `point_of_view`: whose emotional reality the narration follows
- `must_preserve`: corrections, proper nouns, sensitive framing, and non-negotiable facts
- `tone`: emotional color and register
- `narration_guidance`: how to turn the focus into spoken narration

Use this artifact to judge whether `storyboard.json` is merely chronological or actually expresses the intended meaning.

## storyboard.json

```json
{
  "title": "三顾茅庐",
  "theme": "历史典故讲解",
  "style": "国风历史讲解",
  "aspect_ratio": "9:16",
  "total_shots": 4,
  "shots": [
    {
      "shot_id": "s001",
      "title": "听闻卧龙",
      "narration": "东汉末年，刘备听闻隆中有位诸葛亮，才华卓绝，人称卧龙，便下定决心亲自前去拜访。",
      "duration_sec": 8.0,
      "visual_summary": "刘备带着关羽张飞启程前往隆中。",
      "audio_path": "audio/shots/s001.mp3"
    }
  ]
}
```

Required shot fields:

- `shot_id`: stable ID such as `s001`
- `title`: short scene label
- `narration`: final spoken narration in Chinese
- `duration_sec`: initial estimate; TTS will overwrite it with measured duration

Optional shot fields are allowed when useful, but scripts only require the fields above.

## image_plan.json

```json
{
  "title": "三顾茅庐",
  "style": "国风历史讲解",
  "shots": [
    {
      "shot_id": "s001",
      "title": "听闻卧龙",
      "narration": "东汉末年，刘备听闻隆中有位诸葛亮，才华卓绝，人称卧龙，便下定决心亲自前去拜访。",
      "output_path": "images/s001_first_frame.png",
      "size": "1024x1536",
      "quality": "low",
      "prompt": "竖版国风历史插画，东汉末年山野古道，刘备居中偏前，关羽张飞随行，远处青山竹林，庄重期待，人物完整，细节清晰。",
      "negative_prompt": "现代元素，现代建筑，文字，字幕，水印，logo，低清晰度，模糊，畸形肢体"
    }
  ]
}
```

Required image shot fields:

- `shot_id`
- one of `prompt`, `first_frame_prompt`, `image_prompt`, or `visual_prompt`

Recommended fields:

- `output_path`: project-relative image output path
- `size`: default `1024x1536`
- `quality`: default `low`
- `negative_prompt`: text, logos, watermarks, modern objects, low quality

## Generated Artifacts

The scripts create or update:

```text
PROJECT/script/image_summary.json
PROJECT/script/storyboard_timed.json
PROJECT/audio/tts_summary.json
PROJECT/audio/narration.mp3
PROJECT/subtitles/subtitle_plan.json
PROJECT/subtitles/storyboard.srt
PROJECT/videos/storyboard_silent.mp4
PROJECT/videos/render_summary.json
PROJECT/final/output.mp4
PROJECT/final/mux_summary.json
PROJECT/script/probe.json
PROJECT/manifest.json
```

`storyboard_timed.json` is the storyboard after measured TTS durations and `audio_path` fields are inserted.

`subtitle_plan.json` contains per-shot relative subtitle times. SRT contains global absolute subtitle times.
