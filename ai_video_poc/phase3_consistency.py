from __future__ import annotations

"""Archived phase-3 consistency helpers.

The phase-5 mainline uses the project-local image-story-video Codex Skill and
standalone scripts under scripts/video_workflow/.
"""

import re
from pathlib import Path

from .consistency_models import (
    CharacterBibleEntry,
    FactCharacter,
    FactsDocument,
    ImagePlan,
    ImagePlanShot,
    QaIssue,
    QaReport,
    QaShotReport,
    SceneBibleEntry,
    StoryboardV2,
    StoryboardV2Shot,
    StyleBible,
    VisualBible,
)
from .models import Shot, Storyboard
from .subtitles import SubtitlePlan


def build_facts_document(storyboard: Storyboard, source_text: str) -> FactsDocument:
    if "孟母三迁" in storyboard.title or "孟母三迁" in source_text:
        return FactsDocument(
            title="孟母三迁",
            summary="孟母为了给孟子选择更好的成长环境，先后离开墓地旁和集市旁，最终定居学宫附近。",
            must_keep=[
                "孟子幼年先住在墓地附近，模仿丧葬礼仪。",
                "搬到集市附近后，孟子模仿商贩叫卖和讨价还价。",
                "最终迁到学宫附近，孟子模仿读书礼仪，孟母认为环境适合孩子成长。",
                "故事强调成长环境会影响习惯和志向。",
            ],
            event_order=["墓地旁", "集市旁", "学宫旁"],
            characters=[
                FactCharacter(
                    id="mengzi_child",
                    name="幼年孟子",
                    role="主角",
                    facts=["孟子年幼", "会模仿周围人的行为", "最终受到学宫环境影响"],
                ),
                FactCharacter(
                    id="mother_meng",
                    name="孟母",
                    role="母亲",
                    facts=["观察孩子受环境影响", "三次迁居", "重视教育环境"],
                ),
            ],
            lesson="环境会影响人的习惯与志向，主动选择好的学习和生活环境很重要。",
        )

    return FactsDocument(
        title=storyboard.title,
        summary=storyboard.source_summary,
        must_keep=[shot.narration for shot in storyboard.shots],
        event_order=[shot.title for shot in storyboard.shots],
        characters=[],
        lesson=_guess_lesson(storyboard),
    )


def build_visual_bible(storyboard: Storyboard, facts: FactsDocument) -> VisualBible:
    negative = _merge_negative_prompts(shot.negative_prompt for shot in storyboard.shots)
    if "孟母三迁" in storyboard.title:
        return VisualBible(
            style_bible=StyleBible(
                style=storyboard.visual_style,
                palette="前段冷灰肃穆，中段暖色市井，结尾明亮温和，整体保持国风历史绘本与电影感构图。",
                camera="竖版 9:16，中景为主，主体清晰，避免复杂剪辑和夸张运动。",
                negative_prompt=negative
                or "现代建筑，现代服饰，文字，logo，水印，夸张表情，低清晰度，手部畸形。",
            ),
            character_bible=[
                CharacterBibleEntry(
                    id="mengzi_child",
                    name="幼年孟子",
                    appearance="六七岁男孩，圆脸，束发，神情好奇认真。",
                    costume="浅褐色战国布衣，布鞋，衣着朴素。",
                    consistency_anchor="same young Chinese boy, round face, tied hair, simple light brown Warring States robe",
                ),
                CharacterBibleEntry(
                    id="mother_meng",
                    name="孟母",
                    appearance="三十岁左右古代母亲，面容端庄克制，神情从忧心转为欣慰。",
                    costume="素雅深色战国长袍，发髻整齐。",
                    consistency_anchor="same dignified Chinese mother, neat hair bun, plain dark ancient robe",
                ),
            ],
            scene_bible=[
                SceneBibleEntry(
                    id="graveyard",
                    name="墓地旁",
                    description="邹地郊外墓地附近，低矮茅屋、土丘墓冢、松柏、清晨冷灰光。",
                    consistency_anchor="ancient rural graveyard, low hut, tomb mounds, pine trees, cool morning mist",
                ),
                SceneBibleEntry(
                    id="market",
                    name="集市旁",
                    description="战国市井，粮布摊、竹篓、木架、行人，午后暖色日光。",
                    consistency_anchor="ancient Chinese market, cloth stall, bamboo baskets, wooden stands, warm daylight",
                ),
                SceneBibleEntry(
                    id="school",
                    name="学宫旁",
                    description="古代学宫外，木门、院墙、竹简、书案、学子，柔和金色光线。",
                    consistency_anchor="ancient academy gate, wooden door, bamboo slips, students, warm golden light",
                ),
            ],
        )

    return VisualBible(
        style_bible=StyleBible(
            style=storyboard.visual_style,
            palette="整体色彩和画风跨镜头保持一致。",
            camera="竖版叙事构图，中景为主，主体清晰。",
            negative_prompt=negative or "文字，logo，水印，现代无关元素，低清晰度。",
        ),
        character_bible=[_generic_character(facts)],
        scene_bible=[
            SceneBibleEntry(
                id=f"scene_{idx:03d}",
                name=shot.title,
                description=shot.visual_prompt,
                consistency_anchor=shot.title,
            )
            for idx, shot in enumerate(storyboard.shots, start=1)
        ],
    )


