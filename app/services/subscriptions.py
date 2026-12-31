"""Subscription Center（订阅中心）领域逻辑：校验、AI Prompt 解析、序列化。

三类订阅（Notion 产品设计 §4.1）：
- ``topic``      主题订阅：value 为主题词（如 "AI" / "气候"）；
- ``source``     来源订阅：value 为媒体 / 站点 / 频道名称或 URL；
- ``ai_prompt``  自然语言需求：value 为原始描述，conditions 为结构化条件
  （topics / keywords / sources / constraints / frequency / push_time / push_weekday）。

AI Prompt 解析优先复用仓库统一的 OpenAI 兼容服务（``app.services.ai.chat_completion``）；
未配置模型或调用失败时退回确定性规则解析（``parse_prompt_rules``），离线也能工作。
"""
from __future__ import annotations

import re
from typing import Any

from app.config import Settings, get_settings
from app.models import Subscription, iso
from app.services.ai import chat_completion, parse_json_object

SUBSCRIPTION_TYPES = ("topic", "source", "ai_prompt")
FREQUENCIES = ("realtime", "hourly", "daily", "weekly")
STATUSES = ("active", "paused")
DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_PUSH_TIME = {"daily": "08:00", "weekly": "09:00"}
MAX_PROMPT_LENGTH = 2000
MAX_VALUE_LENGTH = 500
MAX_CONDITIONS_TEXT = 2000

# ---------------------------------------------------------------------------
# 规范化 / 校验
# ---------------------------------------------------------------------------


def normalize_type(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text not in SUBSCRIPTION_TYPES:
        raise ValueError(f"订阅类型只能是 {' / '.join(SUBSCRIPTION_TYPES)}")
    return text


def normalize_frequency(value: Any, default: str | None = None) -> str | None:
    """Map user-friendly / model-produced frequency wording onto the canonical set."""
    if value is None:
        return default
    text = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if not text:
        return default
    aliases = {
        "realtime": "realtime", "real_time": "realtime", "instant": "realtime", "immediate": "realtime",
        "now": "realtime", "实时": "realtime", "即时": "realtime", "立即": "realtime",
        "hourly": "hourly", "every_hour": "hourly", "每小時": "hourly", "每小时": "hourly",
        "daily": "daily", "day": "daily", "every_day": "daily", "everyday": "daily",
        "每天": "daily", "每日": "daily", "日更": "daily",
        "weekly": "weekly", "week": "weekly", "every_week": "weekly", "每週": "weekly",
        "biweekly": "weekly", "每周": "weekly", "每星期": "weekly", "每礼拜": "weekly",
    }
    return aliases.get(text, default)


def normalize_push_time(value: Any) -> str | None:
    """Normalise a push time to ``HH:MM`` (24h). Accepts ``8:00`` / ``8点`` / ``8点半`` / ``8pm``."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    low = raw.lower()
    s = (
        low.replace("：", ":")
        .replace("半", "30")
        .replace("点", ":")
        .replace("时", ":")
        .replace("分", "")
        .replace("a.m.", "am")
        .replace("p.m.", "pm")
    )
    for word in ("凌晨", "清晨", "早上", "早晨", "上午", "中午", "下午", "傍晚", "晚上", "夜里", "夜晚"):
        s = s.replace(word, "")
    ampm = None
    s = s.strip()
    if s.endswith("am"):
        ampm, s = "am", s[:-2].strip()
    elif s.endswith("pm"):
        ampm, s = "pm", s[:-2].strip()
    s = s.rstrip(":").strip()
    match = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", s)
    if not match:
        raise ValueError(f"推送时间格式不正确：{raw}（应为 HH:MM，如 08:30）")
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if any(w in raw for w in ("下午", "傍晚", "晚上", "夜里", "夜晚")) and hour < 12:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"推送时间超出范围：{raw}")
    return f"{hour:02d}:{minute:02d}"


_WEEKDAY_ALIASES = {
    "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
    "mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1, "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3, "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}


def normalize_weekday(value: Any) -> int | None:
    """Normalise a weekday to 0..6 (Monday=0)."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("推送星期格式不正确（应为 0-6，周一=0）")
    if isinstance(value, int):
        if 0 <= value <= 6:
            return value
        raise ValueError("推送星期应为 0-6（周一=0，周日=6）")
    text = str(value).strip().lower()
    if not text:
        return None
    for prefix in ("星期", "礼拜", "周"):
        if text.startswith(prefix) and len(text) > len(prefix):
            text = text[len(prefix):]
            break
    if text.isdigit():
        num = int(text)
        if 0 <= num <= 6:
            return num
        raise ValueError("推送星期应为 0-6（周一=0，周日=6）")
    if text in _WEEKDAY_ALIASES:
        return _WEEKDAY_ALIASES[text]
    raise ValueError(f"无法识别的星期：{value}（可用 0-6 / 周一…周日 / monday…sunday）")


def normalize_timezone(value: Any) -> str:
    if value is None:
        return DEFAULT_TIMEZONE
    text = str(value).strip()
    if not text:
        return DEFAULT_TIMEZONE
    if len(text) > 64 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+){0,2}", text):
        raise ValueError(f"时区格式不正确：{text}")
    return text


