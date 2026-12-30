"""Phrase usage patterns (用法搭配) for key phrases.

Two layers:
  1. A curated offline table for common exam phrases (works without any AI / network).
  2. Optional LLM enrichment: when an OpenAI-compatible model is configured, phrases without a
     curated entry are sent in batches and the model returns a short usage note such as
     "be used to + doing/n. 习惯于……". Results are cached in data/cache/usage_patterns.json so
     the same phrase is never requested twice.

The usage string is stored on VideoWord.usage_pattern / WordbookEntry.usage_pattern.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from app.config import Settings, get_settings

USAGE_CACHE_VERSION = 1
MAX_USAGE_CHARS = 110
_LOCK = threading.Lock()

# Curated usage patterns. Include the key structure (+ do / + doing / + one's / + sb to do ...) and
# a brief Chinese note. Covers the phrases most frequent in lecture-style / exam listening material.
CURATED_USAGE: dict[str, str] = {
    "be used to": "be used to + doing / n. 习惯于……（to 是介词）｜used to do 表示“过去常常”",
    "used to": "used to + do 过去常常做……｜be / get used to + doing / n. 习惯于……",
    "get used to": "get used to + doing / n. 逐渐习惯于……",
    "look forward to": "look forward to + doing / n. 期待……（to 是介词）",
    "lead to": "lead to + n. / doing 导致；通向（lead sb to do 使某人做……）",
    "want": "want to do sth 想要做某事｜want sb to do sth 想要 / 希望某人做某事｜want doing 需要被做（= need doing，主语多为物）",
    "want to do": "want to do sth 想要做某事（= would like to do sth）｜want sb to do sth 想要某人做某事",
    "want to do sth": "want to do sth 想要做某事｜want sb to do sth 想要 / 希望某人做某事",
    "want sb to do": "want sb to do sth 想要 / 希望某人做某事",
    "would like to": "would like to do sth 想要做某事（比 want 更礼貌）｜would like sb to do sth 希望某人做某事",
    "focus on": "focus on + n. / doing 专注于；把注意力集中在……",
    "rely on": "rely on + n. / sb to do 依赖；依靠",
    "depend on": "depend on + n. / sb to do 取决于；依赖",
    "based on": "be based on + n. 以……为基础（作状语时用 based on …）",
    "adapt to": "adapt (oneself) to + n. / doing 适应……；adapt sth for sth 改写……以供……",
    "cope with": "cope with + n. / doing 应对；处理（困难或问题）",
    "catch up with": "catch up with + sb / sth 赶上；追上",
    "keep track of": "keep track of + n. 记录；掌握……的动态（反义：lose track of）",
    "take over": "take over (sth) 接管；接任｜take over from sb 从某人手中接过来",
    "turn to": "turn to + sb / sth (for help) 向……求助；转向……",
    "turn out": "turn out (to be) + adj. / n. 结果是；原来是｜it turns out that + 从句",
    "wipe out": "wipe out + n. 彻底摧毁；消灭｜be wiped out 被摧毁；被淘汰",
    "make up": "make up + n. 组成；编造；化妆｜be made up of 由……组成",
    "make up for": "make up for + n. / doing 弥补；补偿",
    "make progress": "make progress (in / with sth) 取得进展（progress 不可数，不加 a）",
    "make mistakes": "make mistakes (in sth) 犯错误｜make a mistake 犯一个错误",
    "make a decision": "make a decision (to do / on sth) 做决定",
    "make an effort": "make an effort to do sth 努力做……",
    "make sure": "make sure (that) + 从句 / of + n. 确保；弄清楚",
    "make sense": "make sense 讲得通；有道理｜make sense of + n. 理解……",
    "make use of": "make use of + n. 利用……｜make good use of 好好利用",
    "take part in": "take part in + n. / doing 参加（活动）",
    "take care of": "take care of + n. 照顾；处理｜take care to do 当心做……",
    "take place": "take place 发生；举行（不及物，无被动语态）",
    "take steps": "take steps to do sth 采取措施做……",
    "take action": "take action to do sth 采取行动做……",
    "take advantage of": "take advantage of + n. / doing 利用（机会等）",
    "take into account": "take sth into account / take into account + 从句 把……考虑在内",
    "pay attention to": "pay attention to + n. / doing 注意……（to 是介词）",
    "be interested in": "be interested in + n. / doing 对……感兴趣",
    "be good at": "be good at + n. / doing 擅长……",
    "be afraid of": "be afraid of + n. / doing 害怕……｜be afraid to do 不敢做……",
    "be proud of": "be proud of + n. / doing 为……自豪",
    "be responsible for": "be responsible for + n. / doing 对……负责",
    "be aware of": "be aware of + n. / 从句 意识到；知道",
    "be familiar with": "be familiar with + n. 熟悉……｜be familiar to sb 为某人所熟悉",
    "be similar to": "be similar to + n. 与……相似",
    "be different from": "be different from + n. 与……不同",
    "be willing to": "be willing to + do 愿意做……",
    "be able to": "be able to + do 能够做……（可用于各种时态）",
    "be supposed to": "be supposed to + do 应该；理应；按计划应……",
    "be likely to": "be likely to + do 很可能做……｜it is likely that + 从句",
    "be about to": "be about to + do 即将；正要（不与具体时间状语连用）",
    "be busy with": "be busy with + n. 忙于……｜be busy (in) doing sth 忙着做……",
    "be worth": "be worth + doing / n. 值得做……（主动形式表被动）",
    "be made of": "be made of + 材料 由……制成（看得出原材料）｜be made from 由……制成（看不出）",
    "be made up of": "be made up of + n. 由……组成",
    "be known for": "be known for + n. 因……而出名｜be known as 作为……而闻名",
    "be famous for": "be famous for + n. 因……而著名｜be famous as 作为……而著名",
    "be filled with": "be filled with + n. 充满……",
    "be covered with": "be covered with / by + n. 被……覆盖",
    "be satisfied with": "be satisfied with + n. 对……满意",
    "be worried about": "be worried about + n. / doing 担心……",
    "be excited about": "be excited about + n. / doing 对……感到兴奋",
    "be late for": "be late for + n. 迟到",
    "be ready for": "be ready for + n. 为……做好准备｜be ready to do 准备好做……",
    "look at": "look at + n. 看｜look at sb do / doing 看着某人做……",
    "look for": "look for + n. 寻找",
    "look after": "look after + n. / sb 照顾；照看",
    "look up": "look up + n. 查阅；抬头看｜look up to sb 尊敬某人",
    "look like": "look like + n. 看起来像……",
    "listen to": "listen to + n. / sb do / doing 听……（to 不可省略）",
    "hear from": "hear from + sb 收到某人的来信 / 消息",
    "hear about": "hear about + n. 听说关于……的事",
    "talk about": "talk about + n. / doing 谈论……",
    "think about": "think about + n. / doing 考虑……",
    "think of": "think of + n. / doing 想到；想起｜what do you think of … 你觉得……怎么样",
    "worry about": "worry about + n. / doing 担心……（= be worried about）",
    "care about": "care about + n. / 从句 关心；在乎",
    "learn from": "learn from + sb / sth 向……学习；从……中吸取教训",
    "learn about": "learn about + n. 了解；学习关于……",
    "warn about": "warn (sb) about / of + n. 警告（某人）注意……｜warn sb not to do 告诫某人不要做……",
    "remind of": "remind sb of + n. 使某人想起……｜remind sb to do 提醒某人做……",
    "prevent from": "prevent / stop / keep sb from doing 阻止某人做……",
    "protect from": "protect sb / sth from + n. / doing 保护……免受……",
    "succeed in": "succeed in + n. / doing 成功做到……",
    "insist on": "insist on + n. / doing 坚持要求；坚持认为",
    "give up": "give up + n. / doing 放弃……｜give up on sb 对某人不再抱希望",
    "put off": "put off + n. / doing 推迟……",
    "keep on": "keep on + doing 继续 / 反复做……",
    "carry on": "carry on (with) + n. / doing 继续进行……",
    "go on": "go on + doing 继续做同一件事｜go on to do 接着做另一件事",
    "give in": "give in (to sb / sth) 屈服；让步",
    "break down": "break down 出故障；（人）崩溃；分解｜break down + n. 把……分解",
    "bring about": "bring about + n. 带来；导致",
    "come up with": "come up with + n. 想出；提出（主意、方案）",
    "come across": "come across + n. 偶然遇到；碰见｜come across as 给人的印象是……",
    "deal with": "deal with + n. / 从句 处理；应对；涉及",
    "depend upon": "depend upon + n. / sb to do 取决于；依靠",
    "account for": "account for + n. 解释；占（比例）",
    "result in": "result in + n. 导致；造成（结果）｜result from 由……引起",
    "belong to": "belong to + n. 属于（不及物，无被动语态，不用进行时）",
    "consist of": "consist of + n. 由……组成（不用被动语态）",
    "refer to": "refer to + n. / doing 提到；指的是；查阅；参考",
    "point out": "point out + n. / that 从句 指出",
    "figure out": "figure out + n. / 从句 弄明白；想出",
    "find out": "find out + n. / 从句 查明；发现",
    "carry out": "carry out + n. 执行；实施（计划、实验等）",
    "set up": "set up + n. 建立；创办；设置",
    "set out": "set out to do 着手做……；set out for 出发前往……",
    "put up with": "put up with + n. / doing 忍受；容忍",
    "run out of": "run out of + n. 用完；耗尽｜run out 用完（主语为物）",
    "be short of": "be short of + n. 缺少……",
    "in addition to": "in addition to + n. / doing 除……之外（还）",
    "instead of": "instead of + n. / doing 代替；而不是……",
    "because of": "because of + n. / doing 因为……（后接名词性成分）",
    "according to": "according to + n. 根据；按照",
    "thanks to": "thanks to + n. / doing 多亏；由于",
    "due to": "due to + n. / doing 由于；因为",
    "in spite of": "in spite of + n. / doing 尽管……",
    "in terms of": "in terms of + n. 就……而言；在……方面",
    "in front of": "in front of + n. 在……前面（外部）｜in the front of 在……前部（内部）",
    "in charge of": "in charge of + n. 负责；主管｜in the charge of 由……负责",
    "on behalf of": "on behalf of + n. 代表……",
    "with the help of": "with the help of + n. 在……的帮助下",
    "as a result of": "as a result of + n. / doing 由于……的结果",
    "as well as": "as well as + n. / doing 以及；除……之外（还）；连接主语时谓语看前者",
    "along with": "along with + n. 连同；与……一起（连接主语时谓语看前者）",
    "such as": "such as + n. / doing 例如（后接名词或动名词，不接完整句子）",
    "so as to": "so as to + do 以便；为了（不放句首）｜so … as to do 如此……以至于",
    "in order to": "in order to + do 为了……｜in order that + 从句",
    "too ... to": "too + adj. / adv. + to do 太……而不能……",
    "so ... that": "so + adj. / adv. + that 从句 如此……以至于……",
    "such ... that": "such + (a / an) + adj. + n. + that 从句 如此……以至于……",
    "not only": "not only … but also … 不仅……而且……（连接主语时谓语就近一致）",
    "not until": "not … until … 直到……才……｜倒装：Not until … did + 主语 + do",
    "even though": "even though / even if + 从句 即使；尽管（不能用 but 连用）",
    "as long as": "as long as + 从句 只要……",
    "as soon as": "as soon as + 从句 一……就……",
    "as if": "as if / as though + 从句 / to do 好像；仿佛",
    "in other words": "in other words 换句话说（后接句子，作插入语）",
    "in fact": "in fact 事实上（作插入语）",
    "for example": "for example 例如（作插入语，后接句子或例子）",
    "from time to time": "from time to time 不时；偶尔（作状语）",
    "at a time": "at a time 每次；一次｜at one time 曾经；一度",
    "at least": "at least + 数量 / 从句 至少；起码",
    "more than": "more than + 数量 / adj. 超过；不仅仅是",
    "up to": "up to + 数量 多达｜up to + 时间 直到｜be up to sb to do 由某人决定",
    "right now": "right now 现在；立刻（用于一般现在时 / 进行时）",
    "in turn": "in turn 反过来；依次；轮流",
    "a sense of": "a sense of + n. 一种……感（a sense of responsibility 责任感）",
    "a lot of": "a lot of + 可数复数 / 不可数名词 许多",
    "lots of": "lots of + 可数复数 / 不可数名词 许多",
    "plenty of": "plenty of + 可数复数 / 不可数名词 充足的；大量的",
    "a number of": "a number of + 复数名词 许多（谓语用复数）｜the number of … 的数目（谓语用单数）",
    "the number of": "the number of + 复数名词 ……的数量（谓语用单数）",
    "millions of": "millions of + 复数名词 数以百万计的",
    "thousands of": "thousands of + 复数名词 成千上万的",
    "side effect": "side effect (of / on sth) ……的副作用；附带影响｜have side effects 有副作用",
    "pay for": "pay for + n. 为……付款；为……付出代价",
    "spend time": "spend time (in) doing sth / on sth 花时间做某事",
    "spend ... doing": "spend + 时间 / 金钱 + (in) doing sth 花……做某事",
    "waste time": "waste time (in) doing sth / on sth 浪费时间做某事",
    "save time": "save time 节省时间｜save sb some time 为某人省时间",
    "at times": "at times 有时；间或",
    "in time": "in time (for sth / to do sth) 及时｜in time 迟早",
    "on time": "on time 准时；按时",
    "by the way": "by the way 顺便说一下（作插入语）",
    "on the way": "on the way (to + 地点) 在去……的路上；即将到来",
    "in the way": "in the way 挡路；妨碍｜in a way 在某种程度上",
    "all the way": "all the way 一路上；一直；完全",
    "ever since": "ever since + 过去时间点 / 从句 自从……以来（主句常用完成时）",
    "no longer": "no longer + 动词 不再……（= not … any longer）",
    "no more": "no more + n. 不再有……｜no more than 仅仅；不超过",
    "not any more": "not … any more 不再……",
    "think of ... as": "think of A as B 把 A 看作 B｜regard / treat / view A as B",
    "regard ... as": "regard A as B 把 A 看作 B（常用于被动 be regarded as）",
    "describe ... as": "describe A as B 把 A 描述为 B",
    "provide ... with": "provide sb with sth = provide sth for sb 为某人提供某物",
    "compare ... with": "compare A with B 把 A 与 B 比较｜compare A to B 把 A 比作 B",
    "prevent ... from": "prevent / stop / keep sb from doing sth 阻止某人做某事",
    "remind ... of": "remind sb of sth 使某人想起某事｜remind sb to do sth 提醒某人做某事",
    "stop ... from": "stop sb (from) doing sth 阻止某人做某事",
    "keep ... from": "keep sb / sth from doing sth 阻止……做某事；使……免于",
    "have difficulty": "have difficulty / trouble (in) doing sth 做某事有困难",
    "it takes": "it takes (sb) + 时间 + to do sth 做某事花费（某人）多少时间",
    "there is no": "there is no + n. / doing 没有……｜there is no point in doing 做……没有意义",
    "come from": "come from + 地点 / n. 来自；源于｜come from a family of … 出身于……家庭",
    "grow up": "grow up 长大（不及物，无被动语态）｜grow up to be … 长大后成为……",
    "stand for": "stand for + n. 代表；象征；主张；容忍（多用于否定句）",
    "daily life": "daily life 日常生活（不可数）｜in daily life 在日常生活中",
    "in the real world": "in the real world 在现实世界中（作状语或后置定语）",
    "crash course": "crash course (in sth) 速成课；强化课程｜a crash course in English",
    "artificial intelligence": "artificial intelligence (AI) 人工智能（不可数）；an AI application 一项 AI 应用",
    "neural network": "neural network 神经网络｜a neural network for … 用于……的神经网络",
    "animal experiment": "animal experiment(s) 动物实验｜do / carry out experiments on animals 用动物做实验",
    "sea level": "sea level 海平面（不可数）｜rise above sea level 高出海平面",
    "sea floor": "sea floor 海底（= ocean floor）｜on the sea floor 在海底",
    "modern history": "modern history 近代史；现代史（不可数）",
    "ancient greek": "Ancient Greek 古希腊语；古希腊的（专有名词，首字母大写）",
    "monsoon rain": "monsoon rain 季风降雨（不可数）｜the monsoon rains 季风雨季",
    "mind reader": "mind reader 会读心术的人｜be a mind reader 能看穿别人心思",
    "commit suicide": "commit suicide 自杀（固定搭配，不加冠词）｜commit a crime 犯罪",
    "set back": "set back + n. 推迟；延误；使受挫｜set sb back + 金额 使某人花费……",
    "side by side": "side by side 并排地；并肩地（作状语）",
    "come out": "come out 出来；出版；结果是；公开｜come out of + n. 从……出来",
    "far from": "far from + n. / adj. 远非；远不及；离……很远",
    "on top of": "on top of + n. 在……上面；除此之外（还）；掌控",
    "on the other hand": "on the other hand 另一方面（常与 on the one hand 连用）",
    "as well": "as well 也；还（放在句末）｜as well as + n. / doing 以及",
    "as a whole": "as a whole 总体上；作为一个整体",
    "hand in hand": "hand in hand 手拉手；密切关联（常接 with）",
    "in hand": "in hand 在手头；在掌控中；正在进行中",
    "at all": "at all 根本；完全（多用于否定句、疑问句或条件句）",
    "play a role in": "play a role in + n. / doing 在……中起作用｜play an important role in 在……中起重要作用",
}


def normalize_key(term: str | None) -> str:
    return " ".join((term or "").strip().lower().split())


def curated_usage(term: str | None) -> str | None:
    key = normalize_key(term)
    if not key:
        return None
    if key in CURATED_USAGE:
        return CURATED_USAGE[key]
    return None


def _cache_path(settings: Settings) -> Path:
    return settings.data_path / "cache" / "usage_patterns.json"


def _load_cache(settings: Settings) -> dict:
    path = _cache_path(settings)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), dict):
            return data["items"]
    except Exception:
        pass
    return {}


def _save_cache(settings: Settings, items: dict) -> None:
    path = _cache_path(settings)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": USAGE_CACHE_VERSION, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _clean_usage(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", value).strip().strip('"“”')
    text = re.sub(r"^(用法|usage)\s*[:：]\s*", "", text, flags=re.I)
    if len(text) < 4:
        return None
    return text[:MAX_USAGE_CHARS]


_USAGE_SYSTEM_PROMPT = (
    "你是一名英语学习词典的短语编辑。请为给定的英语短语 / 搭配分别写一条简明的“用法搭配”提示，给中文英语学习者看。\n"
    "要求：\n"
    "1. 用「结构 + 中文说明」的格式，必须写出关键结构，例如：be used to + doing/n. 习惯于……（to 是介词）；"
    "take over (sth) 接管；have sth done 让某事被做；stop sb from doing 阻止某人做……。\n"
    "2. 如果短语有易混结构或常见搭配，用「｜」补充对比，例如 used to do 与 be used to doing。\n"
    "3. 每条不超过 80 个字，中文说明，结构部分用英文。不要写例句，不要写短语本身的重音或音标。\n"
    "4. 如果给出的不是固定短语，就按它在句中的常见搭配给出用法。\n"
    "只返回 JSON 对象，不要 markdown、不要解释：{\"items\": [{\"term\": \"原样返回短语\", \"usage\": \"用法提示\"}]}。"
)


def _parse_json_object(content: str) -> dict | None:
    if not content:
        return None
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None


def ai_generate_usage(terms: list[str], settings: Settings) -> dict[str, str]:
    """Ask the configured model for usage notes. Returns {normalized_term: usage}; {} on failure."""
    if not settings.ai_enabled or not terms:
        return {}
    import httpx

    endpoint = settings.ai_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.ai_api_key}", "Content-Type": "application/json"}
    payload = {
        "model": settings.ai_model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": _USAGE_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps({"phrases": terms}, ensure_ascii=False)},
        ],
    }
    timeout = max(settings.translate_timeout_seconds * 4, 30)
    content = None
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                endpoint,
                headers=headers,
                json={**payload, "response_format": {"type": "json_object"}, "enable_thinking": False},
            )
            if resp.status_code in (400, 422):
                resp = client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, list):
                content = "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
    except Exception:
        return {}
    parsed = _parse_json_object(str(content or ""))
    if not parsed:
        return {}
    raw_items = parsed.get("items")
    if not isinstance(raw_items, list):
        return {}
    wanted = {normalize_key(t): t for t in terms}
    out: dict[str, str] = {}
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        key = normalize_key(entry.get("term"))
        if key not in wanted:
            # Models sometimes return the phrase slightly normalized; accept a unique fuzzy match.
            candidates = [k for k in wanted if k and (k in key or key in k)]
            if len(candidates) != 1:
                continue
            key = candidates[0]
        usage = _clean_usage(entry.get("usage"))
        if usage:
            out[key] = usage
    return out


def enrich_usage(items: list[dict], settings: Settings | None = None, *, max_batch: int = 12, allow_ai: bool = True) -> int:
    """Fill item['usage_pattern'] for phrase items from the curated table, cache, or the model."""
    settings = settings or get_settings()
    filled = 0
    pending: list[str] = []
    cache: dict | None = None
    with _LOCK:
        for item in items:
            if item.get("item_type") != "phrase":
                continue
            if item.get("usage_pattern"):
                filled += 1
                continue
            key = normalize_key(item.get("term"))
            curated = curated_usage(key)
            if curated:
                item["usage_pattern"] = curated
                filled += 1
                continue
            if cache is None:
                cache = _load_cache(settings)
            cached = cache.get(key)
            if isinstance(cached, dict) and cached.get("usage"):
                item["usage_pattern"] = _clean_usage(cached["usage"])
                filled += 1
                continue
            if key and key not in pending:
                pending.append(key)
        if pending and allow_ai and settings.ai_enabled:
            # Preserve original display terms for the model.
            display = {normalize_key(it.get("term")): it.get("term") for it in items if it.get("item_type") == "phrase"}
            fresh: dict[str, str] = {}
            for start in range(0, len(pending), max_batch):
                batch = pending[start : start + max_batch]
                result = ai_generate_usage([display.get(k, k) for k in batch], settings)
                for k, usage in result.items():
                    cache[k] = {"usage": usage, "source": "ai", "model": settings.ai_model}
                    fresh[k] = usage
            if fresh:
                _save_cache(settings, cache)
            for item in items:
                if item.get("item_type") != "phrase" or item.get("usage_pattern"):
                    continue
                key = normalize_key(item.get("term"))
                if key in fresh:
                    item["usage_pattern"] = fresh[key]
                    filled += 1
    return filled


def lookup_cached_usage(term: str, settings: Settings | None = None) -> str | None:
    settings = settings or get_settings()
    curated = curated_usage(term)
    if curated:
        return curated
    cached = _load_cache(settings).get(normalize_key(term))
    if isinstance(cached, dict):
        return _clean_usage(cached.get("usage"))
    return None