def build_storyboard_v2(
    storyboard: Storyboard,
    facts: FactsDocument,
    visual_bible: VisualBible,
    subtitle_plan: SubtitlePlan,
) -> StoryboardV2:
    subtitle_map = {shot.shot_id: shot.units for shot in subtitle_plan.shots}
    shots: list[StoryboardV2Shot] = []
    for idx, shot in enumerate(storyboard.shots, start=1):
        character_ids = _characters_for_shot(shot, visual_bible)
        scene_id = _scene_for_shot(shot, visual_bible, idx)
        prompt = compose_image_prompt(shot, visual_bible, character_ids, scene_id)
        negative_prompt = _combined_negative(visual_bible.style_bible.negative_prompt, shot.negative_prompt)
        shots.append(
            StoryboardV2Shot(
                shot_id=shot.shot_id,
                beat_id=f"b{idx:03d}",
                title=shot.title,
                duration_sec=round(shot.duration_sec, 3),
                narration=shot.narration,
                subtitle_units=subtitle_map.get(shot.shot_id, []),
                characters=character_ids,
                scene_id=scene_id,
                image_prompt=prompt,
                negative_prompt=negative_prompt,
                qa_requirements=_qa_requirements(facts, shot, scene_id),
            )
        )
    return StoryboardV2(title=storyboard.title, narration_full=storyboard.narration, shots=shots)


def apply_storyboard_v2_prompts(storyboard: Storyboard, storyboard_v2: StoryboardV2) -> Storyboard:
    prompt_by_id = {shot.shot_id: shot for shot in storyboard_v2.shots}
    for shot in storyboard.shots:
        enriched = prompt_by_id.get(shot.shot_id)
        if not enriched:
            continue
        shot.first_frame_prompt = enriched.image_prompt
        shot.negative_prompt = enriched.negative_prompt
    return storyboard


def build_image_plan(storyboard_v2: StoryboardV2, image_dir: Path, visual_bible: VisualBible) -> ImagePlan:
    anchors = {
        character.id: character.consistency_anchor
        for character in visual_bible.character_bible
    }
    scene_anchors = {
        scene.id: scene.consistency_anchor
        for scene in visual_bible.scene_bible
    }
    shots: list[ImagePlanShot] = []
    for shot in storyboard_v2.shots:
        consistency_anchors = [anchors[item] for item in shot.characters if item in anchors]
        if shot.scene_id in scene_anchors:
            consistency_anchors.append(scene_anchors[shot.scene_id])
        shots.append(
            ImagePlanShot(
                shot_id=shot.shot_id,
                image_path=str(image_dir / f"{shot.shot_id}_first_frame.png"),
                prompt=shot.image_prompt,
                negative_prompt=shot.negative_prompt,
                consistency_anchors=consistency_anchors,
            )
        )
    return ImagePlan(shots=shots)


