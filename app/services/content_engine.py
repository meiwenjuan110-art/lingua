"""AI Content Engine（智能内容引擎）：采集 → 清洗 → 去重 → 分类/难度/摘要/时长 → 入库。

对应 LINGUA 产品设计 §4.2 的最小可用后端流水线：

- 采集：``ingest_text``（粘贴纯文本）/ ``ingest_url``（网页文章，自动识别 RSS/Atom）/
  ``ingest_rss``（RSS/Atom 订阅源）。网络访问只用 Python 标准库（urllib + xml.etree）；
  真正的网络请求集中在 ``default_fetcher``，测试可 monkeypatch 或通过 ``fetcher`` 注入。
- 清洗：``extract_html`` 基于 html.parser 去掉 script/style/nav/footer 等，优先取 <article>/<main>。
- 去重：URL 规范化 ``normalize_url`` + 正文/标题 SHA-256 哈希 ``content_hashes``；
  命中时返回已有记录（``IngestOutcome.duplicate = True``）。
- 理解：规则关键词词典分类 ``classify_topic``、CEFR-like 难度 ``assess_difficulty``、
  摘要 ``summarize``（可选 ``app.services.ai.chat_completion``，未配置/失败自动回退规则摘要）、
  阅读时长 ``estimate_reading_time``（约 200 词/分钟）。
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import math
import re
import socket
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Content, iso, new_id
from app.services.ai import chat_completion
from app.services.textutil import CJK_RE, tokenize_words

logger = logging.getLogger("lingua.content_engine")

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

USER_AGENT = "Mozilla/5.0 (compatible; LINGUA-ContentBot/1.0)"
DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_BYTES = 2_000_000
MAX_BODY_LENGTH = 50_000
MAX_IMPORT_TEXT_LENGTH = 50_000
MAX_TITLE_LENGTH = 300
READING_WPM = 200

TOPIC_LABELS: dict[str, str] = {
    "ai": "人工智能",
    "technology": "科技",
    "health": "健康",
    "environment": "环境",
    "business": "商业",
    "education": "教育",
    "culture": "文化",
    "sports": "体育",
    "travel": "旅行",
    "lifestyle": "生活方式",
    "politics": "时政",
    "science": "科学",
    "general": "综合",
}
GENERAL_TOPIC = "general"
_TOPIC_ORDER = [k for k in TOPIC_LABELS if k != GENERAL_TOPIC]

# 规则关键词词典（英文词按整词匹配、词组按边界匹配，中文按子串计数；标题命中权重 ×3）
TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ai": (
        "artificial intelligence", "machine learning", "deep learning", "neural network", "neural networks",
        "large language model", "large language models", "language model", "language models", "generative ai",
        "chatgpt", "openai", "anthropic", "deepmind", "chatbot", "chatbots", "llm", "llms", "agi", "copilot",
        "ai", "人工智能", "大模型", "机器学习", "深度学习",
    ),
    "technology": (
        "technology", "tech", "software", "hardware", "computer", "computers", "internet", "smartphone",
        "smartphones", "cybersecurity", "cyber", "hacker", "hackers", "robotics", "robot", "robots", "chip",
        "chips", "semiconductor", "semiconductors", "cloud computing", "algorithm", "algorithms",
        "programming", "developer", "developers", "app", "apps", "startup", "startups", "silicon", "device",
        "devices", "platform", "data center", "quantum computing", "5g", "6g", "科技", "芯片", "互联网",
    ),
    "health": (
        "health", "medical", "medicine", "doctor", "doctors", "hospital", "disease", "patient", "patients",
        "vaccine", "vaccines", "virus", "cancer", "drug", "drugs", "mental health", "sleep", "nutrition",
        "diet", "exercise", "fitness", "therapy", "surgery", "symptom", "symptoms", "public health",
        "wellness", "brain", "健康", "医疗", "疾病", "疫苗",
    ),
    "environment": (
        "environment", "environmental", "climate", "climate change", "global warming", "pollution", "carbon",
        "emissions", "renewable", "solar", "wind power", "recycling", "sustainability", "sustainable",
        "wildlife", "ecosystem", "biodiversity", "ocean", "deforestation", "greenhouse", "conservation",
        "climate", "环境", "气候", "污染", "碳", "环保",
    ),
    "business": (
        "business", "company", "companies", "market", "markets", "economy", "economic", "trade", "stock",
        "stocks", "investment", "investor", "investors", "revenue", "profit", "merger", "acquisition", "ceo",
        "ipo", "tariff", "tariffs", "retail", "consumer", "consumers", "bank", "banks", "banking", "finance",
        "financial", "inflation", "gdp", "export", "exports", "imports", "supply chain", "entrepreneur",
        "earnings", "sales", "商业", "经济", "市场", "企业", "金融",
    ),
    "education": (
        "education", "school", "schools", "student", "students", "teacher", "teachers", "university",
        "universities", "college", "classroom", "curriculum", "exam", "exams", "learning", "literacy",
        "scholarship", "homework", "campus", "academic", "教育", "学校", "学生", "大学", "考试",
    ),
    "culture": (
        "culture", "cultural", "art", "arts", "museum", "museums", "music", "musician", "film", "films",
        "movie", "movies", "book", "books", "novel", "author", "theater", "theatre", "festival", "tradition",
        "heritage", "history", "historical", "painting", "exhibition", "literature", "poetry", "design",
        "photography", "文化", "艺术", "电影", "音乐", "文学",
    ),
    "sports": (
        "sports", "sport", "football", "soccer", "basketball", "tennis", "baseball", "cricket", "olympic",
        "olympics", "championship", "tournament", "athlete", "athletes", "coach", "league", "marathon",
        "swimming", "cycling", "golf", "fifa", "nba", "体育", "足球", "篮球", "奥运", "比赛",
    ),
    "travel": (
        "travel", "tourism", "tourist", "tourists", "destination", "destinations", "hotel", "hotels",
        "airline", "airlines", "flight", "flights", "airport", "vacation", "journey", "trip", "backpacking",
        "beach", "island", "adventure", "railway", "visa", "itinerary", "旅游", "旅行", "景点", "酒店",
    ),
    "lifestyle": (
        "lifestyle", "food", "recipe", "recipes", "cooking", "fashion", "parenting", "relationship",
        "hobby", "hobbies", "gardening", "minimalism", "productivity", "habit", "habits", "coffee", "pet",
        "pets", "wedding", "interior", "生活方式", "美食", "时尚", "习惯",
    ),
    "politics": (
        "politics", "political", "government", "governments", "election", "elections", "policy", "parliament",
        "senate", "congress", "president", "minister", "supreme court", "diplomacy", "diplomatic",
        "sanctions", "treaty", "legislation", "时政", "政府", "选举", "政策",
    ),
    "science": (
        "science", "scientist", "scientists", "research", "study", "studies", "experiment", "experiments",
        "physics", "chemistry", "biology", "astronomy", "space", "nasa", "planet", "planets", "discovery",
        "genome", "dna", "fossil", "fossils", "quantum", "telescope", "mars", "moon", "spacecraft",
        "laboratory", "scientific", "科学", "研究", "实验", "太空", "宇宙",
    ),
}

DIFFICULTY_LEVELS = ("A2", "B1", "B2", "C1")

_BOILERPLATE_RE = re.compile(
    r"^(advertisement|sponsored|share (this|on|via)[^.!?]*|share:|subscribe[^.!?]{0,40}|sign (up|in)[^.!?]{0,40}|"
    r"log ?in|newsletter|cookie[s]?[^.!?]{0,40}|accept (all )?cookies|all rights reserved\.?|"
    r"related (articles?|stories|posts)|read more[^.!?]{0,20}|click here[^.!?]{0,20}|follow us[^.!?]{0,30}|"
    r"skip to (main )?content|privacy policy|terms of (service|use)|"
    r"广告|登录|注册|分享到[^。！？]{0,20}|相关阅读|阅读原文|返回顶部|扫码关注|版权所有)$",
    re.I,
)


# ---------------------------------------------------------------------------
# 异常 / 数据结构
# ---------------------------------------------------------------------------


class FetchError(RuntimeError):
    """抓取失败（网络 / HTTP / 链接校验）。

    ``retryable=True`` 表示临时性网络错误（超时、连接失败、5xx、429），调用方可以稍后重试；
    ``retryable=False`` 且 ``status_code`` 为空表示链接本身不合法（协议、内网地址等）；
    ``retryable=False`` 且带有 ``status_code`` 表示目标站点返回了 4xx 等不可重试的 HTTP 错误。
    """

    def __init__(self, message: str, *, retryable: bool = True, status_code: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class FeedParseError(ValueError):
    """RSS / Atom 内容无法解析。"""


@dataclass
class FetchedResource:
    url: str
    final_url: str
    content_type: str
    text: str


@dataclass
class ParsedArticle:
    title: str
    text: str


@dataclass
class FeedEntry:
    title: str
    link: str | None
    text: str
    published_at: datetime | None = None
    author: str | None = None


@dataclass
class IngestOutcome:
    content: Content
    duplicate: bool = False


@dataclass
class IngestBatch:
    kind: str  # text | url | rss
    outcomes: list[IngestOutcome] = field(default_factory=list)
    feed_title: str | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def created(self) -> int:
        return sum(1 for o in self.outcomes if not o.duplicate)

    @property
    def duplicates(self) -> int:
        return sum(1 for o in self.outcomes if o.duplicate)


# ---------------------------------------------------------------------------
# 链接校验与抓取（urllib）
# ---------------------------------------------------------------------------

_ALLOWED_SCHEMES = ("http", "https")
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


def _is_private_host(host: str) -> bool:
    h = (host or "").strip().lower().strip("[]").rstrip(".")
    if not h:
        return True
    if h in _BLOCKED_HOSTS or h.endswith((".local", ".internal", ".localhost", ".home.arpa")):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return bool(
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified
    )


def validate_http_url(url: str) -> str:
    """校验用户提交的抓取链接：仅 http/https，且不允许本机 / 内网地址（防 SSRF）。"""
    text = (url or "").strip()
    if not text:
        raise FetchError("链接不能为空", retryable=False)
    if any(ch.isspace() for ch in text):
        raise FetchError("链接不能包含空白字符", retryable=False)
    try:
        parts = urlsplit(text)
        host = parts.hostname
    except ValueError as exc:
        raise FetchError("链接格式不正确", retryable=False) from exc
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        raise FetchError("仅支持 http / https 链接", retryable=False)
    if not host:
        raise FetchError("链接格式不正确", retryable=False)
    if _is_private_host(host):
        raise FetchError("不允许抓取本机或内网地址", retryable=False)
    return text


def _decode_body(raw: bytes, content_type: str) -> str:
    charset = None
    match = re.search(r"charset=[\"']?([\w\-]+)", content_type or "", re.I)
    if match:
        charset = match.group(1)
    if not charset:
        head = raw[:4096].decode("ascii", errors="ignore")
        match = re.search(r"<meta[^>]+charset=[\"']?([\w\-]+)", head, re.I)
        if match:
            charset = match.group(1)
    for enc in (charset, "utf-8", "gb18030"):
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def default_fetcher(url: str, *, timeout: float = DEFAULT_TIMEOUT, max_bytes: int = DEFAULT_MAX_BYTES) -> FetchedResource:
    """用标准库 urllib 抓取 URL（GET），不跟随非 http(s) 重定向，失败抛 ``FetchError``。"""
    validate_http_url(url)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml,application/rss+xml,application/atom+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en,zh-CN;q=0.8",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            final_url = resp.geturl() or url
            content_type = resp.headers.get("Content-Type", "") or ""
    except urllib.error.HTTPError as exc:
        retryable = exc.code >= 500 or exc.code in (408, 425, 429)
        raise FetchError(f"目标站点返回 HTTP {exc.code}", retryable=retryable, status_code=exc.code) from exc
    except urllib.error.URLError as exc:
        raise FetchError(f"无法连接目标站点：{exc.reason}", retryable=True) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise FetchError("抓取超时", retryable=True) from exc
    except OSError as exc:
        raise FetchError(f"网络错误：{exc}", retryable=True) from exc
    truncated = len(raw) > max_bytes
    if truncated:
        raw = raw[:max_bytes]
    return FetchedResource(url=url, final_url=final_url, content_type=content_type, text=_decode_body(raw, content_type))


def fetch_url(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    fetcher: Callable[..., FetchedResource] | None = None,
) -> FetchedResource:
    """校验后抓取；``fetcher`` / 模块级 ``default_fetcher`` 可替换，便于离线测试。"""
    validate_http_url(url)
    fn = fetcher or default_fetcher
    return fn(url, timeout=timeout, max_bytes=max_bytes)


def looks_like_feed(text: str, content_type: str = "") -> bool:
    ct = (content_type or "").lower()
    if any(key in ct for key in ("rss", "atom", "xml")):
        return True
    head = (text or "").lstrip("\ufeff \t\r\n")[:600].lower()
    if head.startswith(("<?xml", "<rss", "<feed")):
        return True
    return "<rss" in head[:200] or "<feed" in head[:200]


def _looks_like_html_doc(text: str) -> bool:
    head = (text or "").lstrip("\ufeff \t\r\n")[:600].lower()
    return head.startswith("<!doctype html") or "<html" in head[:200] or "<body" in head[:400]


def _is_feed_response(res: FetchedResource) -> bool:
    ct = (res.content_type or "").lower()
    head = (res.text or "").lstrip("\ufeff \t\r\n")[:600].lower()
    if "html" in ct and (head.startswith("<!doctype html") or "<html" in head[:200]):
        return False
    if looks_like_feed(res.text, ct):
        return True
    return False


# ---------------------------------------------------------------------------
# URL 规范化 / 去重哈希
# ---------------------------------------------------------------------------

_TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "yclid", "spm", "ref", "ref_src",
    "ref_url", "from", "share", "share_source", "share_from", "_hsenc", "_hsmi", "mkt_tok", "trk", "scid",
    "cmpid", "ncid", "sr_share",
}
_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_url(url: str | None) -> str | None:
    """规范化 URL 作为去重键：小写 scheme/host、去 www.、去默认端口、去 fragment、
    去追踪参数、查询参数排序、去重复斜杠与末尾斜杠。无法解析时返回 None。"""
    text = (url or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    if port is None or port == _DEFAULT_PORTS.get(scheme):
        netloc = host
    else:
        netloc = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "")
    if len(path) > 1:
        path = path.rstrip("/")
    if path == "/":
        path = ""
    pairs = []
    for key, value in parse_qsl(parts.query, keep_blank_values=False):
        lower = key.lower()
        if lower.startswith("utm_") or lower in _TRACKING_PARAMS:
            continue
        pairs.append((key, value))
    pairs.sort()
    return urlunsplit((scheme, netloc, path, urlencode(pairs), ""))


def _norm_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def content_hashes(title: str, body: str) -> dict[str, str]:
    """title_hash / body_hash（32 位十六进制）与 content_hash（64 位，标题+正文联合哈希）。"""
    nt, nb = _norm_text(title), _norm_text(body)
    return {
        "title_hash": _sha256(nt)[:32],
        "body_hash": _sha256(nb)[:32],
        "content_hash": _sha256(nt + "\n" + nb),
    }


def find_duplicate(
    db: Session,
    *,
    url_key: str | None = None,
    title: str = "",
    content_hash: str = "",
    body_hash: str = "",
    title_hash: str = "",
) -> Content | None:
    """按 规范化 URL → 标题+正文哈希 → 正文哈希 → 标题哈希（标题需 ≥10 字符）依次查重。"""
    if url_key:
        hit = db.query(Content).filter(Content.url_key == url_key).first()
        if hit is not None:
            return hit
    if content_hash:
        hit = db.query(Content).filter(Content.content_hash == content_hash).first()
        if hit is not None:
            return hit
    if body_hash:
        hit = db.query(Content).filter(Content.body_hash == body_hash).first()
        if hit is not None:
            return hit
    if title_hash and len(_norm_text(title)) >= 10:
        hit = db.query(Content).filter(Content.title_hash == title_hash).first()
        if hit is not None:
            return hit
    return None


# ---------------------------------------------------------------------------
# HTML 清洗（html.parser）
# ---------------------------------------------------------------------------

_SKIP_TAGS = {
    "script", "style", "noscript", "template", "svg", "canvas", "iframe", "form", "nav", "header", "footer",
    "aside", "button", "select", "option", "textarea", "head", "menu", "dialog",
}
_BLOCK_TAGS = {
    "p", "div", "br", "hr", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "article", "section",
    "main", "blockquote", "pre", "tr", "td", "th", "table", "figure", "figcaption", "dt", "dd", "details",
    "summary", "address",
}


class _ArticleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._title_depth = 0
        self._in_h1 = 0
        self._h1_done = False
        self._article_depth = 0
        self._body_depth = 0
        self._main_depth = 0
        self.title_parts: list[str] = []
        self.og_title: str = ""
        self.h1_parts: list[str] = []
        self.article_parts: list[str] = []
        self.main_parts: list[str] = []
        self.body_parts: list[str] = []
        self.all_parts: list[str] = []

    def _emit_newline(self) -> None:
        # 仅向「当前确实处于该容器内」的缓冲区补换行；否则（如没有 <body> 的 HTML 片段）
        # body_parts 会只剩换行符，导致正文回退到 all_parts 的逻辑失效。
        if self._article_depth:
            self.article_parts.append("\n")
        if self._main_depth:
            self.main_parts.append("\n")
        if self._body_depth:
            self.body_parts.append("\n")
        self.all_parts.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            prop = (attr_map.get("property") or attr_map.get("name") or "").lower()
            if prop in ("og:title", "twitter:title") and attr_map.get("content") and not self.og_title:
                self.og_title = attr_map["content"]
            return
        if tag == "title":
            self._title_depth += 1
            return
        if tag in _SKIP_TAGS:
            if tag != "br":
                self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "h1":
            self._in_h1 += 1
        if tag == "article":
            self._article_depth += 1
        if tag == "main":
            self._main_depth += 1
        if tag == "body":
            self._body_depth += 1
        if tag in _BLOCK_TAGS:
            self._emit_newline()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("br", "hr"):
            if not self._skip_depth:
                self._emit_newline()
            return
        # <meta .../> 等自闭合标签
        self.handle_starttag(tag, attrs)
        if tag not in ("meta", "title") and tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._title_depth = max(0, self._title_depth - 1)
            return
        if tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            self._emit_newline()
            return
        if self._skip_depth:
            return
        if tag == "h1":
            self._in_h1 = max(0, self._in_h1 - 1)
            if self._in_h1 == 0:
                self._h1_done = True
        if tag == "article":
            self._article_depth = max(0, self._article_depth - 1)
        if tag == "main":
            self._main_depth = max(0, self._main_depth - 1)
        if tag == "body":
            self._body_depth = max(0, self._body_depth - 1)
        if tag in _BLOCK_TAGS:
            self._emit_newline()

    def handle_data(self, data: str) -> None:
        if self._title_depth:
            self.title_parts.append(data)
        if self._skip_depth:
            return
        if self._in_h1 and not self._h1_done:
            self.h1_parts.append(data)
        if self._article_depth:
            self.article_parts.append(data)
        if self._main_depth:
            self.main_parts.append(data)
        if self._body_depth:
            self.body_parts.append(data)
        self.all_parts.append(data)


def _clean_extracted_text(parts: list[str]) -> str:
    raw = "".join(parts).replace("\r", "\n").replace("\u00a0", " ").replace("\u200b", "")
    lines: list[str] = []
    seen: set[str] = set()
    for line in raw.split("\n"):
        cleaned = re.sub(r"[ \t\f\v]+", " ", line).strip()
        if not cleaned:
            continue
        if not re.search(r"[A-Za-z0-9\u3400-\u4dbf\u4e00-\u9fff]", cleaned):
            continue
        if len(cleaned) <= 80 and _BOILERPLATE_RE.match(cleaned):
            continue
        if cleaned in seen:
            continue
        seen.add(cleaned)
        lines.append(cleaned)
    return "\n".join(lines).strip()


def _clean_title_text(value: str | None) -> str:
    text = re.sub(r"\s+", " ", (value or "").replace("\u200b", "")).strip()
    text = re.sub(r"^[#*\-\s>]+", "", text)
    text = text.strip("*_`\"'“”‘’ ").strip()
    if len(text) > MAX_TITLE_LENGTH:
        text = text[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
    return text


def extract_html(html: str, url: str | None = None) -> ParsedArticle:
    """从网页 HTML 中抽正文与标题（简单启发式）：

    - 跳过 script / style / nav / header / footer / aside / form 等噪声标签；
    - 正文优先 <article>，其次 <main>，再次 <body>，都没有时用整页文本（长度 ≥ 80 字符才采用前一级）；
    - 标题优先 og:title / twitter:title，其次 <title>、<h1>，最后取正文首行。
    """
    _ = url  # 预留：相对链接解析
    parser = _ArticleParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:  # HTMLParser 对畸形 HTML 很宽容，这里仅兜底
        logger.debug("html parse fallback", exc_info=True)

    article_text = _clean_extracted_text(parser.article_parts)
    main_text = _clean_extracted_text(parser.main_parts)
    body_text = _clean_extracted_text(parser.body_parts or parser.all_parts)
    text = ""
    for candidate in (article_text, main_text, body_text):
        if len(candidate) >= 80:
            text = candidate
            break
    if not text:
        text = article_text or main_text or body_text

    title = ""
    for candidate in (
        parser.og_title,
        "".join(parser.title_parts),
        "".join(parser.h1_parts),
    ):
        cleaned = _clean_title_text(candidate)
        if cleaned:
            title = cleaned
            break
    if not title and text:
        title = derive_title(text)
    return ParsedArticle(title=title, text=text)


# ---------------------------------------------------------------------------
# RSS / Atom 解析（xml.etree）
# ---------------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _child_text(el: ET.Element, names: tuple[str, ...]) -> str:
    for child in el:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _html_fragment_to_text(fragment: str) -> str:
    raw = fragment or ""
    if not raw.strip():
        return ""
    if "<" in raw and ">" in raw:
        parsed = extract_html(raw)
        return parsed.text or re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip()
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.replace("\r", "\n").split("\n")]
    return "\n".join(line for line in lines if line).strip()


def parse_published(value: str | None) -> datetime | None:
    """解析 RSS 的 RFC 822 日期或 Atom 的 ISO 8601 日期为 UTC datetime；失败返回 None。"""
    text = (value or "").strip()
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        if dt is not None:
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def parse_feed(xml_text: str, base_url: str | None = None) -> tuple[str, list[FeedEntry]]:
    """解析 RSS 2.0 / RSS 1.0(RDF) / Atom，返回 ``(feed_title, entries)``；无法解析抛 ``FeedParseError``。"""
    raw = (xml_text or "").lstrip("\ufeff \t\r\n")
    if not raw:
        raise FeedParseError("RSS/Atom 内容为空")
    if "<!ENTITY" in raw[:4000] or "<!entity" in raw[:4000]:
        raise FeedParseError("RSS/Atom 包含不支持的 ENTITY 声明")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise FeedParseError(f"RSS/Atom 解析失败：{exc}") from exc

    root_name = _local(root.tag)
    feed_el: ET.Element | None = None
    item_els: list[ET.Element] = []
    if root_name == "rss":
        for child in root:
            if _local(child.tag) == "channel":
                feed_el = child
                break
    elif root_name == "feed":
        feed_el = root
    elif root_name == "rdf":
        feed_el = root  # RSS 1.0：<channel> 与 <item> 都直接挂在 RDF 下
    else:
        raise FeedParseError("不是有效的 RSS/Atom 文档")

    feed_title = ""
    if feed_el is not None:
        if root_name in ("feed", "rss"):
            # Atom：<feed><title>；RSS 2.0：feed_el 即 <channel>，其 <title> 为订阅源名称
            feed_title = _clean_title_text(_child_text(feed_el, ("title",)))
        else:
            # RSS 1.0 (RDF)：<channel> 与 <item> 并列挂在根节点下
            for child in feed_el:
                if _local(child.tag) == "channel":
                    feed_title = _clean_title_text(_child_text(child, ("title",)))
                    break

    for el in root.iter():
        if _local(el.tag) in ("item", "entry"):
            item_els.append(el)

    entries: list[FeedEntry] = []
    for el in item_els:
        if _local(el.tag) == "entry":
            title = _clean_title_text(_child_text(el, ("title",)))
            link = ""
            fallback_link = ""
            for child in el:
                if _local(child.tag) != "link":
                    continue
                href = (child.get("href") or "").strip()
                rel = (child.get("rel") or "alternate").strip().lower()
                if href and rel == "alternate" and not link:
                    link = href
                elif href and not fallback_link:
                    fallback_link = href
                elif not href and (child.text or "").strip() and not fallback_link:
                    fallback_link = (child.text or "").strip()
            link = link or fallback_link
            body_raw = _child_text(el, ("content", "summary", "description"))
            published_raw = _child_text(el, ("published", "updated", "date"))
            author = _child_text(el, ("name",)) or _child_text(el, ("author",))
            if not author:
                for child in el:
                    if _local(child.tag) == "author":
                        author = _child_text(child, ("name",))
                        break
        else:
            title = _clean_title_text(_child_text(el, ("title",)))
            link = _child_text(el, ("link", "guid", "id"))
            body_raw = _child_text(el, ("encoded", "content", "description", "summary"))
            published_raw = _child_text(el, ("pubdate", "published", "updated", "date"))
            author = _child_text(el, ("creator", "author"))

        if link and base_url:
            link = urljoin(base_url, link.strip())
        else:
            link = link.strip() or ""
        text = _html_fragment_to_text(body_raw)
        entries.append(
            FeedEntry(
                title=title,
                link=link or None,
                text=text,
                published_at=parse_published(published_raw),
                author=author.strip() or None,
            )
        )
    return feed_title, entries


# ---------------------------------------------------------------------------
# 理解：主题 / 难度 / 摘要 / 时长 / 关键词
# ---------------------------------------------------------------------------


def _keyword_hits(text_lower: str, token_counter: Counter, keyword: str) -> int:
    kw = keyword.lower()
    if CJK_RE.search(kw):
        return text_lower.count(kw)
    if " " in kw:
        return len(re.findall(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])", text_lower))
    return int(token_counter.get(kw, 0))


def classify_topic_detail(title: str, body: str) -> tuple[str, dict[str, int]]:
    """规则关键词词典分类，返回 ``(topic, 各主题得分)``；无任何命中时为 ``general``。"""
    title_l = (title or "").lower()
    body_l = (body or "").lower()
    title_tokens = Counter(tokenize_words(title_l))
    body_tokens = Counter(tokenize_words(body_l))
    scores: dict[str, int] = {}
    for topic in _TOPIC_ORDER:
        score = 0
        for keyword in TOPIC_KEYWORDS.get(topic, ()):
            score += 3 * _keyword_hits(title_l, title_tokens, keyword) + _keyword_hits(body_l, body_tokens, keyword)
        if score > 0:
            scores[topic] = score
    if not scores:
        return GENERAL_TOPIC, {}
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], _TOPIC_ORDER.index(kv[0])))
    return ranked[0][0], dict(ranked)


def classify_topic(title: str, body: str) -> str:
    return classify_topic_detail(title, body)[0]


def _count_sentences(text: str) -> int:
    parts = re.split(r"[.!?。！？]+|\n+", text or "")
    return sum(1 for part in parts if tokenize_words(part))


def estimate_reading_time(text: str, word_count: int | None = None) -> int:
    """阅读时长（分钟，向上取整）：英文约 200 词/分钟，中文按 2 字 ≈ 1 词折算；空文本为 0。"""
    if word_count is None:
        word_count = len(tokenize_words(text))
    cjk = len(CJK_RE.findall(text or ""))
    units = word_count + cjk / 2.0
    if units <= 0:
        return 0
    return max(1, int(math.ceil(units / READING_WPM)))


def assess_difficulty(text: str) -> dict[str, Any]:
    """按平均句长、平均词长、长词（≥7 字母）占比综合评分并映射到 CEFR-like 等级。

    ``score = avg_sentence_length + 4.0 * avg_word_length + 10.0 * long_word_ratio``

    - A2: score < 30；B1: < 39；B2: < 48；C1: ≥ 48
    - 英文词数 < 12 时样本过短，默认 B1 并标记 ``low_confidence``。
    """
    words = tokenize_words(text)
    word_count = len(words)
    sentence_count = _count_sentences(text) if word_count else 0
    avg_sentence_length = word_count / sentence_count if sentence_count else 0.0
    lengths = [len(w) for w in words]
    avg_word_length = sum(lengths) / word_count if word_count else 0.0
    long_word_ratio = (sum(1 for n in lengths if n >= 7) / word_count) if word_count else 0.0
    score = avg_sentence_length + 4.0 * avg_word_length + 10.0 * long_word_ratio
    low_confidence = word_count < 12
    if low_confidence:
        level = "B1"
    elif score < 30:
        level = "A2"
    elif score < 39:
        level = "B1"
    elif score < 48:
        level = "B2"
    else:
        level = "C1"
    return {
        "level": level,
        "score": round(score, 2),
        "word_count": word_count,
        "sentence_count": sentence_count,
        "avg_sentence_length": round(avg_sentence_length, 2),
        "avg_word_length": round(avg_word_length, 2),
        "long_word_ratio": round(long_word_ratio, 3),
        "low_confidence": low_confidence,
    }


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    """高频实词（去掉停用词、长度 < 4 的词），按出现次数降序。"""
    from app.services.textutil import is_stopword

    counter: Counter[str] = Counter()
    first_seen: dict[str, int] = {}
    for index, word in enumerate(tokenize_words(text)):
        if len(word) >= 4 and word.isalpha() and not is_stopword(word):
            counter[word] += 1
            first_seen.setdefault(word, index)
    # 频次降序；同频次按首次出现位置（越靠前越能代表主题），最后按字母序保证稳定
    ranked = sorted(counter.items(), key=lambda kv: (-kv[1], first_seen[kv[0]], kv[0]))
    return [word for word, _ in ranked[:limit]]


def summarize_rules(text: str, *, max_sentences: int = 3, max_chars: int = 320) -> str:
    """抽取式摘要：取正文前 2-3 句（≤ max_chars 字符），超长截断并加省略号。"""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+|\s*[。！？]\s*", clean) if s and s.strip()]
    if not sentences:
        sentences = [clean]
    picked: list[str] = []
    total = 0
    for sentence in sentences:
        if picked and len(sentence) < 25 and len(sentences) > 1:
            continue  # 首句之后过短的句子多为小标题/碎片，跳过
        if picked and total + len(sentence) > max_chars:
            break
        picked.append(sentence)
        total += len(sentence) + 1
        if len(picked) >= max_sentences:
            break
    if not picked:
        picked = sentences[:1]
    summary = " ".join(picked).strip()
    if len(summary) > max_chars:
        cut = summary[:max_chars].rsplit(" ", 1)[0].rstrip(",;:，；： ")
        summary = (cut or summary[:max_chars]) + "…"
    return summary


def summarize_with_ai(settings: Settings, title: str, body: str, *, max_chars: int = 400) -> str | None:
    """调用统一 AI 服务生成 2-3 句摘要；未配置 / 被关闭 / 失败时返回 None。"""
    try:
        if not settings.ai_enabled:
            return None
    except Exception:
        return None
    snippet = (body or "").strip()[:6000]
    if not snippet:
        return None
    messages = [
        {
            "role": "system",
            "content": (
                "You are an editor for an English learning platform. Write a 2-3 sentence summary of the "
                "article in the same language as the article (English for English articles). Be factual and "
                "concise (no more than 70 words). Output plain text only: no markdown, no bullets, no quotes."
            ),
        },
        {"role": "user", "content": f"Title: {title}\n\nArticle:\n{snippet}"},
    ]
    try:
        reply = chat_completion(settings, messages, temperature=0.2, max_tokens=240)
    except Exception:
        logger.debug("ai summary failed", exc_info=True)
        return None
    text = re.sub(r"\s+", " ", (reply or "").strip())
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    text = text.strip("\"'“”").strip()
    if len(text) < 10:
        return None
    return text[:max_chars]


def summarize(title: str, body: str, *, use_ai: bool = True, settings: Settings | None = None) -> tuple[str, str]:
    """返回 ``(summary, method)``，method 为 ``ai`` 或 ``rules``。"""
    if use_ai:
        try:
            cfg = settings or get_settings()
        except Exception:
            cfg = None
        if cfg is not None:
            ai_text = summarize_with_ai(cfg, title, body)
            if ai_text:
                return ai_text, "ai"
    summary = summarize_rules(body) or summarize_rules(title)
    return summary, "rules"


def analyze_content(
    title: str,
    body: str,
    *,
    topic: str | None = None,
    use_ai: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """理解流水线：主题分类 + 难度评估 + 摘要 + 阅读时长 + 关键词，返回可直接落库的结果。"""
    topic_scores: dict[str, int] = {}
    chosen = (topic or "").strip().lower()
    if chosen and chosen in TOPIC_LABELS and chosen != GENERAL_TOPIC:
        resolved_topic = chosen
    else:
        resolved_topic, topic_scores = classify_topic_detail(title, body)
    diff = assess_difficulty(body)
    summary, summary_method = summarize(title, body, use_ai=use_ai, settings=settings)
    metrics = {
        "word_count": diff["word_count"],
        "sentence_count": diff["sentence_count"],
        "avg_sentence_length": diff["avg_sentence_length"],
        "avg_word_length": diff["avg_word_length"],
        "long_word_ratio": diff["long_word_ratio"],
        "low_confidence": diff["low_confidence"],
    }
    return {
        "topic": resolved_topic,
        "topic_scores": topic_scores,
        "difficulty": diff["level"],
        "difficulty_score": diff["score"],
        "metrics": metrics,
        "summary": summary,
        "summary_method": summary_method,
        "reading_time": estimate_reading_time(body, diff["word_count"]),
        "word_count": diff["word_count"],
        "keywords": extract_keywords(body, limit=8),
    }


# ---------------------------------------------------------------------------
# 采集 → 入库
# ---------------------------------------------------------------------------


def clean_plain_text(text: str) -> str:
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\u200b", "").replace("\u00a0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def derive_title(body: str) -> str:
    """从正文推导标题：首行（去掉 Markdown 标记），过长则截断前 80 字符。"""
    first = ""
    for line in (body or "").split("\n"):
        candidate = re.sub(r"^[#*\->\s]+", "", line).strip().strip("*_`").strip()
        if candidate:
            first = candidate
            break
    if not first:
        return "未命名内容"
    if len(first) <= 100:
        return first[:MAX_TITLE_LENGTH]
    return first[:80].rstrip() + "…"


def _host_of(url: str | None) -> str:
    try:
        host = (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def ingest_text(
    db: Session,
    *,
    text: str,
    title: str | None = None,
    url: str | None = None,
    source: str | None = None,
    source_type: str = "text",
    topic: str | None = None,
    use_ai: bool = True,
    settings: Settings | None = None,
    user_id: int | None = None,
    published_at: datetime | None = None,
    commit: bool = True,
) -> IngestOutcome:
    """文本 → 清洗 → 去重 → 理解 → 写入 ``contents``；重复时返回已有记录（``duplicate=True``）。

    纯文本里若直接粘贴了 HTML 源码（含 <html>/<body>/<article>/<p>），会先走 ``extract_html`` 清洗。
    """
    raw = (text or "").strip()
    if raw and _looks_like_html_doc(raw):
        article = extract_html(raw)
        raw = article.text
        if not title and article.title:
            title = article.title
    body = clean_plain_text(raw)
    if not body:
        raise ValueError("内容正文不能为空")
    if len(body) > MAX_BODY_LENGTH:
        body = body[:MAX_BODY_LENGTH].rstrip() + "…"
    title_clean = _clean_title_text(title) or derive_title(body)
    url_clean = (url or "").strip() or None
    url_key = normalize_url(url_clean) if url_clean else None
    hashes = content_hashes(title_clean, body)

    existing = find_duplicate(db, url_key=url_key, title=title_clean, **hashes)
    if existing is not None:
        return IngestOutcome(content=existing, duplicate=True)

    info = analyze_content(title_clean, body, topic=topic, use_ai=use_ai, settings=settings)
    source_name = (source or "").strip() or (_host_of(url_clean) if url_clean else "") or (
        "manual" if source_type == "text" else source_type
    )
    content = Content(
        id=new_id("cnt_"),
        user_id=user_id,
        title=title_clean,
        url=url_clean,
        url_key=url_key,
        source=source_name[:200],
        source_type=source_type,
        body=body,
        topic=info["topic"],
        difficulty=info["difficulty"],
        difficulty_score=info["difficulty_score"],
        summary=info["summary"],
        summary_method=info["summary_method"],
        reading_time=info["reading_time"],
        word_count=info["word_count"],
        content_hash=hashes["content_hash"],
        title_hash=hashes["title_hash"],
        body_hash=hashes["body_hash"],
        analysis={
            "metrics": info["metrics"],
            "keywords": info["keywords"],
            "topic_scores": info["topic_scores"],
        },
        published_at=published_at,
    )
    db.add(content)
    if commit:
        db.commit()
        db.refresh(content)
    else:
        db.flush()
    return IngestOutcome(content=content, duplicate=False)


def _ingest_feed_entries(
    db: Session,
    entries: list[FeedEntry],
    *,
    feed_title: str,
    feed_url: str | None,
    max_items: int,
    topic: str | None,
    source: str | None,
    source_type: str,
    use_ai: bool,
    settings: Settings | None,
    user_id: int | None,
    commit: bool = True,
) -> IngestBatch:
    batch = IngestBatch(kind="rss", feed_title=feed_title or None)
    source_name = (source or "").strip() or feed_title or _host_of(feed_url) or "rss"
    for entry in entries[: max(0, int(max_items))]:
        label = entry.title or "无标题"
        try:
            if not entry.text or len(entry.text) < 20:
                batch.errors.append(f"条目「{label}」正文为空或过短，已跳过")
                continue
            outcome = ingest_text(
                db,
                text=entry.text,
                title=entry.title,
                url=entry.link,
                source=source_name,
                source_type=source_type,
                topic=topic,
                use_ai=use_ai,
                settings=settings,
                user_id=user_id,
                published_at=entry.published_at,
                commit=False,
            )
            batch.outcomes.append(outcome)
        except Exception as exc:  # 单条失败不影响整批
            logger.debug("feed entry ingest failed: %s", exc, exc_info=True)
            batch.errors.append(f"条目「{label}」导入失败：{exc}")
    if commit:
        db.commit()
    return batch


def _ingest_rss_document(
    db: Session,
    xml_text: str,
    *,
    base_url: str | None,
    max_items: int,
    topic: str | None,
    source: str | None,
    use_ai: bool,
    settings: Settings | None,
    user_id: int | None,
    kind: str = "rss",
) -> IngestBatch:
    feed_title, entries = parse_feed(xml_text, base_url=base_url)
    if not entries:
        raise ValueError("RSS/Atom 源中没有可用条目")
    batch = _ingest_feed_entries(
        db,
        entries,
        feed_title=feed_title,
        feed_url=base_url,
        max_items=max_items,
        topic=topic,
        source=source,
        source_type="rss",
        use_ai=use_ai,
        settings=settings,
        user_id=user_id,
    )
    batch.kind = kind
    return batch


def ingest_url(
    db: Session,
    url: str,
    *,
    max_items: int = 10,
    topic: str | None = None,
    source: str | None = None,
    use_ai: bool = True,
    settings: Settings | None = None,
    user_id: int | None = None,
    fetcher: Callable[..., FetchedResource] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> IngestBatch:
    """抓取网页文章（自动识别 RSS/Atom）→ 清洗 → 入库。链接不合法抛 ``FetchError(retryable=False)``，
    网络失败抛 ``FetchError(retryable=True)``，页面抽不出正文抛 ``ValueError``。"""
    validate_http_url(url)
    res = fetch_url(url, timeout=timeout, max_bytes=max_bytes, fetcher=fetcher)
    final_url = res.final_url or url
    if _is_feed_response(res):
        return _ingest_rss_document(
            db,
            res.text,
            base_url=final_url,
            max_items=max_items,
            topic=topic,
            source=source,
            use_ai=use_ai,
            settings=settings,
            user_id=user_id,
            kind="rss",
        )
    article = extract_html(res.text, url=final_url)
    if not article.text or len(article.text) < 20:
        raise ValueError("未能从页面中提取到正文内容（页面可能需要登录或由脚本渲染）")
    outcome = ingest_text(
        db,
        text=article.text,
        title=article.title,
        url=final_url,
        source=(source or "").strip() or _host_of(final_url) or "web",
        source_type="url",
        topic=topic,
        use_ai=use_ai,
        settings=settings,
        user_id=user_id,
    )
    return IngestBatch(kind="url", outcomes=[outcome])


def ingest_rss(
    db: Session,
    rss_url: str,
    *,
    max_items: int = 10,
    topic: str | None = None,
    source: str | None = None,
    use_ai: bool = True,
    settings: Settings | None = None,
    user_id: int | None = None,
    fetcher: Callable[..., FetchedResource] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> IngestBatch:
    """抓取并解析 RSS / Atom 源，逐条清洗、去重、理解后入库（单条失败记入 ``errors`` 不中断）。"""
    validate_http_url(rss_url)
    res = fetch_url(rss_url, timeout=timeout, max_bytes=max_bytes, fetcher=fetcher)
    final_url = res.final_url or rss_url
    return _ingest_rss_document(
        db,
        res.text,
        base_url=final_url,
        max_items=max_items,
        topic=topic,
        source=source,
        use_ai=use_ai,
        settings=settings,
        user_id=user_id,
        kind="rss",
    )


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------


def _excerpt(body: str, limit: int = 200) -> str:
    text = re.sub(r"\s+", " ", (body or "").strip())
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def serialize_content(content: Content, *, include_body: bool = False, duplicate: bool | None = None) -> dict:
    analysis = content.analysis if isinstance(content.analysis, dict) else {}
    data: dict[str, Any] = {
        "id": content.id,
        "title": content.title,
        "url": content.url,
        "url_key": content.url_key,
        "source": content.source,
        "source_type": content.source_type,
        "topic": content.topic,
        "topic_label": TOPIC_LABELS.get(content.topic, content.topic),
        "difficulty": content.difficulty,
        "difficulty_score": content.difficulty_score,
        "summary": content.summary,
        "summary_method": content.summary_method,
        "reading_time": content.reading_time,
        "word_count": content.word_count,
        "keywords": list(analysis.get("keywords") or []),
        "published_at": iso(content.published_at),
        "created_at": iso(content.created_at),
        "updated_at": iso(content.updated_at),
    }
    if duplicate is not None:
        data["duplicate"] = bool(duplicate)
    if include_body:
        data["body"] = content.body
        data["metrics"] = analysis.get("metrics") or {}
        data["topic_scores"] = analysis.get("topic_scores") or {}
    else:
        data["excerpt"] = _excerpt(content.body, 200)
    return data