def resolve_schedule(
    frequency: str,
    push_time: str | None,
    push_weekday: int | None,
    *,
    explicit_time: bool = False,
    weekday_provided: bool = False,
) -> tuple[str | None, int | None]:
    """Apply schedule defaults: daily → 08:00, weekly → 09:00 + Monday; realtime/hourly → no time."""
    if frequency in DEFAULT_PUSH_TIME:
        if push_time is None:
            push_time = DEFAULT_PUSH_TIME[frequency]
    elif not explicit_time:
        push_time = None
    if frequency == "weekly":
        if push_weekday is None:
            push_weekday = 0
    elif not weekday_provided:
        push_weekday = None
    return push_time, push_weekday


def clean_base_conditions(sub_type: str, value: str, constraints: dict | None = None) -> dict:
    """Structured conditions for topic / source subscriptions (constraints kept as given)."""
    cons = sanitize_constraints(constraints or {})
    if sub_type == "topic":
        return {
            "topics": [value],
            "keywords": [value],
            "sources": [],
            "constraints": cons,
            "parse_source": "manual",
            "parse_model": "",
        }
    return {
        "topics": [],
        "keywords": [],
        "sources": [value],
        "constraints": cons,
        "parse_source": "manual",
        "parse_model": "",
    }


def sanitize_constraints(raw: Any, *, depth: int = 0) -> dict:
    """Keep only JSON-safe, size-limited constraint values."""
    if not isinstance(raw, dict) or depth > 2:
        return {}
    out: dict[str, Any] = {}
    for key, val in raw.items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-z_][a-z0-9_]{0,39}", key):
            continue
        if isinstance(val, bool):
            out[key] = val
        elif isinstance(val, (int, float)):
            if isinstance(val, float) and (val != val or val in (float("inf"), float("-inf"))):
                continue
            out[key] = val
        elif isinstance(val, str):
            text = val.strip()[:200]
            if text:
                out[key] = text
        elif isinstance(val, (list, tuple)):
            items = sanitize_list(val, max_items=12, max_len=80)
            if items:
                out[key] = items
        elif isinstance(val, dict) and depth < 2:
            nested = sanitize_constraints(val, depth=depth + 1)
            if nested:
                out[key] = nested
    return out


def sanitize_list(value: Any, *, max_items: int, max_len: int, lower: bool = False) -> list[str]:
    if isinstance(value, str):
        items: Any = re.split(r"[,，、;；\n]", value)
    elif isinstance(value, (list, tuple)):
        items = value
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if isinstance(item, bool) or not isinstance(item, (str, int, float)):
            continue
        text = str(item).strip().strip("\"'“”‘’「」").strip()
        if not text:
            continue
        if lower:
            text = text.lower()
        text = text[:max_len]
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= max_items:
            break
    return out


# ---------------------------------------------------------------------------
# 规则解析（确定性、离线兜底）
# ---------------------------------------------------------------------------

