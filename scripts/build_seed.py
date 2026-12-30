#!/usr/bin/env python3
"""Build the 3 bundled TED demo lessons (video excerpts, bilingual sentences, clips, vocab, audio).

Run from the project root after building the dictionary:

    .venv/bin/python scripts/build_seed.py

Source media/subtitles are read from ../lingua-p1-backend/resources/local_corpus/12_ted_transcripts
(TED talks are CC BY-NC-ND, used here only as local demo learning material).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ensure_dirs, get_settings  # noqa: E402
from app.services import audio, media, merriam, subtitles, translator  # noqa: E402
from app.services.lexicon import get_lexicon  # noqa: E402
from app.services.vocab import extract_vocabulary  # noqa: E402

CORPUS = ROOT.parent / "lingua-p1-backend" / "resources" / "local_corpus" / "12_ted_transcripts"
SUBS = CORPUS / "subtitles"
TALKS = CORPUS / "talks_media"

LESSONS = [
    {
        "slug": "ai-risks",
        "video_id": "v_demo_ai_risks",
        "title": "AI 教父 Hinton：我最担心的风险",
        "subtitle": "TED 精听节选 · 约 1 分 28 秒",
        "description": "辛顿谈 AI 的长期生存威胁与短期现实风险：网络攻击、生物安全、虚假视频、聊天机器人与大规模失业。",
        "source_name": "TED · The \"godfather of AI\" on the risks that worry him most",
        "source_url": "https://www.ted.com/talks/geoffrey_hinton_the_godfather_of_ai_on_the_risks_that_worry_him_most",
        "media_match": "193253",
        "en_vtt": "193253.en.vtt",
        "zh_vtt": "193253.zh-cn.vtt",
        "zh_convert": None,
        "start_boundary_ms": 8000,
        "end_boundary_ms": 96000,
        "translation_source": "ted_zh_cn",
        "cover_at_ms": 2200,
        "key_concepts": ["AI", "risk", "existential", "cyberattack", "unemployment", "chatbot"],
        "reference_summary": (
            "Geoffrey Hinton says the biggest AI risks are not only the long-term existential threat of AI "
            "taking over from humans, but also shorter-term dangers such as cyberattacks, biological threats, "
            "fake videos, harmful chatbots and mass unemployment."
        ),
        "starter_terms": ["architecture", "existential", "unemployment", "deliberate", "massive"],
    },
    {
        "slug": "how-language-works",
        "video_id": "v_demo_language",
        "title": "语言：人类独有的超能力",
        "subtitle": "TED 精听节选 · 约 1 分 35 秒",
        "description": "一位计算认知科学家解释语言为何难以研究，以及为什么 AI 正在成为研究人类心智的新实验室。",
        "source_name": "TED · Can AI show us how language works?",
        "source_url": "https://www.ted.com/talks/nancy_kanwisher_can_ai_show_us_how_language_works",
        "media_match": "193328",
        "en_vtt": "193328.en.vtt",
        "zh_vtt": "193328.zh-tw.vtt",
        "zh_convert": "t2s",
        "start_boundary_ms": 3500,
        "end_boundary_ms": 100500,
        "translation_source": "ted_zh_tw_converted",
        "cover_at_ms": 1500,
        "key_concepts": ["language", "superpower", "controlled experiment", "animal models", "artificial intelligence", "cognitive scientist"],
        "reference_summary": (
            "A computational cognitive scientist explains that language is a uniquely human superpower, but it "
            "is very hard to study because we cannot isolate humans from language or use animal models. A new "
            "alternative is to study language by running experiments on artificial intelligence."
        ),
        "starter_terms": ["computational", "cognitive", "fundamental", "isolate", "alternative", "artificial"],
    },
    {
        "slug": "power-of-listening",
        "video_id": "v_demo_listening",
        "title": "倾听的力量：两只耳朵，一张嘴",
        "subtitle": "TED 精听节选 · 约 1 分 36 秒",
        "description": "从古希腊哲人的名言到一个物理学家的幽默段子，再到科学家对人类感官的惊人估算——为什么倾听让人学到更多。",
        "source_name": "TED · What you hear when you stop talking",
        "source_url": "https://www.ted.com/talks/george_prochnik_what_you_hear_when_you_stop_talking",
        "media_match": "192775",
        "en_vtt": "192775.en.vtt",
        "zh_vtt": "192775.zh-tw.vtt",
        "zh_convert": "t2s",
        "start_boundary_ms": 0,
        "end_boundary_ms": 100000,
        "translation_source": "ted_zh_tw_converted",
        "cover_at_ms": 1800,
        "key_concepts": ["listen", "ear", "tongue", "learn", "confused", "sense", "sound"],
        "reference_summary": (
            "The speaker reminds us that we have two ears and one tongue, so we should listen twice as much "
            "as we speak. Through a joke about a confused physicist and surprising scientific estimates, he "
            "shows how much we can learn by listening carefully."
        ),
        "starter_terms": ["philosopher", "ignorant", "eminent", "confused", "distinguish", "revise"],
    },
]


def find_media(match: str) -> Path:
    for p in TALKS.glob("*.mp4"):
        if match in p.name:
            return p
    raise FileNotFoundError(f"no TED media for {match}")


def convert_opencc(cues: list[subtitles.Cue]) -> list[subtitles.Cue]:
    from opencc import OpenCC

    cc = OpenCC("t2s")
    return [subtitles.Cue(c.start_ms, c.end_ms, cc.convert(c.text or c.zh_text or "")) for c in cues]


def main() -> None:
    settings = get_settings()
    ensure_dirs(settings)
    lexicon = get_lexicon(settings)
    seed_root = settings.media_path / "seed"
    manifest: dict = {"videos": [], "starter_wordbook": []}
    starter_plan: list[tuple[str, str, str]] = []  # (slug, term, status)
    statuses = [("learning", 50), ("learning", 30), ("new", 0), ("new", 0), ("mastered", 100), ("new", 0)]
    status_index = 0

    for lesson in LESSONS:
        slug = lesson["slug"]
        print(f"\n=== building lesson: {slug} ===")
        src_video = find_media(lesson["media_match"])
        en_cues = subtitles.parse_subtitle((SUBS / lesson["en_vtt"]).read_bytes(), lesson["en_vtt"])
        zh_cues = subtitles.parse_subtitle((SUBS / lesson["zh_vtt"]).read_bytes(), lesson["zh_vtt"])
        if lesson["zh_convert"] == "t2s":
            zh_cues = convert_opencc(zh_cues)
        else:
            zh_cues = [subtitles.Cue(c.start_ms, c.end_ms, (c.zh_text or c.text).strip()) for c in zh_cues]
        all_sents = subtitles.reconstruct_sentences(en_cues, zh_cues)
        picked = [
            s for s in all_sents
            if s["start_ms"] >= lesson["start_boundary_ms"] and s["end_ms"] <= lesson["end_boundary_ms"]
        ]
        if len(picked) < 5:
            raise RuntimeError(f"too few sentences picked for {slug}: {len(picked)}")
        excerpt_start = max(0, picked[0]["start_ms"] - 100)
        excerpt_end = picked[-1]["end_ms"] + 300
        out_dir = seed_root / slug
        clips_dir = out_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)
        video_rel = f"seed/{slug}/video.mp4"
        video_abs = settings.media_path / video_rel
        info = media.cut_excerpt(src_video, video_abs, excerpt_start, excerpt_end, max_height=720)
        duration = info["duration_ms"]
        print(f"excerpt {excerpt_start}-{excerpt_end} ms -> {duration} ms, {len(picked)} sentences")

        sentences: list[dict] = []
        for i, s in enumerate(picked):
            start_rel = max(0, s["start_ms"] - excerpt_start)
            end_rel = min(duration, s["end_ms"] - excerpt_start)
            sentences.append(
                {
                    "idx": i,
                    "start_ms": int(start_rel),
                    "end_ms": int(end_rel),
                    "text_en": s["text_en"],
                    "text_zh": s.get("text_zh"),
                }
            )

        missing = [s for s in sentences if not s.get("text_zh")]
        if missing:
            print(f"translating {len(missing)} sentences without aligned Chinese subtitles...")
            values, provider = translator.translate_texts([s["text_en"] for s in missing], settings)
            for s, value in zip(missing, values):
                s["text_zh"] = value
            print(f"translation provider: {provider}")

        thumb_rel = f"seed/{slug}/cover.jpg"
        thumb_abs = settings.media_path / thumb_rel
        cover_ok = media.make_thumbnail(video_abs, thumb_abs, at_ms=min(lesson["cover_at_ms"], max(300, duration // 3)))
        print("thumbnail:", cover_ok, thumb_abs)

        clips = media.slice_sentences(
            video_abs, clips_dir, f"seed/{slug}/clips", sentences, max_height=480, workers=4
        )
        for s in sentences:
            s["clip_path"] = clips.get(s["idx"])
        failed_clips = [i for i, p in clips.items() if not p]
        if failed_clips:
            print(f"WARNING: clips failed for sentences: {failed_clips}")

        vocab = extract_vocabulary(sentences, lexicon, max_words=36, max_phrases=12, allow_online=True)
        items = vocab["words"] + vocab["phrases"]
        merriam.attach_definitions(items, settings, max_workers=6)
        audio.fill_word_audio(items, settings, max_workers=8)
        words, phrases = vocab["words"], vocab["phrases"]
        print(
            f"vocab: words={len(words)} (cet4={sum(1 for w in words if 'cet4' in w['cet_tags'])}, "
            f"cet6={sum(1 for w in words if 'cet6' in w['cet_tags'])}, "
            f"advanced={sum(1 for w in words if set(w['cet_tags']) & {'ky', 'toefl', 'ielts', 'gre'})}), "
            f"phrases={len(phrases)}"
        )
        print("  words:", ", ".join(f"{w['term']}[{','.join(w['cet_tags']) or w['level']}]" for w in words))
        print("  phrases:", ", ".join(f"{p['term']}({p['frequency']})" for p in phrases))

        def clean_item(item: dict) -> dict:
            return {
                "term": item["term"],
                "term_key": item["term_key"],
                "item_type": item["item_type"],
                "ipa": item.get("ipa"),
                "meaning_zh": item.get("meaning_zh") or "",
                "en_def": item.get("en_def"),
                "pos": item.get("pos"),
                "level": item.get("level") or "extended",
                "cet_tags": item.get("cet_tags") or [],
                "frequency": item.get("frequency") or 1,
                "score": item.get("score") or 0,
                "reason": item.get("reason"),
                "audio_us": item.get("audio_us"),
                "audio_uk": item.get("audio_uk"),
                "contexts": item.get("contexts") or [],
            }

        cleaned_words = [clean_item(w) for w in words]
        cleaned_phrases = [clean_item(p) for p in phrases]

        # Plan starter wordbook entries from requested terms when present in the extracted vocabulary.
        for term in lesson["starter_terms"]:
            match = next((w for w in cleaned_words if w["term"] == term.lower()), None)
            if match is None:
                continue
            status, mastery = statuses[status_index % len(statuses)]
            starter_plan.append((slug, term.lower(), status, mastery))
            status_index += 1

        manifest["videos"].append(
            {
                "id": lesson["video_id"],
                "slug": slug,
                "title": lesson["title"],
                "subtitle": lesson["subtitle"],
                "description": lesson["description"],
                "source_name": lesson["source_name"],
                "source_url": lesson["source_url"],
                "source_type": "demo",
                "input_mode": "bilingual",
                "video_path": video_rel,
                "thumbnail_path": thumb_rel if cover_ok else None,
                "duration_ms": duration,
                "width": info.get("width") or 0,
                "height": info.get("height") or 0,
                "subtitle_source": "provided_bilingual",
                "translation_source": lesson["translation_source"],
                "is_demo": True,
                "key_concepts": lesson["key_concepts"],
                "reference_summary": lesson["reference_summary"],
                "sentences": sentences,
                "words": cleaned_words,
                "phrases": cleaned_phrases,
            }
        )

    # Build starter wordbook from first lesson entries (varied statuses for a lived-in demo).
    if starter_plan:
        by_slug = {v["slug"]: v for v in manifest["videos"]}
        seen: set[str] = set()
        for slug, term, status, mastery in starter_plan[:6]:
            video = by_slug.get(slug)
            if not video:
                continue
            item = next((w for w in video["words"] if w["term"] == term), None)
            if not item or term in seen:
                continue
            seen.add(term)
            manifest["starter_wordbook"].append(
                {
                    "term": item["term"],
                    "term_key": item["term_key"],
                    "item_type": "word",
                    "ipa": item["ipa"],
                    "meaning_zh": item["meaning_zh"],
                    "level": item["level"],
                    "cet_tags": item["cet_tags"],
                    "audio_us": item["audio_us"],
                    "audio_uk": item["audio_uk"],
                    "contexts": item["contexts"],
                    "video_id": video["id"],
                    "source_title": video["title"],
                    "status": status,
                    "mastery": mastery,
                }
            )

    manifest_path = settings.data_path / "seed" / "lessons.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nmanifest written: {manifest_path} ({manifest_path.stat().st_size // 1024} KB)")
    print(f"starter wordbook entries: {len(manifest['starter_wordbook'])}")


if __name__ == "__main__":
    main()