def build_qa_report(
    storyboard: Storyboard,
    facts: FactsDocument,
    visual_bible: VisualBible,
    storyboard_v2: StoryboardV2,
    subtitle_plan: SubtitlePlan,
) -> QaReport:
    subtitle_map = {shot.shot_id: shot for shot in subtitle_plan.shots}
    v2_map = {shot.shot_id: shot for shot in storyboard_v2.shots}
    reports: list[QaShotReport] = []
    for shot in storyboard.shots:
        issues: list[QaIssue] = []
        subtitle = subtitle_map.get(shot.shot_id)
        enriched = v2_map.get(shot.shot_id)
        if not subtitle:
            issues.append(QaIssue(severity="fail", field="subtitle_units", message="缺少字幕计划。"))
        else:
            joined = "".join(unit.text for unit in subtitle.units)
            if _normalize_text(joined) != _normalize_text(shot.narration):
                issues.append(QaIssue(severity="fail", field="subtitle_units", message="字幕文本与旁白不一致。"))
            if any(len(unit.text) > 22 for unit in subtitle.units):
                issues.append(QaIssue(severity="warn", field="subtitle_units", message="存在超过 22 字的字幕单元。"))
        if not enriched:
            issues.append(QaIssue(severity="fail", field="storyboard_v2", message="缺少增强分镜。"))
        else:
            for character_id in enriched.characters:
                character = _find_character(visual_bible, character_id)
                if character and character.consistency_anchor not in enriched.image_prompt:
                    issues.append(QaIssue(severity="warn", field="image_prompt", message=f"缺少角色锚点：{character_id}"))
            scene = _find_scene(visual_bible, enriched.scene_id)
            if scene and scene.consistency_anchor and scene.consistency_anchor not in enriched.image_prompt:
                issues.append(QaIssue(severity="warn", field="image_prompt", message=f"缺少场景锚点：{enriched.scene_id}"))
        if facts.event_order:
            expected_idx = min(len(facts.event_order) - 1, int(re.sub(r"\D", "", shot.shot_id) or "1") - 1)
            expected = facts.event_order[expected_idx]
            if expected and expected not in shot.title and expected not in shot.narration and expected not in shot.visual_prompt:
                issues.append(QaIssue(severity="warn", field="facts", message=f"镜头可能未覆盖事件顺序：{expected}"))
        status = "fail" if any(issue.severity == "fail" for issue in issues) else "warn" if issues else "pass"
        reports.append(QaShotReport(shot_id=shot.shot_id, status=status, issues=issues))
    overall = "fail" if any(report.status == "fail" for report in reports) else "warn" if any(report.status == "warn" for report in reports) else "pass"
    return QaReport(
        status=overall,
        shots=reports,
        notes=["deterministic_consistency_checks", "llm_fact_check_not_enabled"],
    )


def compose_image_prompt(shot: Shot, visual_bible: VisualBible, character_ids: list[str], scene_id: str) -> str:
    character_parts = []
    for character_id in character_ids:
        character = _find_character(visual_bible, character_id)
        if not character:
            continue
        character_parts.append(
            f"{character.name}：{character.appearance}，{character.costume}，一致性锚点：{character.consistency_anchor}"
        )
    scene = _find_scene(visual_bible, scene_id)
    scene_part = ""
    if scene:
        scene_part = f"场景：{scene.description}，场景锚点：{scene.consistency_anchor}"
    parts = [
        "竖版 9:16 叙事插画首帧。",
        f"全局风格：{visual_bible.style_bible.style}",
        f"色彩与摄影：{visual_bible.style_bible.palette} {visual_bible.style_bible.camera}",
        "人物：" + "；".join(character_parts) if character_parts else "",
        scene_part,
        f"本镜头内容：{shot.visual_prompt}",
        f"构图要求：主体清晰，人物脸部稳定，手部动作简单，画面不要出现字幕或文字。",
        f"原始首帧要求：{shot.first_frame_prompt}",
    ]
    return " ".join(part.strip() for part in parts if part.strip())