TOPIC_LEXICON: dict[str, tuple[str, ...]] = {
    "ai": ("人工智能", "生成式ai", "大模型", "大语言模型", "自然语言处理", "artificial intelligence", "ai", "llm", "llms", "aigc", "machine learning", "机器学习", "深度学习", "deep learning", "large language models", "large language model", "language models", "language model", "chatgpt", "gpt", "neural network"),
    "technology": ("科技", "技术", "technology", "tech", "techology"),
    "science": ("科学", "科普", "science", "scientific"),
    "robotics": ("机器人", "robotics", "robot", "robots"),
    "programming": ("编程", "软件开发", "程序员", "programming", "coding", "software development", "python", "javascript"),
    "business": ("商业", "创业", "business", "startup", "startups", "entrepreneurship"),
    "finance": ("金融", "投资", "理财", "股票", "finance", "investing", "investment", "stock market"),
    "economics": ("经济", "economics", "economy", "宏观经济"),
    "education": ("教育", "education", "learning", "英语学习", "english learning", "考试"),
    "health": ("健康", "医疗", "医学", "health", "healthcare", "medicine"),
    "psychology": ("心理", "心理学", "psychology", "mental health", "心理健康"),
    "environment": ("环境保护", "环保", "environment", "environmental"),
    "climate": ("气候变化", "气候", "climate change", "climate", "碳中和"),
    "culture": ("文化", "艺术", "culture", "art", "arts"),
    "travel": ("旅行", "旅游", "travel", "tourism"),
    "sports": ("体育", "运动", "sports", "sport", "足球", "篮球"),
    "history": ("历史", "history", "historical"),
    "literature": ("文学", "小说", "literature", "novel", "novels"),
    "language": ("语言学", "语言", "外语", "linguistics", "language learning", "英语", "english"),
    "space": ("太空", "航天", "天文", "space", "astronomy"),
    "energy": ("新能源", "能源", "energy", "renewable energy"),
    "sustainability": ("可持续发展", "可持续", "sustainability", "sustainable"),
    "food": ("美食", "饮食", "烹饪", "food", "cooking"),
    "music": ("音乐", "music", "musical"),
    "film": ("电影", "film", "movie", "movies", "cinema"),
    "design": ("设计", "design", "ux", "ui"),
    "marketing": ("营销", "品牌", "marketing", "branding"),
    "productivity": ("效率", "时间管理", "习惯养成", "productivity", "habits"),
    "news": ("时事", "新闻", "资讯", "news", "current affairs"),
}

_EN_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "for", "with", "about", "from", "by",
    "at", "as", "is", "are", "be", "me", "my", "i", "you", "your", "we", "our", "it", "its", "this",
    "that", "these", "those", "please", "send", "give", "push", "subscribe", "subscription",
    "subscriptions", "daily", "weekly", "hourly", "every", "each", "day", "days", "week", "weeks",
    "hour", "hours", "morning", "evening", "afternoon", "night", "time", "article", "articles",
    "video", "videos", "content", "contents", "post", "posts", "item", "items", "max", "maximum",
    "top", "most", "more", "less", "than", "only", "just", "some", "any", "all", "new", "latest",
    "update", "updates", "feed", "feeds", "digest", "level", "cet", "cet4", "cet6", "tem4", "tem8",
    "toefl", "ielts", "gre", "ky", "zk", "gk", "english", "chinese", "language", "beginner",
    "intermediate", "advanced", "short", "long", "minute", "minutes", "min", "within", "under",
    "exclude", "excluding", "without", "no", "not", "include", "including", "summary", "summaries",
    "translation", "translations", "option", "options", "want", "need", "like", "would", "should",
    "can", "could", "will", "do", "does", "how", "what", "when", "which", "who", "where", "why",
    "if", "then", "so", "also", "very", "real", "instant", "weekday", "weekdays", "weekend",
    "weekends", "twice", "once", "per", "am", "pm", "utc", "gmt", "etc", "news", "info",
    "information", "report", "reports", "story", "stories", "topic", "topics", "keyword", "keywords",
    "robot", "robots", "technology", "tech", "science", "health", "culture", "travel", "sports",
    "business", "finance", "history", "music", "film", "food", "space", "energy", "climate", "design",
    "cet-4", "cet-6", "cet4", "cet6", "tem-4", "tem-6", "tem-8", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "mon", "tue", "wed", "thu", "fri", "sat", "sun",
}

