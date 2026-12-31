"""AI Content Engine（智能内容引擎）测试：清洗 / RSS·Atom 解析 / 去重 / 分类·难度·摘要·时长 / API。

全部离线：抓取只测试纯函数 + 通过 monkeypatch ``content_engine.default_fetcher`` 注入本地样例，
不会访问真实外网。
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services import content_engine as ce

# ---------------------------------------------------------------------------
# 本地样例
# ---------------------------------------------------------------------------

SAMPLE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>AI Breakthrough Helps Doctors Read Scans | Daily News</title>
  <meta property="og:title" content="AI Breakthrough Helps Doctors Read Scans">
  <style>.hidden { display: none; } .ad { color: red; }</style>
  <script>window.tracking = "should not appear"; function init() { console.log("script text"); }</script>
</head>
<body>
  <header><div class="logo">Daily News</div><nav><a href="/">Home</a><a href="/tech">Technology</a></nav></header>
  <main>
    <article>
      <h1>AI Breakthrough Helps Doctors Read Scans</h1>
      <p>Researchers have built a new artificial intelligence system that helps doctors read medical scans faster and more accurately.</p>
      <p>In a study published on Monday, the machine learning model found early signs of disease in thousands of patient images.&nbsp;It also reduced the time needed for each review.</p>
      <p>Advertisement</p>
      <script>document.write("inline script noise")</script>
      <p>The team said the software would be tested in ten hospitals next year. "We are excited &amp; cautious," said the lead scientist, who has studied neural networks for over a decade.</p>
      <p>Share this article</p>
      <footer>Copyright 2026 Daily News. All rights reserved.</footer>
    </article>
  </main>
  <aside><h3>Related articles</h3><p>Another story that should not be included in the cleaned body text at all.</p></aside>
</body>
</html>
"""

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel>
    <title>Example Tech Feed</title>
    <link>https://example.com/</link>
    <description>Tech news</description>
    <item>
      <title>New AI model writes better code</title>
      <link>https://example.com/posts/ai-model?utm_source=rss</link>
      <description><![CDATA[<p>Engineers released a new artificial intelligence model that can write software code.</p><script>alert("xss")</script><p>They say it makes programming faster for developers.</p>]]></description>
      <pubDate>Tue, 30 Dec 2026 08:00:00 GMT</pubDate>
      <dc:creator>Jane Doe</dc:creator>
    </item>
    <item>
      <title>Local team wins the football championship</title>
      <link>/posts/football-final</link>
      <description>The home team won the football championship on Sunday after a dramatic final match.</description>
      <pubDate>2026-12-29T18:30:00Z</pubDate>
    </item>
    <item>
      <title>Empty item</title>
      <link>https://example.com/posts/empty</link>
      <description></description>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Example Science Atom</title>
  <link href="https://science.example.org/atom.xml" rel="self"/>
  <entry>
    <title>Astronomers find a new planet</title>
    <link rel="alternate" href="https://science.example.org/planet"/>
    <id>tag:science.example.org,2026:planet</id>
    <updated>2026-12-28T10:00:00Z</updated>
    <summary>Astronomers using a space telescope have found a new planet that may hold water.</summary>
    <author><name>Dr. Ada Lovelace</name></author>
  </entry>