def _characters_for_shot(shot: Shot, visual_bible: VisualBible) -> list[str]:
    text = f"{shot.title} {shot.narration} {shot.visual_prompt} {shot.first_frame_prompt}"
    result: list[str] = []
    for character in visual_bible.character_bible:
        if character.name in text or character.id in text:
            result.append(character.id)
    if not result:
        result = [item.id for item in visual_bible.character_bible[:1]]
    if "孟子" in text and "mengzi_child" not in result:
        result.append("mengzi_child")
    if "孟母" in text and "mother_meng" not in result:
        result.append("mother_meng")
    return result


def _scene_for_shot(shot: Shot, visual_bible: VisualBible, idx: int) -> str:
    text = f"{shot.title} {shot.narration} {shot.visual_prompt} {shot.first_frame_prompt}"
    keyword_map = {
        "graveyard": ["墓", "坟", "送丧"],
        "market": ["集市", "商贩", "叫卖", "讨价"],
        "school": ["学宫", "读书", "学子", "礼仪"],
    }
    scene_ids = {scene.id for scene in visual_bible.scene_bible}
    for scene_id, keywords in keyword_map.items():
        if scene_id in scene_ids and any(keyword in text for keyword in keywords):
            return scene_id
    if visual_bible.scene_bible:
        return visual_bible.scene_bible[min(idx - 1, len(visual_bible.scene_bible) - 1)].id
    return ""


def _merge_negative_prompts(prompts) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for prompt in prompts:
        for item in re.split(r"[，,。；;]\s*", prompt or ""):
            item = item.strip()
            if item and item not in seen:
                parts.append(item)
                seen.add(item)
    return "，".join(parts)


def _combined_negative(global_negative: str, shot_negative: str) -> str:
    return _merge_negative_prompts([global_negative, shot_negative])


def _qa_requirements(facts: FactsDocument, shot: Shot, scene_id: str) -> list[str]:
    requirements = ["旁白、字幕和画面描述表达同一事件。", "画面不要出现字幕、水印和现代无关元素。"]
    if scene_id:
        requirements.append(f"画面必须符合场景：{scene_id}。")
    for item in facts.event_order:
        if item in shot.title or item in shot.narration or item in shot.visual_prompt:
            requirements.append(f"必须体现事件：{item}。")
            break
    return requirements


def _generic_character(facts: FactsDocument) -> CharacterBibleEntry:
    if facts.characters:
        character = facts.characters[0]
        return CharacterBibleEntry(
            id=character.id,
            name=character.name,
            appearance=f"{character.name}，符合原文身份，面部稳定。",
            costume="服饰与时代和题材一致。",
            consistency_anchor=f"same character {character.name}, consistent face and costume",
        )
    return CharacterBibleEntry(
        id="main_character",
        name="主要人物",
        appearance="主要人物，面部稳定，身份清晰。",
        costume="服饰与题材一致。",
        consistency_anchor="same main character, consistent face and costume",
    )


def _guess_lesson(storyboard: Storyboard) -> str:
    text = storyboard.source_summary + " " + storyboard.narration
    if "环境" in text:
        return "环境会影响人的选择和成长。"
    return "提炼输入材料中的核心启发。"


def _find_character(visual_bible: VisualBible, character_id: str) -> CharacterBibleEntry | None:
    for character in visual_bible.character_bible:
        if character.id == character_id:
            return character
    return None


def _find_scene(visual_bible: VisualBible, scene_id: str) -> SceneBibleEntry | None:
    for scene in visual_bible.scene_bible:
        if scene.id == scene_id:
            return scene
    return None


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text)