_CN_ABOUT_RE = re.compile(r"(?:关于|有关|围绕|聚焦|关注|订阅|推送|主题|话题|方面|领域)\s*([^，。；,.;!?！？\n]{1,40})")
_CN_SPLIT_RE = re.compile(r"以及|和|与|及|、|/|，|,|并|跟")
_CN_KEYWORD_STOP = {"内容", "文章", "视频", "新闻", "资讯", "信息", "英文", "英语", "中文", "一切", "相关", "方面", "领域", "主题", "话题"}


def _has_ascii_alias(text: str, alias: str) -> int:
    match = re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", text)
    return match.start() if match else -1


def _detect_topics(lower: str) -> list[str]:
    found: dict[str, int] = {}
    for canonical, aliases in TOPIC_LEXICON.items():
        best = -1
        for alias in aliases:
            alias_l = alias.lower()
            pos = _has_ascii_alias(lower, alias_l) if alias_l.isascii() else (lower.find(alias_l) if alias_l in lower else -1)
            if pos >= 0 and (best < 0 or pos < best):
                best = pos
        if best >= 0:
            found[canonical] = best
    return [name for name, _ in sorted(found.items(), key=lambda kv: kv[1])]


def _detect_frequency(lower: str) -> str:
    if any(k in lower for k in ("实时", "立即", "马上", "第一时间", "立刻", "realtime", "real-time", "real time", "instant")):
        return "realtime"
    if any(k in lower for k in ("每小时", "每个小时", "hourly", "every hour")):
        return "hourly"
    if re.search(r"(?<![a-z])every\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?![a-z])", lower):
        return "weekly"
    if any(k in lower for k in ("每周", "每星期", "每礼拜", "weekly", "every week", "once a week", "per week")):
        return "weekly"
    if any(k in lower for k in ("每天", "每日", "天天", "daily", "every day", "everyday", "each day", "once a day", "per day")):
        return "daily"
    return "daily"


def _detect_weekday(text: str, lower: str) -> int | None:
    match = re.search(r"每(?:周|星期|礼拜)\s*([一二三四五六日天1-7])", text)
    if match:
        return _WEEKDAY_ALIASES[match.group(1)]
    match = re.search(
        r"(?<![a-z])(?:every|each|on)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?![a-z])", lower
    )
    if match:
        return _WEEKDAY_ALIASES[match.group(1)]
    return None


def _detect_push_time(text: str, lower: str) -> str | None:
    # 中文 / 24 小时制：早上7点、晚上9点半、07:30、20：00
    match = re.search(
        r"(凌晨|清晨|早上|早晨|上午|中午|下午|傍晚|晚上|夜里|夜晚)?\s*(\d{1,2})\s*(?:[:：]|点|时)\s*(\d{1,2})?\s*(半)?",
        text,
    )
    if match:
        period, hour_s, minute_s, half = match.groups()
        try:
            hour = int(hour_s)
        except ValueError:
            hour = -1
        minute = 30 if half else int(minute_s or 0)
        if period in ("下午", "傍晚", "晚上", "夜里", "夜晚") and 0 <= hour < 12:
            hour += 12
        elif period in ("凌晨", "清晨", "早上", "早晨", "上午") and hour == 12:
            hour = 0
        elif period == "中午" and 1 <= hour < 11:
            hour += 12
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    # 英文：at 7am / 8:30 pm / at 21:00 / 7 am
    match = re.search(r"(?<![a-z0-9])(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?![a-z])", lower)
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        marker = match.group(3).replace(".", "")
        if marker == "pm" and hour < 12:
            hour += 12
        if marker == "am" and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    match = re.search(r"(?<![a-z])at\s+(\d{1,2}):(\d{2})(?![0-9])", lower)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    return None


_ALL_TOPIC_ALIASES: set[str] = {alias.lower() for aliases in TOPIC_LEXICON.values() for alias in aliases} | set(TOPIC_LEXICON)