</feed>
"""

AI_ARTICLE = (
    "OpenAI released a new large language model and chatbot on Tuesday. "
    "The artificial intelligence system can write software code and answer questions for developers. "
    "The company said the machine learning model will be available to the public next month."
)
SPORTS_ARTICLE = (
    "The home team won the football championship on Sunday after a dramatic final match. "
    "The coach praised his players and said the team had trained hard all season. "
    "Fans celebrated in the stadium and sang songs until late in the evening."
)
ACADEMIC_ARTICLE = (
    "The aforementioned socioeconomic transformations, precipitated by unprecedented technological innovation, "
    "have fundamentally reconfigured contemporary institutional frameworks and administrative apparatuses throughout "
    "industrialized societies. Notwithstanding these developments, comprehensive empirical investigations remain "
    "conspicuously insufficient regarding the long-term distributional consequences for vulnerable populations."
)


def _fake_fetcher(text: str, content_type: str = "text/html; charset=utf-8", final_url: str | None = None, calls: list | None = None):
    def fake(url, *, timeout=10.0, max_bytes=2_000_000):
        if calls is not None:
            calls.append(url)
        return ce.FetchedResource(url=url, final_url=final_url or url, content_type=content_type, text=text)

    return fake


# ---------------------------------------------------------------------------
# 清洗：HTML → 标题 + 正文
# ---------------------------------------------------------------------------


def test_extract_html_removes_noise_and_keeps_article():
    article = ce.extract_html(SAMPLE_HTML, "https://example.com/tech/ai-scans")
    assert article.title == "AI Breakthrough Helps Doctors Read Scans"  # 优先 og:title
    text = article.text
    # 正文段落保留（实体解码、&nbsp; 归一为空格）
    assert "artificial intelligence system that helps doctors read medical scans" in text
    assert "thousands of patient images. It also reduced the time needed for each review." in text
    assert 'excited & cautious' in text
    # 噪声全部剔除
    for noise in (
        "window.tracking", "script text", "inline script noise", "display: none",
        "should not appear", "Advertisement", "Share this article", "Copyright",
        "All rights reserved", "should not be included", "Related articles", "Daily News",
    ):
        assert noise not in text, noise
    lines = text.split("\n")
    assert len(lines) >= 4
    assert all(line == line.strip() and "  " not in line for line in lines)


def test_extract_html_falls_back_to_body_title_and_h1():
    page = (
        "<html><head><title>Plain Page Title</title></head><body>"
        "<p>First paragraph about ordinary life in a small town where everyone knows each other well.</p>"
        "<p>Second paragraph explains how the local market changed over the past twenty years or so.</p>"
        "</body></html>"
    )
    article = ce.extract_html(page)
    assert article.title == "Plain Page Title"
    assert "First paragraph" in article.text and "Second paragraph" in article.text

    page_h1 = (
        "<html><body><h1>Headline From H1</h1>"
        "<p>Some article body text that is definitely long enough to be treated as the main content here.</p>"
        "<p>Another paragraph with more details about the story and the people involved in it.</p>"
        "</body></html>"
    )
    article_h1 = ce.extract_html(page_h1)
    assert article_h1.title == "Headline From H1"

    fragment = "<p>Just a short fragment with no html or body wrapper at all, but still readable text.</p>"
    article_fragment = ce.extract_html(fragment)
    assert "Just a short fragment" in article_fragment.text
    assert article_fragment.title  # 没有标题时用正文首行推导


def test_clean_plain_text_and_derive_title():
    assert ce.clean_plain_text("  hello   world \r\n\r\n\r\n\r\nnext line  ") == "hello world\n\nnext line"
    assert ce.derive_title("# A Title Here\nBody text") == "A Title Here"
    long_line = "x" * 300
    assert ce.derive_title(long_line).endswith("…")
    assert ce.derive_title("") == "未命名内容"


# ---------------------------------------------------------------------------
# RSS / Atom 解析
# ---------------------------------------------------------------------------


def test_parse_rss_feed():
    feed_title, entries = ce.parse_feed(SAMPLE_RSS, base_url="https://example.com/feed.xml")
    assert feed_title == "Example Tech Feed"
    assert len(entries) == 3

    first = entries[0]
    assert first.title == "New AI model writes better code"
    assert first.link == "https://example.com/posts/ai-model?utm_source=rss"
    assert "Engineers released a new artificial intelligence model" in first.text
    assert "makes programming faster for developers" in first.text
    assert "alert" not in first.text and "<p>" not in first.text  # CDATA 中的 HTML 已清洗
    assert first.published_at == datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc)
    assert first.author == "Jane Doe"

    second = entries[1]
    assert second.link == "https://example.com/posts/football-final"  # 相对链接按 base_url 解析
    assert second.published_at == datetime(2026, 12, 29, 18, 30, tzinfo=timezone.utc)
    assert "football championship" in second.text

    assert entries[2].text == ""  # 空条目保留，由入库阶段跳过


def test_parse_atom_feed():
    feed_title, entries = ce.parse_feed(SAMPLE_ATOM)
    assert feed_title == "Example Science Atom"
    assert len(entries) == 1
    entry = entries[0]
    assert entry.title == "Astronomers find a new planet"
    assert entry.link == "https://science.example.org/planet"
    assert "space telescope" in entry.text
    assert entry.published_at == datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    assert entry.author == "Dr. Ada Lovelace"


def test_parse_feed_errors():
    with pytest.raises(ce.FeedParseError):
        ce.parse_feed("")
    with pytest.raises(ce.FeedParseError):
        ce.parse_feed("<html><body>not a feed</body></html>")
    with pytest.raises(ce.FeedParseError):
        ce.parse_feed("<rss><channel><item><title>broken")
    assert issubclass(ce.FeedParseError, ValueError)
    assert ce.parse_published("not a date") is None
    assert ce.parse_published("") is None


def test_looks_like_feed():
    assert ce.looks_like_feed(SAMPLE_RSS) is True
    assert ce.looks_like_feed(SAMPLE_ATOM) is True
    assert ce.looks_like_feed("anything", "application/rss+xml") is True
    assert ce.looks_like_feed(SAMPLE_HTML, "text/html; charset=utf-8") is False
    assert ce.looks_like_feed("plain text") is False


# ---------------------------------------------------------------------------
# URL 规范化 / 去重哈希 / 链接校验
# ---------------------------------------------------------------------------


def test_normalize_url():
    assert ce.normalize_url("HTTPS://WWW.Example.com:443/path/?utm_source=x&b=2&a=1#frag") == "https://example.com/path?a=1&b=2"
    assert ce.normalize_url("https://example.com/") == "https://example.com"
    assert ce.normalize_url("http://example.com:80") == "http://example.com"
    assert ce.normalize_url("http://example.com:8080/a//b/") == "http://example.com:8080/a/b"
    assert ce.normalize_url("https://example.com/post?fbclid=abc&id=7&utm_medium=social") == "https://example.com/post?id=7"
    assert ce.normalize_url("https://example.com/post?id=7#comments") == ce.normalize_url("https://example.com/post?id=7")
    assert ce.normalize_url("") is None
    assert ce.normalize_url(None) is None
    assert ce.normalize_url("ftp://example.com/file") is None


def test_content_hashes_ignore_whitespace_and_case():
    a = ce.content_hashes("Hello  World", "Some Body\nText")
    b = ce.content_hashes(" hello world ", "some   body text")
    assert a == b
    c = ce.content_hashes("Hello World", "Some Body Text changed")
    assert c["body_hash"] != a["body_hash"] and c["content_hash"] != a["content_hash"]
    assert len(a["content_hash"]) == 64 and len(a["title_hash"]) == 32 and len(a["body_hash"]) == 32


def test_validate_http_url_blocks_private_and_bad_schemes():
    assert ce.validate_http_url(" https://example.com/a ") == "https://example.com/a"
    for bad in (
        "", "ftp://example.com/x", "file:///etc/passwd", "javascript:alert(1)",
        "http://localhost:8000/admin", "http://127.0.0.1/x", "http://10.0.0.5/", "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://intranet.local/",
        "https://example.com/has space",
    ):
        with pytest.raises(ce.FetchError) as excinfo:
            ce.validate_http_url(bad)
        assert excinfo.value.retryable is False, bad


# ---------------------------------------------------------------------------
# 理解：分类 / 难度 / 摘要 / 时长
# ---------------------------------------------------------------------------


def test_classify_topic_rules():
    assert ce.classify_topic("OpenAI ships a new model", AI_ARTICLE) == "ai"
    assert ce.classify_topic("Local team wins the football championship", SPORTS_ARTICLE) == "sports"
    assert ce.classify_topic(
        "Quarterly earnings report",
        "The company reported strong revenue and profit growth as the stock market rallied and investors cheered.",
    ) == "business"
    assert ce.classify_topic(
        "Astronomers find a new planet",
        "Astronomers using a space telescope have found a new planet, scientists said on Monday.",
    ) == "science"
    assert ce.classify_topic("人工智能大模型", "研究人员发布了一个新的大模型。") == "ai"
    assert ce.classify_topic("Nothing to see", "zzz qqq vvv nothing relevant whatsoever here at all.") == "general"
    # 标题命中权重更高
    topic, scores = ce.classify_topic_detail("Football final", "The match ended late and the coach smiled after the game.")
    assert topic == "sports" and scores["sports"] > 0


def test_assess_difficulty_levels():
    simple = (
        "Tom has a big dog. The dog is brown and likes to run. Every day, Tom and his dog play in the park. "
        "They have a lot of fun. Tom loves his dog very much."
    )
    news = (
        "The government announced a new plan on Tuesday that it said would help millions of families across the country. "
        "Officials described the proposal as an important step toward reducing energy costs for ordinary households. "
        "Critics argue that the measures will not be enough to address the underlying problems in the housing market."
    )
    easy = ce.assess_difficulty(simple)
    assert easy["level"] == "A2" and easy["score"] < 30 and easy["low_confidence"] is False
    assert easy["word_count"] == 35 and easy["sentence_count"] == 5
    assert easy["avg_sentence_length"] == pytest.approx(7.0)

    hard = ce.assess_difficulty(ACADEMIC_ARTICLE)
    assert hard["level"] == "C1" and hard["score"] >= 48
    assert hard["avg_word_length"] > 8 and hard["long_word_ratio"] > 0.5

    mid = ce.assess_difficulty(news)
    assert mid["level"] == "B2" and 39 <= mid["score"] < 48

    # 过短文本低置信度，默认 B1
    tiny = ce.assess_difficulty("Hello world.")
    assert tiny["low_confidence"] is True and tiny["level"] == "B1"
    empty = ce.assess_difficulty("")
    assert empty["word_count"] == 0 and empty["score"] == 0 and empty["low_confidence"] is True
    for level in ("A2", "B1", "B2", "C1"):
        assert level in ce.DIFFICULTY_LEVELS


def test_estimate_reading_time():
    assert ce.estimate_reading_time("") == 0
    assert ce.estimate_reading_time("hello") == 1
    assert ce.estimate_reading_time("word " * 200) == 1
    assert ce.estimate_reading_time("word " * 201) == 2
    assert ce.estimate_reading_time("word " * 400) == 2
    assert ce.estimate_reading_time("word " * 1000) == 5
    assert ce.estimate_reading_time("中" * 800) == 2  # 中文按 2 字 ≈ 1 词折算，400 单位 → 2 分钟


def test_summarize_rules_and_ai_fallback(monkeypatch):
    body = (
        "First sentence introduces the topic of the article in some detail. "
        "Second sentence adds important facts that readers should know about. "
        "Third sentence gives more context about the people involved in the story. "
        "Fourth sentence should not be included because the summary is long enough now."
    )
    summary, method = ce.summarize("A Title", body, use_ai=False)
    assert method == "rules"
    assert summary.startswith("First sentence introduces the topic")
    assert "Fourth sentence" not in summary
    assert ce.summarize_rules("") == ""
    long_single = "This is one extremely long sentence without any internal punctuation " * 10
    assert len(ce.summarize_rules(long_single)) <= 321

    # AI 不可用 / 返回空 → 规则回退
    settings_on = SimpleNamespace(ai_enabled=True)
    monkeypatch.setattr(ce, "chat_completion", lambda *a, **k: None)
    assert ce.summarize("A Title", body, use_ai=True, settings=settings_on)[1] == "rules"
    monkeypatch.setattr(ce, "chat_completion", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert ce.summarize("A Title", body, use_ai=True, settings=settings_on)[1] == "rules"

    # AI 返回有效摘要 → method == "ai"
    monkeypatch.setattr(ce, "chat_completion", lambda *a, **k: "  AI summary: the article explains the topic briefly.  ")
    summary_ai, method_ai = ce.summarize("A Title", body, use_ai=True, settings=settings_on)
    assert method_ai == "ai" and summary_ai == "AI summary: the article explains the topic briefly."
    # 设置被关闭时不调用 AI
    monkeypatch.setattr(ce, "chat_completion", lambda *a, **k: "should never be returned text")
    assert ce.summarize("A Title", body, use_ai=True, settings=SimpleNamespace(ai_enabled=False))[1] == "rules"


def test_analyze_content_pipeline_offline():
    info = ce.analyze_content("OpenAI ships a new model", AI_ARTICLE, use_ai=False)
    assert info["topic"] == "ai"
    assert info["difficulty"] in ce.DIFFICULTY_LEVELS
    assert info["summary_method"] == "rules" and info["summary"].startswith("OpenAI released")
    assert info["reading_time"] == 1 and info["word_count"] > 20
    assert "language" in info["keywords"]
    assert "metrics" in info and info["topic_scores"]["ai"] >= 3
    forced = ce.analyze_content("x", AI_ARTICLE, topic="sports", use_ai=False)
    assert forced["topic"] == "sports" and forced["topic_scores"] == {}


# ---------------------------------------------------------------------------
# API：导入 / 去重 / 列表 / 详情
# ---------------------------------------------------------------------------


def test_import_text_and_query(client):
    resp = client.post(
        "/api/v1/contents/import",
        json={"text": AI_ARTICLE, "title": "OpenAI ships a new large language model"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["kind"] == "text" and data["created"] == 1 and data["duplicates"] == 0 and data["errors"] == []
    item = data["items"][0]
    assert item["duplicate"] is False
    assert item["id"].startswith("cnt_")
    assert item["title"] == "OpenAI ships a new large language model"
    assert item["topic"] == "ai" and item["topic_label"] == "人工智能"
    assert item["difficulty"] in ce.DIFFICULTY_LEVELS
    assert item["summary"].startswith("OpenAI released") and item["summary_method"] == "rules"
    assert item["reading_time"] == 1 and item["word_count"] > 20
    assert item["source_type"] == "text" and item["source"] == "manual"
    assert item["keywords"] and item["excerpt"].startswith("OpenAI released")
    assert "body" not in item

    detail = client.get(f"/api/v1/contents/{item['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["body"] == AI_ARTICLE
    assert "language model" in body["body"]
    assert body["metrics"]["avg_sentence_length"] > 0
    assert body["topic_scores"]["ai"] >= 3

    assert client.get("/api/v1/contents/cnt_missing").status_code == 404

    listing = client.get("/api/v1/contents").json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == item["id"]
    assert listing["facets"]["topics"]["ai"] == 1
    assert client.get("/api/v1/contents?topic=sports").json()["total"] == 0


def test_import_dedup_rules(client, monkeypatch):
    first = client.post("/api/v1/contents/import", json={"text": AI_ARTICLE, "title": "OpenAI ships a new large language model"})
    assert first.status_code == 201
    first_id = first.json()["items"][0]["id"]

    # 1) 完全相同（含空白差异）→ 返回已有记录
    again = client.post("/api/v1/contents/import", json={"text": "  " + AI_ARTICLE.replace(". ", ".  ") + "\n", "title": "OpenAI ships a new large language model"})
    assert again.status_code == 200
    data = again.json()
    assert data["created"] == 0 and data["duplicates"] == 1 and data["items"][0]["duplicate"] is True
    assert data["items"][0]["id"] == first_id

    # 2) 标题不同但正文相同 → 正文哈希去重
    same_body = client.post("/api/v1/contents/import", json={"text": AI_ARTICLE, "title": "A completely different headline"})
    assert same_body.status_code == 200 and same_body.json()["items"][0]["id"] == first_id

    # 3) 正文不同但标题相同（标题 ≥10 字符）→ 标题哈希去重
    first_title = "Weekly Roundup Of Important Technology News"
    created = client.post("/api/v1/contents/import", json={"text": SPORTS_ARTICLE, "title": first_title})
    assert created.status_code == 201
    created_id = created.json()["items"][0]["id"]
    same_title = client.post("/api/v1/contents/import", json={"text": ACADEMIC_ARTICLE, "title": first_title})
    assert same_title.status_code == 200 and same_title.json()["items"][0]["id"] == created_id

    # 4) URL 规范化去重（即使页面正文已变化）：url_key 去 www / 默认端口 / fragment / 追踪参数并排序查询串
    page_v1 = (
        "<html><head><title>Clean energy overview one</title></head><body><article>"
        "<p>Solar energy and wind power are renewable sources that reduce carbon emissions.</p>"
        "</article></body></html>"
    )
    page_v2 = page_v1.replace("reduce carbon emissions", "cut carbon emissions sharply")
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(page_v1))
    with_url = client.post(
        "/api/v1/contents/import",
        json={"url": "https://www.example.com/energy/?utm_source=newsletter&id=7#top"},
    )
    assert with_url.status_code == 201, with_url.text
    url_id = with_url.json()["items"][0]["id"]
    assert with_url.json()["items"][0]["url_key"] == "https://example.com/energy?id=7"
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(page_v2))
    dup_url = client.post(
        "/api/v1/contents/import",
        json={"url": "HTTPS://EXAMPLE.com:443/energy?id=7&utm_medium=social"},
    )
    assert dup_url.status_code == 200
    assert dup_url.json()["duplicates"] == 1 and dup_url.json()["items"][0]["id"] == url_id
    assert client.get("/api/v1/contents").json()["total"] == 3


def test_import_pasted_html_is_cleaned(client):
    resp = client.post("/api/v1/contents/import", json={"text": SAMPLE_HTML})
    assert resp.status_code == 201, resp.text
    item = resp.json()["items"][0]
    assert item["title"] == "AI Breakthrough Helps Doctors Read Scans"
    detail = client.get(f"/api/v1/contents/{item['id']}").json()
    body = detail["body"]
    assert "artificial intelligence system" in body
    for noise in ("window.tracking", "inline script noise", "Advertisement", "Related articles", "Copyright"):
        assert noise not in body


def test_import_url_with_injected_fetcher(client, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(SAMPLE_HTML, calls=calls))
    url = "https://www.example.com/tech/ai-scans/?utm_source=newsletter&id=7#section"
    resp = client.post("/api/v1/contents/import", json={"url": url})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["kind"] == "url" and data["created"] == 1
    item = data["items"][0]
    assert calls == [url]
    assert item["title"] == "AI Breakthrough Helps Doctors Read Scans"
    assert item["source_type"] == "url" and item["source"] == "example.com"
    assert item["url_key"] == "https://example.com/tech/ai-scans?id=7"
    assert item["topic"] in ce.TOPIC_LABELS and item["topic"] != "general"
    body = client.get(f"/api/v1/contents/{item['id']}").json()["body"]
    assert "artificial intelligence system" in body and "inline script noise" not in body

    # 同一 URL（追踪参数 / 大小写不同、页面内容已变化）→ URL 规范化去重，返回已有记录
    changed = SAMPLE_HTML.replace("ten hospitals", "five hospitals")
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(changed, calls=calls))
    dup = client.post("/api/v1/contents/import", json={"url": "https://example.com/tech/ai-scans?id=7&utm_campaign=x"})
    assert dup.status_code == 200
    assert dup.json()["duplicates"] == 1 and dup.json()["items"][0]["id"] == item["id"]
    assert client.get("/api/v1/contents").json()["total"] == 1


def test_import_url_auto_detects_feed(client, monkeypatch):
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(SAMPLE_RSS, "application/rss+xml; charset=utf-8"))
    resp = client.post("/api/v1/contents/import", json={"url": "https://example.com/feed.xml"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["kind"] == "rss" and data["feed_title"] == "Example Tech Feed"
    assert data["created"] == 2 and data["duplicates"] == 0
    assert len(data["errors"]) == 1 and "Empty item" in data["errors"][0]
    titles = [i["title"] for i in data["items"]]
    assert titles == ["New AI model writes better code", "Local team wins the football championship"]
    by_title = {i["title"]: i for i in data["items"]}
    assert by_title["New AI model writes better code"]["topic"] == "ai"
    assert by_title["New AI model writes better code"]["source_type"] == "rss"
    assert by_title["New AI model writes better code"]["source"] == "Example Tech Feed"
    assert by_title["New AI model writes better code"]["url_key"] == "https://example.com/posts/ai-model"
    assert by_title["Local team wins the football championship"]["topic"] == "sports"
    assert by_title["Local team wins the football championship"]["url_key"] == "https://example.com/posts/football-final"
    assert by_title["New AI model writes better code"]["published_at"].startswith("2026-12-30T08:00:00")
    detail = client.get(f"/api/v1/contents/{by_title['New AI model writes better code']['id']}").json()
    assert "Engineers released" in detail["body"] and "alert" not in detail["body"]


def test_import_rss_respects_max_items_and_dedup(client, monkeypatch):
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(SAMPLE_RSS, "application/xml"))
    first = client.post("/api/v1/contents/import", json={"rss_url": "https://example.com/feed.xml", "max_items": 1})
    assert first.status_code == 201, first.text
    assert first.json()["created"] == 1 and len(first.json()["items"]) == 1

    second = client.post("/api/v1/contents/import", json={"rss_url": "https://example.com/feed.xml", "use_ai": False})
    assert second.status_code == 201
    data = second.json()
    assert data["created"] == 1 and data["duplicates"] == 1
    assert [i["duplicate"] for i in data["items"]] == [True, False]
    assert len(data["errors"]) == 1
    assert client.get("/api/v1/contents").json()["total"] == 2

    # 再导一次：全部重复 → 200
    third = client.post("/api/v1/contents/import", json={"rss_url": "https://example.com/feed.xml"})
    assert third.status_code == 200 and third.json()["created"] == 0 and third.json()["duplicates"] == 2


def test_import_rss_invalid_document_returns_422(client, monkeypatch):
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher("<html><body>not a feed</body></html>", "text/html"))
    resp = client.post("/api/v1/contents/import", json={"rss_url": "https://example.com/feed.xml"})
    assert resp.status_code == 422 and "RSS/Atom" in resp.json()["detail"]

    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher("<html><body><div id='app'></div></body></html>", "text/html"))
    resp = client.post("/api/v1/contents/import", json={"url": "https://example.com/spa"})
    assert resp.status_code == 422 and "正文" in resp.json()["detail"]


def test_import_fetch_failures_are_clear_and_retryable(client, monkeypatch):
    def raise_err(exc):
        def fake(url, *, timeout=10.0, max_bytes=2_000_000):
            raise exc

        return fake

    # 临时网络错误 → 502 + X-Retryable: true
    monkeypatch.setattr(ce, "default_fetcher", raise_err(ce.FetchError("无法连接目标站点：timed out", retryable=True)))
    resp = client.post("/api/v1/contents/import", json={"url": "https://example.com/article"})
    assert resp.status_code == 502
    assert resp.headers.get("x-retryable") == "true"
    assert "抓取失败" in resp.json()["detail"] and "重试" in resp.json()["detail"]

    # 目标站点 4xx → 502 + X-Retryable: false
    monkeypatch.setattr(
        ce, "default_fetcher", raise_err(ce.FetchError("目标站点返回 HTTP 404", retryable=False, status_code=404))
    )
    resp = client.post("/api/v1/contents/import", json={"url": "https://example.com/missing"})
    assert resp.status_code == 502
    assert resp.headers.get("x-retryable") == "false"
    assert "404" in resp.json()["detail"]

    # 本机 / 内网地址：不发请求，直接 422
    calls: list[str] = []
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(SAMPLE_HTML, calls=calls))
    for blocked in ("http://127.0.0.1:8000/api", "http://localhost/admin", "http://10.0.0.8/secret", "ftp://example.com/a"):
        resp = client.post("/api/v1/contents/import", json={"url": blocked})
        assert resp.status_code == 422, blocked
    resp = client.post("/api/v1/contents/import", json={"rss_url": "http://192.168.1.1/feed.xml"})
    assert resp.status_code == 422
    assert calls == []
    assert client.get("/api/v1/contents").json()["total"] == 0


def test_import_requires_login_but_reading_is_public(client):
    client.cookies.clear()
    resp = client.post("/api/v1/contents/import", json={"text": AI_ARTICLE})
    assert resp.status_code == 401
    assert client.get("/api/v1/contents").status_code == 200
    assert client.get("/api/v1/contents/meta").status_code == 200
    assert client.get("/api/v1/contents/cnt_missing").status_code == 404


def test_import_validation_errors(client):
    assert client.post("/api/v1/contents/import", json={}).status_code == 422
    assert client.post("/api/v1/contents/import", json={"text": "   "}).status_code == 422
    both = client.post("/api/v1/contents/import", json={"text": AI_ARTICLE, "url": "https://example.com/a"})
    assert both.status_code == 422 and "只能提供一个" in both.json()["detail"]
    bad_topic = client.post("/api/v1/contents/import", json={"text": AI_ARTICLE, "topic": "cooking"})
    assert bad_topic.status_code == 422 and "topic" in bad_topic.json()["detail"]
    bad_text = client.post("/api/v1/contents/import", json={"text": "   \n\t  "})
    assert bad_text.status_code == 422
    too_long = client.post("/api/v1/contents/import", json={"text": "a " * 30000})
    assert too_long.status_code == 422 and "过长" in too_long.json()["detail"]
    assert client.get("/api/v1/contents").json()["total"] == 0


def test_list_filter_pagination_and_search(client, monkeypatch):
    ai = client.post("/api/v1/contents/import", json={"text": AI_ARTICLE, "title": "OpenAI ships a new large language model"}).json()["items"][0]
    sports = client.post("/api/v1/contents/import", json={"text": SPORTS_ARTICLE, "title": "Local team wins the football championship"}).json()["items"][0]
    hard = client.post("/api/v1/contents/import", json={"text": ACADEMIC_ARTICLE, "title": "Socioeconomic transformations and institutional frameworks"}).json()["items"][0]
    assert hard["difficulty"] == "C1" and hard["topic"] == "general"

    # 默认列表：按创建时间倒序
    listing = client.get("/api/v1/contents").json()
    assert listing["total"] == 3 and listing["pages"] == 1
    assert [i["id"] for i in listing["items"]] == [hard["id"], sports["id"], ai["id"]]

    # 主题过滤
    by_topic = client.get("/api/v1/contents?topic=ai").json()
    assert by_topic["total"] == 1 and by_topic["items"][0]["id"] == ai["id"]
    by_sports = client.get("/api/v1/contents?topic=SPORTS").json()
    assert by_sports["total"] == 1 and by_sports["items"][0]["id"] == sports["id"]

    # 难度过滤 + 组合过滤
    by_diff = client.get("/api/v1/contents?difficulty=c1").json()
    assert by_diff["total"] == 1 and by_diff["items"][0]["id"] == hard["id"]
    assert client.get(f"/api/v1/contents?topic=ai&difficulty={ai['difficulty']}").json()["total"] == 1
    other_diff = "A2" if ai["difficulty"] != "A2" else "C1"
    assert client.get(f"/api/v1/contents?topic=ai&difficulty={other_diff}").json()["total"] == 0

    # 分页
    page1 = client.get("/api/v1/contents?page=1&page_size=2").json()
    page2 = client.get("/api/v1/contents?page=2&page_size=2").json()
    assert page1["total"] == 3 and page1["pages"] == 2 and len(page1["items"]) == 2
    assert len(page2["items"]) == 1 and page2["items"][0]["id"] == ai["id"]
    empty_page = client.get("/api/v1/contents?page=3&page_size=2").json()
    assert empty_page["items"] == [] and empty_page["total"] == 3

    # 关键词搜索（标题 / 摘要 / 来源）
    assert client.get("/api/v1/contents?q=football").json()["total"] == 1
    assert client.get("/api/v1/contents?q=nomatchxyz").json()["total"] == 0

    # 来源类型过滤：加入一条网页导入
    monkeypatch.setattr(ce, "default_fetcher", _fake_fetcher(SAMPLE_HTML))
    web = client.post("/api/v1/contents/import", json={"url": "https://example.com/tech/ai-scans"}).json()["items"][0]
    by_source = client.get("/api/v1/contents?source_type=url").json()
    assert by_source["total"] == 1 and by_source["items"][0]["id"] == web["id"]
    facets = client.get("/api/v1/contents").json()["facets"]
    assert facets["source_types"] == {"text": 3, "url": 1}
    assert sum(facets["topics"].values()) == 4 and facets["difficulties"]["C1"] == 1

    # 非法分页参数
    assert client.get("/api/v1/contents?page=0").status_code == 422
    assert client.get("/api/v1/contents?page_size=1000").status_code == 422


def test_contents_meta_and_openapi(client):
    meta = client.get("/api/v1/contents/meta").json()
    topic_keys = [t["key"] for t in meta["topics"]]
    for key in ("ai", "technology", "sports", "science", "general"):
        assert key in topic_keys
    assert "general" in topic_keys and meta["difficulties"] == ["A2", "B1", "B2", "C1"]
    assert meta["reading_wpm"] == 200 and meta["source_types"] == ["text", "url", "rss"]

    schema = client.get("/api/openapi.json").json()
    for path in ("/api/v1/contents", "/api/v1/contents/import", "/api/v1/contents/meta", "/api/v1/contents/{content_id}"):
        assert path in schema["paths"], path
    assert "get" in schema["paths"]["/api/v1/contents"] and "post" in schema["paths"]["/api/v1/contents/import"]


def test_service_ingest_rss_with_injected_fetcher(client):
    """服务层直接调用（不经过 HTTP）：注入 fetcher，验证入库、去重与批量错误收集。"""
    from app.db import get_session_factory

    db = get_session_factory()()
    try:
        fetcher = _fake_fetcher(SAMPLE_RSS, "application/rss+xml")
        batch = ce.ingest_rss(db, "https://example.com/feed.xml", fetcher=fetcher, use_ai=False, max_items=5)
        assert batch.kind == "rss" and batch.feed_title == "Example Tech Feed"
        assert batch.created == 2 and batch.duplicates == 0 and len(batch.errors) == 1

        again = ce.ingest_rss(db, "https://example.com/feed.xml", fetcher=fetcher, use_ai=False)
        assert again.created == 0 and again.duplicates == 2
        assert db.query(ce.Content).count() == 2
    finally:
        db.close()
