#!/usr/bin/env python3
"""Build data/practice/reading.json with verified passage evidence anchors (PROP-02-C).

Usage: python scripts/build_reading_items.py [--dry-run]
Every generated item satisfies quote == passage[start_char:end_char].
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "resources" / "practice" / "reading.json"

# (passage_title, passage, [(question, options, correct_key, quote, explanation), ...])
PASSAGES = [
    (
        "Why Cities Plant Trees",
        "Urban planners increasingly treat street trees as infrastructure rather than decoration. "
        "A mature canopy lowers surface temperatures by shading pavement and releasing water vapor, "
        "which can make a busy avenue several degrees cooler on a summer afternoon. Trees also "
        "intercept rainfall before it reaches overloaded drains, reducing the chance of flash floods. "
        "Beyond physics, shaded sidewalks invite people to walk and linger, supporting small shops "
        "and casual conversation. The benefits are uneven, however: older neighbourhoods often have "
        "far fewer trees than affluent districts, so planting programmes now prioritise the hottest "
        "and least green blocks first.",
        [
            ("What is the main idea of the passage?",
             [("A", "Trees should be replaced by modern drains"), ("B", "Street trees serve practical urban functions"),
              ("C", "Only rich districts can afford trees"), ("D", "Walking is unpopular in hot cities")],
             "B", "Urban planners increasingly treat street trees as infrastructure rather than decoration.",
             "首句点明主旨：行道树被视为基础设施而非装饰。"),
            ("How do trees reduce flash floods according to the text?",
             [("A", "By absorbing rainwater before it reaches drains"), ("B", "By freezing the pavement"),
              ("C", "By closing small shops"), ("D", "By raising surface temperatures")],
             "A", "Trees also intercept rainfall before it reaches overloaded drains, reducing the chance of flash floods.",
             "细节证据：树冠截留雨水，减轻排水系统负担。"),
            ("What can be inferred about current planting programmes?",
             [("A", "They ignore temperature data"), ("B", "They aim to correct unequal tree coverage"),
              ("C", "They only plant in wealthy areas"), ("D", "They focus on decoration")],
             "B", "planting programmes now prioritise the hottest and least green blocks first",
             "推理：优先最热、绿化最少街区，说明在弥补分布不均。"),
        ],
    ),
    (
        "The Quiet Return of Repair Cafes",
        "In many towns, a small room opens on Saturday morning where volunteers fix broken toasters, "
        "bicycles and lamps for free. Visitors bring an object, sit beside a repairer, and learn how "
        "the fault was found. Repair cafes do not aim to eliminate waste entirely; some appliances "
        "are beyond saving, and parts are not always available. Their real contribution is cultural: "
        "they make maintenance visible again in a society accustomed to replacing rather than "
        "repairing. Participants often report that the hour spent fixing a kettle changed how they "
        "judge a slightly damaged product at the shop.",
        [
            ("Why do repair cafes matter most according to the author?",
             [("A", "They solve all electronic waste"), ("B", "They change attitudes toward maintenance"),
              ("C", "They sell cheap spare parts"), ("D", "They replace local shops")],
             "B", "Their real contribution is cultural: they make maintenance visible again",
             "主旨与作者态度：真正的贡献在文化层面。"),
            ("Which detail shows the cafes have limits?",
             [("A", "They open only on Saturday morning"), ("B", "Some appliances cannot be saved"),
              ("C", "Volunteers are unpaid"), ("D", "Visitors bring bicycles")],
             "B", "some appliances are beyond saving, and parts are not always available",
             "细节证据：部分电器无法修复、零件不全。"),
            ("What is likely to happen after a visit?",
             [("A", "People may keep using slightly damaged items"), ("B", "People stop buying new products forever"),
              ("C", "People throw away their kettles"), ("D", "People open factories")],
             "A", "the hour spent fixing a kettle changed how they judge a slightly damaged product at the shop",
             "推理：体验会改变对轻微损坏商品的判断。"),
        ],
    ),
    (
        "How Sleep Consolidates Memory",
        "Sleep is not a passive pause for the brain. During slow-wave sleep, the hippocampus replays "
        "patterns of neural activity from the day, and the cortex gradually stores the stable parts "
        "of those patterns. Experiments show that participants who sleep after learning a list of "
        "word pairs recall more pairs the next morning than those who stay awake for the same hours. "
        "The advantage is strongest for facts that need a durable link, not for tasks solved by "
        "short-term tricks. This explains why an all-night cram session can feel productive yet "
        "leave little behind a week later.",
        [
            ("What happens during slow-wave sleep?",
             [("A", "The brain stops all activity"), ("B", "The hippocampus replays daily patterns"),
              ("C", "The cortex deletes word pairs"), ("D", "Short-term tricks become permanent")],
             "B", "During slow-wave sleep, the hippocampus replays patterns of neural activity from the day",
             "细节证据：海马体重放白天神经活动。"),
            ("Which comparison is described in the experiments?",
             [("A", "Sleep after learning versus staying awake"), ("B", "Two different word lists"),
              ("C", "Morning versus evening meals"), ("D", "Children versus adults")],
             "A", "participants who sleep after learning a list of word pairs recall more pairs the next morning than those who stay awake",
             "细节证据：睡眠组与清醒组对比。"),
            ("Why does cramming fail a week later?",
             [("A", "It uses too many word pairs"), ("B", "It skips the sleep-dependent storage of durable links"),
              ("C", "It happens in the morning"), ("D", "It makes the cortex too active")],
             "B", "an all-night cram session can feel productive yet leave little behind a week later",
             "推理：通宵缺少睡眠巩固，长期留存少。"),
        ],
    ),
    (
        "Reading Slowly in a Fast Feed",
        "Short posts are designed to be scrolled, not studied. When a reader moves from one headline "
        "to the next every few seconds, the brain rarely has time to build a mental model of the "
        "argument. A long article, by contrast, allows a reader to hold a claim, test it against "
        "evidence, and notice where the writer qualifies an earlier point. Some readers worry that "
        "slow reading is impractical, but even fifteen focused minutes with one substantial text "
        "can restore the habit. The goal is not to read less news, but to choose a few pieces worth "
        "finishing.",
        [
            ("What is the main contrast in the passage?",
             [("A", "Short scrolling versus sustained reading"), ("B", "Print versus handwriting"),
              ("C", "News versus fiction"), ("D", "Fast writers versus slow writers")],
             "A", "Short posts are designed to be scrolled, not studied.",
             "首句建立对比：碎片滚动与深度阅读。"),
            ("What does sustained reading allow?",
             [("A", "Skipping all evidence"), ("B", "Testing a claim against evidence"),
              ("C", "Avoiding qualified points"), ("D", "Reading more headlines")],
             "B", "hold a claim, test it against evidence, and notice where the writer qualifies an earlier point",
             "细节证据：持有论点并用证据检验。"),
            ("What does the author recommend?",
             [("A", "Quit news completely"), ("B", "Finish a few substantial pieces with focus"),
              ("C", "Read only headlines"), ("D", "Write short posts daily")],
             "B", "choose a few pieces worth finishing",
             "推理/主旨句：选择少数值得读完整的文章。"),
        ],
    ),
    (
        "The Economics of Public Libraries",
        "A public library lends more than books. It offers quiet desks, free internet, language "
        "classes and help with official forms, often in the same building. Because these services "
        "are funded collectively, a person who never borrows a novel still benefits when a neighbour "
        "finds work through a job workshop or a student completes homework online. Library budgets "
        "are frequently questioned when digital content seems cheap, yet maintaining trained staff "
        "and accessible spaces is a real cost. Suppliers of commercial databases also charge annual "
        "fees that rise faster than many municipal budgets.",
        [
            ("Which service is NOT mentioned in the passage?",
             [("A", "Free internet"), ("B", "Language classes"), ("C", "Medical examinations"), ("D", "Help with official forms")],
             "C", "quiet desks, free internet, language classes and help with official forms",
             "细节排除：未提及体检。"),
            ("Why can a non-borrower still benefit?",
             [("A", "Because neighbours gain skills and support"), ("B", "Because books are sold cheaply"),
              ("C", "Because databases are always free"), ("D", "Because staff work unpaid")],
             "A", "a person who never borrows a novel still benefits when a neighbour finds work through a job workshop",
             "细节证据：社区溢出效益。"),
            ("What challenge do libraries face?",
             [("A", "Too few visitors"), ("B", "Rising staff, space and database costs"),
              ("C", "No digital content"), ("D", "Excessive book donations")],
             "B", "maintaining trained staff and accessible spaces is a real cost",
             "推理：人力与空间成本真实存在，数据库年费也上涨。"),
        ],
    ),
    (
        "Why Some Recipes Survive for Centuries",
        "Most home recipes are revised every time they are cooked: a pinch more salt, a shorter "
        "heating time, an ingredient swapped for what is in season. A few, however, stay remarkably "
        "stable across generations. Food historians argue that durability comes less from a written "
        "list than from a technique that solves a recurring problem, such as preserving fruit before "
        "winter or making bread rise reliably without commercial yeast. The wording may change, but "
        "the underlying craft is passed from hand to hand until it feels obvious.",
        [
            ("According to the passage, why do some recipes last?",
             [("A", "They are printed in expensive books"), ("B", "They encode a reusable technique"),
              ("C", "They never change ingredients"), ("D", "They use only imported spices")],
             "B", "durability comes less from a written list than from a technique that solves a recurring problem",
             "主旨：解决反复出现的问题的技术更持久。"),
            ("What is given as an example of a recurring problem?",
             [("A", "Finding a new oven"), ("B", "Preserving fruit before winter"),
              ("C", "Buying commercial yeast"), ("D", "Writing down measurements")],
             "B", "preserving fruit before winter or making bread rise reliably without commercial yeast",
             "细节证据：冬季前保存水果。"),
            ("What does 'passed from hand to hand' suggest?",
             [("A", "The craft is learned through practice"), ("B", "Recipes are sold door to door"),
              ("C", "Only written lists survive"), ("D", "Cooking is becoming rarer")],
             "A", "the underlying craft is passed from hand to hand until it feels obvious",
             "推理：技艺通过实践代际传承。"),
        ],
    ),
    (
        "Small Habits and Big Goals",
        "New-year resolutions often fail because they ask for an immediate identity change: write "
        "every day, run five kilometres, never check a phone at dinner. Behaviour researchers "
        "suggest a smaller starting unit instead. When the action is so easy that it feels almost "
        "silly to skip, repetition builds a cue and a routine. A two-minute writing session may "
        "grow naturally into twenty minutes, not because willpower doubled, but because the friction "
        "of beginning has shrunk. Tracking a streak can help, provided a missed day is treated as "
        "noise rather than proof of failure.",
        [
            ("Why do ambitious resolutions often fail?",
             [("A", "They demand an instant identity change"), ("B", "They are written in January"),
              ("C", "They include exercise"), ("D", "They use tracking apps")],
             "A", "they ask for an immediate identity change",
             "细节证据：要求立刻彻底改变身份与行为。"),
            ("How does a tiny habit work according to the text?",
             [("A", "It doubles willpower"), ("B", "It lowers the friction of starting"),
              ("C", "It removes all cues"), ("D", "It forbids missing a day")],
             "B", "because the friction of beginning has shrunk",
             "因果细节：降低启动阻力。"),
            ("What attitude toward a missed day is advised?",
             [("A", "Treat it as proof of failure"), ("B", "Treat it as normal noise"),
              ("C", "Stop tracking forever"), ("D", "Double the next goal")],
             "B", "a missed day is treated as noise rather than proof of failure",
             "推理：把漏掉一天视为正常波动。"),
        ],
    ),
    (
        "Mapping the Ocean Floor",
        "More than eighty percent of the ocean floor remains unmapped in high resolution, even "
        "though satellites can measure the sea surface with great precision. Sound waves travel "
        "far better than light in deep water, so research vessels use sonar to bounce pulses off "
        "the seabed and time their return. The resulting maps reveal mountain chains, canyons and "
        "warm vents that host unusual ecosystems. Accurate maps are also practical: they help "
        "cable planners avoid unstable slopes and give fisheries a clearer picture of habitats "
        "that need protection.",
        [
            ("Why is sonar used instead of light?",
             [("A", "Light is too expensive"), ("B", "Sound travels farther in deep water"),
              ("C", "Satellites forbid cameras"), ("D", "Sonar measures surface waves")],
             "B", "Sound waves travel far better than light in deep water",
             "细节证据：声波在深水中传播优于光。"),
            ("What can detailed maps reveal?",
             [("A", "Mountain chains and warm vents"), ("B", "Only the colour of the sea"),
              ("C", "Future weather for a decade"), ("D", "The age of every fish")],
             "A", "mountain chains, canyons and warm vents that host unusual ecosystems",
             "细节证据：海山、峡谷与热液喷口。"),
            ("What practical use is mentioned near the end?",
             [("A", "Selling maps to tourists"), ("B", "Helping cable planners avoid unstable slopes"),
              ("C", "Replacing all satellites"), ("D", "Increasing fish catches everywhere")],
             "B", "they help cable planners avoid unstable slopes",
             "细节证据：帮助海底电缆规划者避开不稳定斜坡。"),
        ],
    ),
]


def build_items() -> list[dict]:
    items: list[dict] = []
    for title, passage, questions in PASSAGES:
        for idx, (question, opts, key, quote, explanation) in enumerate(questions, 1):
            start = passage.find(quote)
            if start < 0:
                raise ValueError(f"quote not found in passage {title!r}: {quote[:60]}")
            end = start + len(quote)
            prompt = {
                "passage_title": title,
                "passage": passage,
                "question": question,
                "options": [{"key": k, "text": t} for k, t in opts],
            }
            answer = {"key": key}
            evidence = {"start_char": start, "end_char": end, "quote": quote, "paragraph": 0}
            assert passage[start:end] == quote
            h = hashlib.sha256(
                json.dumps(["reading", prompt, answer], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            items.append({
                "kind": "reading",
                "source": "curated",
                "status": "published",
                "prompt": prompt,
                "answer": answer,
                "evidence": evidence,
                "explanation": explanation,
                "payload_meta": {"passage": title, "question_type": ("main" if idx == 1 else "detail" if idx == 2 else "inference"),
                                 "item_hash": h},
                "item_hash": h,
            })
    return items


def main():
    items = build_items()
    if "--dry-run" in sys.argv:
        print(f"DRY RUN: {len(items)} reading items validated (8 passages)")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"WROTE {OUT}: {len(items)} items, {len(PASSAGES)} passages, all evidence anchors verified")


if __name__ == "__main__":
    main()