def _detect_keywords(text: str, lower: str, topics: list[str]) -> list[str]:
    keywords: list[str] = []
    seen: set[str] = set()
    topic_set = {t.lower() for t in topics} | _ALL_TOPIC_ALIASES

    def add(word: str) -> None:
        word = word.strip().strip("\"'“”‘’「」").strip()
        if not word or len(word) > 40:
            return
        key = word.lower()
        if key in seen or key in topic_set:
            return
        seen.add(key)
        keywords.append(word)

    # 1) 引号内明确指定的关键词：「」 “” "" 『』
    for pattern in (r"「([^」]{1,40})」", r"『([^』]{1,40})』", r"“([^”]{1,40})”", r'"([^"]{1,40})"'):
        for match in re.finditer(pattern, text):
            add(match.group(1))

    # 2) 关于 / 主题 后面的中文短语（按 和 / 与 / 、 / 及 切分）
    for match in _CN_ABOUT_RE.finditer(text):
        clause = match.group(1)
        clause = re.sub(r"^(?:关于|有关|围绕|聚焦)\s*", "", clause.strip())
        clause = re.split(r"的|方向|领域|内容|文章|视频|新闻|资讯|信息", clause, maxsplit=1)[0]
        for part in _CN_SPLIT_RE.split(clause):
            part = part.strip()
            if 2 <= len(part) <= 16 and part not in _CN_KEYWORD_STOP:
                add(part)

    # 3) 英文实词（去掉指令词 / 停用词 / 已识别主题）
    for match in re.finditer(r"[A-Za-z][A-Za-z0-9+#\-]{2,29}", text):
        token = match.group(0).strip("-")
        low = token.lower()
        if low in _EN_STOPWORDS or low in topic_set:
            continue
        if low.isdigit():
            continue
        add(token)

    return keywords[:12]


