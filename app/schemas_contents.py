"""Pydantic request models for the AI Content Engine（智能内容引擎）API."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ContentImportRequest(BaseModel):
    """内容导入请求：``text`` / ``url`` / ``rss_url`` 必须且只能提供一个。"""

    text: str | None = Field(default=None, description="直接粘贴的纯文本（也接受粘贴 HTML 源码，会自动清洗）")
    title: str | None = Field(default=None, max_length=300, description="标题（可选，默认从正文/页面推导）")
    url: str | None = Field(default=None, max_length=1000, description="网页文章 URL；若指向 RSS/Atom 源会自动按订阅源解析")
    rss_url: str | None = Field(default=None, max_length=1000, description="RSS / Atom 订阅源 URL")
    source: str | None = Field(default=None, max_length=200, description="来源名称（可选，默认取站点域名 / 订阅源标题）")
    topic: str | None = Field(default=None, max_length=40, description="手动指定主题 key（可选，默认按规则关键词自动分类）")
    use_ai: bool = Field(default=True, description="是否允许调用大模型生成摘要（未配置或失败时自动回退规则摘要）")
    max_items: int = Field(default=10, ge=1, le=50, description="RSS/Atom 源最多导入的条目数")