def _detect_constraints(text: str, lower: str) -> dict:
    cons: dict[str, Any] = {}

    # 难度 / 考试等级
    level_patterns: list[tuple[str, str]] = [
        ("专四", "tem4"), ("专八", "tem8"), ("初中", "zk"), ("高中", "gk"), ("四级", "cet4"), ("六级", "cet6"),
        ("考研", "ky"), ("雅思", "ielts"), ("托福", "toefl"), ("零基础", "beginner"), ("入门", "beginner"),
        ("初级", "beginner"), ("中级", "intermediate"), ("高级", "advanced"), ("进阶", "advanced"), ("高阶", "advanced"),
    ]
    hits: dict[str, int] = {}
    for word, level in level_patterns:
        pos = text.find(word)
        if pos >= 0 and level not in hits:
            hits[level] = pos
    for pattern, level in (
        (r"(?<![a-z])cet[-\s]?4(?![a-z0-9])", "cet4"), (r"(?<![a-z])cet[-\s]?6(?![a-z0-9])", "cet6"),
        (r"(?<![a-z])tem[-\s]?4(?![a-z0-9])", "tem4"), (r"(?<![a-z])tem[-\s]?8(?![a-z0-9])", "tem8"),
        (r"(?<![a-z])zk(?![a-z0-9])", "zk"), (r"(?<![a-z])gk(?![a-z0-9])", "gk"),
        (r"(?<![a-z])ky(?![a-z0-9])", "ky"), (r"(?<![a-z])toefl(?![a-z])", "toefl"),
        (r"(?<![a-z])ielts(?![a-z])", "ielts"), (r"(?<![a-z])gre(?![a-z])", "gre"),
        (r"(?<![a-z])beginner(?![a-z])", "beginner"), (r"(?<![a-z])intermediate(?![a-z])", "intermediate"),
        (r"(?<![a-z])advanced(?![a-z])", "advanced"),
    ):
        match = re.search(pattern, lower)
        if match and level not in hits:
            hits[level] = match.start()
    if hits:
        levels = [lvl for lvl, _ in sorted(hits.items(), key=lambda kv: kv[1])]
        cons["levels"] = levels
        cons["level"] = levels[0]

    # 数量上限：最多 3 篇 / 3 条 / top 5 / max 3 items
    match = re.search(r"(?:最多|至多|不超过|上限|top|max(?:imum)?(?:\s+of)?)\s*(\d{1,3})\s*(?:篇|条|个|集|items?|articles?|videos?|posts?)?", lower)
    if not match:
        match = re.search(r"(?<![0-9])(\d{1,2})\s*(?:篇|条|个|集|items?|articles?|videos?|posts?)", lower)
    if match:
        count = int(match.group(1))
        if 1 <= count <= 50:
            cons["max_items"] = count

    # 时长限制：5 分钟以内 / 短视频
    match = re.search(r"(\d{1,3})\s*(?:分钟|min(?:ute)?s?)\s*(?:以内|内|以下|左右|的)?", lower)
    if match:
        minutes = int(match.group(1))
        if 1 <= minutes <= 180:
            cons["max_duration_min"] = minutes
    elif "短视频" in text or re.search(r"(?<![a-z])short[-\s]?videos?(?![a-z])", lower):
        cons["max_duration_min"] = 3

    # 排除项：不要广告 / 排除娱乐 / exclude ads
    excluded: list[str] = []

    def add_excluded(item: str) -> None:
        item = item.strip().strip("\"'“”「」")
        if 1 <= len(item) <= 24 and item not in excluded:
            excluded.append(item)

    for match in re.finditer(r"(?:不要|排除|不含|不包括|过滤|屏蔽|剔除|去掉|拒绝)\s*([^，。；,.;!?！？\s]{1,24})", text):
        for part in re.split(r"以及|和|与|及|、|/", match.group(1)):
            add_excluded(part)
    for match in re.finditer(r"(?<![a-z])(?:exclude|excluding|without|no)\s+([a-z][a-z \-]{1,30})", lower):
        phrase = match.group(1).strip()
        first_word = phrase.split(" ")[0] if phrase else ""
        if phrase and first_word not in {"more", "less", "longer", "fewer", "later", "earlier", "than", "matter"}:
            add_excluded(phrase)
    if excluded:
        cons["exclude"] = excluded[:8]

    # 内容形态
    content_map = (
        ("视频", "video"), ("video", "video"), ("文章", "article"), ("短文", "article"), ("长文", "article"),
        ("article", "article"), ("新闻", "news"), ("资讯", "news"), ("播客", "podcast"), ("podcast", "podcast"),
        ("演讲", "talk"), ("talk", "talk"), ("speech", "talk"), ("课程", "course"), ("lesson", "course"),
        ("音频", "audio"), ("audio", "audio"), ("纪录片", "documentary"), ("documentary", "documentary"),
    )
    types: list[str] = []
    for word, ctype in content_map:
        if word in lower and ctype not in types:
            types.append(ctype)
    if types:
        cons["content_types"] = types

    # 口音 / 语言 / 辅助（us / uk 用词边界，避免 just / must / use 误判）
    wants_uk = any(k in lower for k in ("英音", "英式", "british")) or bool(re.search(r"(?<![a-z])uk(?![a-z])", lower))
    wants_us = any(k in lower for k in ("美音", "美式", "american")) or bool(re.search(r"(?<![a-z])us(?![a-z])", lower))
    if wants_uk and wants_us:
        cons["accent"] = "both"
    elif wants_uk:
        cons["accent"] = "uk"
    elif wants_us:
        cons["accent"] = "us"
    if any(k in lower for k in ("中文", "汉语", "chinese", "翻译", "双语", "translation")):
        cons["language"] = "zh"
    elif any(k in lower for k in ("英文", "英语", "english")):
        cons["language"] = "en"
    if any(k in lower for k in ("摘要", "总结", "summary", "summarize", "summarise")):
        cons["include_summary"] = True
    if any(k in lower for k in ("翻译", "双语", "translation", "translated")):
        cons["include_translation"] = True
    if any(k in lower for k in ("工作日", "weekday", "weekdays")):
        cons["weekdays_only"] = True
    if any(k in lower for k in ("周末", "weekend", "weekends")):
        cons["weekend_only"] = True

    # 每天 N 次
    match = re.search(r"每(?:天|日)\s*(\d{1,2})\s*次", lower) or re.search(r"(\d{1,2})\s*times?\s+(?:a|per)\s+day", lower)
    if match:
        times = int(match.group(1))
        if 1 <= times <= 24:
            cons["times_per_day"] = times
    return sanitize_constraints(cons)


def _build_title(topics: list[str], keywords: list[str], text: str) -> str:
    parts = [t for t in topics if t] + [k for k in keywords if k]
    if parts:
        title = " · ".join(parts[:3])
    else:
        title = (text or "AI 订阅").strip()[:30]
    return title[:80]


def parse_prompt_rules(prompt: str) -> dict:
    """Deterministic, offline parse of a natural-language subscription request."""
    text = (prompt or "").strip()
    lower = text.lower()
    frequency = _detect_frequency(lower)
    weekday = _detect_weekday(text, lower)
    push_time = _detect_push_time(text, lower)
    topics = _detect_topics(lower)
    constraints = _detect_constraints(text, lower)
    keywords = _detect_keywords(text, lower, topics)
    excluded_lower = {str(x).lower() for x in (constraints.get("exclude") or [])}
    if excluded_lower:
        keywords = [k for k in keywords if k.lower() not in excluded_lower and not any(e in k.lower() for e in excluded_lower)]
    if frequency == "weekly":
        if weekday is None:
            weekday = 0
    else:
        weekday = None
    if push_time is None and frequency in DEFAULT_PUSH_TIME:
        push_time = DEFAULT_PUSH_TIME[frequency]
    if not topics and not keywords:
        keywords = [text[:40]] if text else []
    return {
        "title": _build_title(topics, keywords, text),
        "topics": topics,
        "keywords": keywords,
        "sources": [],
        "frequency": frequency,
        "push_time": push_time,
        "push_weekday": weekday,
        "constraints": constraints,
        "parse_source": "rules",
        "parse_model": "",
    }


# ---------------------------------------------------------------------------
# AI 解析（优先，失败回退规则）
# ---------------------------------------------------------------------------

_AI_SYSTEM_PROMPT = (
    "你是英语学习内容订阅助手。请把用户的中文或英文订阅需求解析为一个 JSON 对象，只输出 JSON，不要解释。\n"
    "JSON 字段：\n"
    '{"title": "简短标题（≤30 字）", '
    '"topics": ["英文小写主题标签，如 ai, technology, science"], '
    '"keywords": ["必须出现或重点关注的关键词，保留用户原语言"], '
    '"sources": ["用户点名的媒体 / 网站 / 频道名称，没有则为空数组"], '
    '"frequency": "realtime | hourly | daily | weekly", '
    '"push_time": "HH:MM（24 小时制）；未提及则为 null", '
    '"push_weekday": "weekly 时为 0-6（周一=0）；否则为 null", '
    '"constraints": {"levels": ["cet4|cet6|tem4|tem8|ky|toefl|ielts|gre|beginner|intermediate|advanced"], '
    '"max_items": 3, "max_duration_min": 5, "exclude": ["广告"], '
    '"content_types": ["article|video|news|podcast|talk|course|audio"], "language": "en|zh", '
    '"include_summary": true, "include_translation": true}}\n'
    "constraints 只保留用户明确表达或可直接推断的项，没有的字段直接省略；不要编造用户未提到的来源。"
)


def _merge_constraints(*dicts: Any) -> dict:
    merged: dict[str, Any] = {}
    for item in dicts:
        if isinstance(item, dict):
            merged.update(item)
    return merged


def _sanitize_ai_result(parsed: dict, prompt: str, model: str) -> dict | None:
    if not isinstance(parsed, dict):
        return None
    rules = parse_prompt_rules(prompt)
    topics = sanitize_list(parsed.get("topics"), max_items=8, max_len=40, lower=True)
    topics = [re.sub(r"\s+", "-", t) for t in topics]
    keywords = sanitize_list(parsed.get("keywords"), max_items=12, max_len=40)
    keywords = [k for k in keywords if k.lower() not in {t.lower() for t in topics}]
    sources = sanitize_list(parsed.get("sources") or parsed.get("source"), max_items=8, max_len=200)

    frequency = normalize_frequency(parsed.get("frequency")) or rules["frequency"]
    try:
        push_time = normalize_push_time(parsed.get("push_time"))
    except ValueError:
        push_time = None
    if push_time is None and frequency in DEFAULT_PUSH_TIME:
        # 模型没给时间：若频率与规则解析一致则沿用规则识别出的时间，否则用该频率的默认时间
        if rules["frequency"] == frequency and rules.get("push_time"):
            push_time = rules["push_time"]
        else:
            push_time = DEFAULT_PUSH_TIME[frequency]
    if frequency in ("realtime", "hourly") and "push_time" not in parsed:
        push_time = None
    try:
        weekday = normalize_weekday(parsed.get("push_weekday"))
    except ValueError:
        weekday = None
    if frequency == "weekly":
        if weekday is None:
            weekday = 0
    else:
        weekday = None

    ai_constraints = parsed.get("constraints")
    if not isinstance(ai_constraints, dict):
        ai_constraints = {
            key: val
            for key, val in parsed.items()
            if key not in {"title", "topics", "keywords", "sources", "source", "frequency", "push_time", "push_weekday"}
        }
    constraints = sanitize_constraints(_merge_constraints(rules["constraints"], ai_constraints))
    raw_title = parsed.get("title")
    title = str(raw_title).strip()[:80] if isinstance(raw_title, str) and str(raw_title).strip() else _build_title(topics, keywords, prompt)
    if not topics and not keywords:
        topics = rules["topics"]
        keywords = rules["keywords"]

    return {
        "title": title,
        "topics": topics,
        "keywords": keywords,
        "sources": sources,
        "frequency": frequency,
        "push_time": push_time,
        "push_weekday": weekday,
        "constraints": constraints,
        "parse_source": "ai",
        "parse_model": model or "",
    }


def parse_prompt_with_ai(prompt: str, settings: Settings | None = None) -> dict | None:
    """Ask the configured LLM to structure the prompt; return None when unavailable / invalid."""
    settings = settings or get_settings()
    if not settings.ai_enabled:
        return None
    messages = [
        {"role": "system", "content": _AI_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    content = chat_completion(
        settings, messages, temperature=0.1, max_tokens=500, json_mode=True, timeout=20
    )
    parsed = parse_json_object(content)
    if not parsed:
        return None
    return _sanitize_ai_result(parsed, prompt, settings.ai_model or "")


def parse_prompt(prompt: str, *, settings: Settings | None = None, use_ai: bool = True) -> dict:
    """Natural-language → structured conditions. AI first, deterministic rules fallback."""
    text = (prompt or "").strip()
    if use_ai:
        try:
            ai_result = parse_prompt_with_ai(text, settings)
        except Exception:
            ai_result = None
        if ai_result:
            return ai_result
    return parse_prompt_rules(text)


def prompt_to_conditions(parsed: dict) -> dict:
    """Structured conditions payload stored in Subscription.conditions."""
    return {
        "topics": list(parsed.get("topics") or []),
        "keywords": list(parsed.get("keywords") or []),
        "sources": list(parsed.get("sources") or []),
        "constraints": sanitize_constraints(parsed.get("constraints") or {}),
        "parse_source": parsed.get("parse_source") or "rules",
        "parse_model": parsed.get("parse_model") or "",
    }


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------


def serialize_subscription(sub: Subscription) -> dict:
    conditions = sub.conditions if isinstance(sub.conditions, dict) else {}
    return {
        "id": sub.id,
        "type": sub.type,
        "name": sub.name,
        "value": sub.value,
        "frequency": sub.frequency,
        "push_time": sub.push_time,
        "push_weekday": sub.push_weekday,
        "timezone": sub.timezone,
        "status": sub.status,
        "conditions": conditions,
        "topics": list(conditions.get("topics") or []),
        "keywords": list(conditions.get("keywords") or []),
        "sources": list(conditions.get("sources") or []),
        "constraints": conditions.get("constraints") if isinstance(conditions.get("constraints"), dict) else {},
        "parse_source": conditions.get("parse_source") or "manual",
        "parse_model": conditions.get("parse_model") or "",
        "paused_at": iso(sub.paused_at),
        "last_pushed_at": iso(sub.last_pushed_at),
        "created_at": iso(sub.created_at),
        "updated_at": iso(sub.updated_at),
    }
