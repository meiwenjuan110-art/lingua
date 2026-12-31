# LINGUA 词库扩展批量生成方案 v0.1

> 状态：执行中（第一批视频抽词进行中）｜日期：2026-12-31｜载体：Vikunja #73（BACKFILL-01）｜复用员工：后端开发-03（a-05）
> 依据：PROP-01 定稿 v2 §7 Q5=A（AI 自动归类与批量回填独立到 v0.3，须带 token 预算 / 月度成本记账 / 离线可重复执行脚本）

## 1. 背景与目标

「词扩展卡片」由 `app/services/rich_word.py` 调用模型生成，包含多义项、语体语气、日常用法、词组搭配、例句、派生词、近反义词与词源记忆，落 SQLite `word_details`（version=2）与 `data/cache/word_details.json`，缓存命中不重复请求。

当前视频导入时由 `detail_prewarm.py` 以 4 线程预生成新抽词；但**历史词库仍有大量词没有扩展卡片**。本任务以离线可重复执行脚本分批补齐，并守住 ¥300/月 AI 成本熔断线。

## 2. 数据口径核实（2026-12-31 19:15）

| 数据源 | 总量 | 已有扩展 | 缺扩展 |
| --- | ---: | ---: | ---: |
| `video_words` 去重（课程实际使用） | 5,412 | 4,046 | **1,366**（单词 707 + 短语 659） |
| `ecdict.sqlite` entries（单词） | 23,722 | 3,971 | 19,751 |
| `ecdict.sqlite` dict_phrases（短语） | 50,944 | 210 | 50,734 |
| 离线词库合计 | 74,666 | 4,181 | **约 70,480** |

用户反馈的「5.9 万个词没有扩展」属于**全量词库口径**（与上述 70,480 同量级，具体来源表待确认）。本方案按优先级分批，不一次性无预算全量请求。

## 3. 实测基线（2026-12-31 19:18）

- 模型：`qwen3.8-flash`（`https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`），`enable_thinking=false`、`max_tokens=2400`、`json_mode=true`。
- 单次调用：**15.12s / 1,935 tokens**（prompt 631 + completion 1,304），返回合法 JSON、字段完整。
- 小批 20 词（4 并发）：**60.9s 全部成功，0 失败**，平均 **3.05s/词、2,147 tokens/词**（估算）。
- 外推：
  - 视频抽词剩余 1,366 词：约 **70 分钟 / 294 万 tokens**；
  - 5.9 万词全量：约 **50 小时（2.1 天）/ 1.27 亿 tokens**；
  - 离线词库全量 70,480 词：约 **60 小时（2.5 天）/ 1.51 亿 tokens**。
- **官方单价（阿里云百炼 qwen3.8-flash，2026-12-31 核实）**：输入 **¥0.8/百万 token**（¥0.0008/千）、输出 **¥2.7/百万 token**（¥0.0027/千）、缓存命中输入 ¥0.1/百万、Batch Chat 5 折。
- **Token Plan 夜间折扣**：每晚 **22:00–次日 08:00（北京时间）**，qwen3.8-max / qwen3.8-flash 享 **4 折（优惠 60%）**，系统自动生效，无需报名或兑换码；本项目的 `token-plan.cn-beijing.maas.aliyuncs.com` 端点适用。
- 按实测单次 631 prompt + 1,304 completion 计，白天 **¥0.00403/词**，夜间 4 折 **¥0.00161/词**（缓存命中约 ¥0.00145/词）。
- **分口径成本**：
  | 口径 | 词数 | 白天原价 | **夜间 4 折** |
  | --- | ---: | ---: | ---: |
  | 课程实际用词（B1） | 1,366 | ¥5.5 | **¥2.2** |
  | 仅去重后单词（`ecdict.entries` 缺扩展） | 19,751 | ¥79.5 | **¥31.8** |
  | **用户所指 5.9 万去重全量** | **59,000** | ¥237.5 | **¥95.0（缓存命中约 ¥85.6）** |
  | 离线词库全量（单词+短语） | 70,374 | ¥283.3 | **¥113.3** |
- 结论：**「去重后 80 多块」正是夜间 4 折 + 缓存命中的 5.9 万全量成本（约 ¥85–95）**，无需只补单词。因此全量批次应安排在 22:00–08:00 夜间窗口执行，脚本 `--night-only` 保证白天不提交、到 08:00 自动停止，配合 `--max-cny 150` 硬熔断。

## 4. 脚本与执行方式

`scripts/backfill_word_details.py`（纯离线可重复执行，不改 `app/` 与前端热点）：

```
python scripts/backfill_word_details.py --source video --limit 1400 --concurrency 4 --max-tokens 5000000
python scripts/backfill_word_details.py --source all --night-only --concurrency 6 --max-cny 150 --price-in 0.0008 --price-out 0.0027 --discount 0.4
python scripts/backfill_word_details.py --source dict --dry-run
```

关键机制：
1. **优先级**：`--source video`（课程实际用到的词，最高价值）→ `dict`（按 `frq/collins` 高频优先）→ `phrases`。
2. **幂等**：`word_details` v2 与 `data/cache/word_details.json` 已有 key 自动跳过；`--force` 才重生成。
3. **断点续跑**：每条结果追加 `data/cache/backfill_word_details.jsonl`（含 `key/term/status/elapsed_s/est_tokens/est_cost_cny/error`），中断后重跑跳过 `status=ok`。
4. **预算熔断**：`UsageMeter` 包装 `rich_word.chat_completion` 保守估算 token 与成本，达到 `--max-tokens` 或 `--max-cny` 立即停止派发新任务；并发任务安全退出。
5. **失败隔离**：单条异常记入账本，不中断批次；AI 不可用时 `rich_word.get_detail` 返回离线兜底卡片并标 `offline`。

## 5. 分批计划与验收

| 批次 | 范围 | 预算上限 | 验收 |
| --- | --- | --- | --- |
| B1（进行中） | `video` 全部 1,366 条 | 500 万 est tokens | `word_details` 覆盖 `video_words` 100%，抽查 5 词字段完整、0 失败 |
| B2（22:00 夜间窗口） | `--source all --night-only` 连续跑去重全量 | ¥150 硬熔断（实际约 ¥85–113） | 成本记账准确、断点续跑复测通过、08:00 自动停 |
| B3（次日 22:00 如未跑完） | 同命令断点续跑至 5.9 万 / 70,374 全量 | 遵守 ¥300/月总熔断 | 全量完成、月度账单不超熔断线 |

**执行条件**：夜间 4 折后成本落在用户认知的「80 多块」区间，待用户确认放开后由值守调度器在 22:00 自动启动、08:00 自动停止，无需人工逐批触发。

## 6. 风险与不做清单

- 模型输出质量：`rich_word.get_detail` 已有 JSON 结构校验与离线兜底，异常条目留账本可单独重跑。
- 数据文件体积：`word_details` 每条约 2–3KB，5.9 万条约 150–180MB SQLite，需观察查询性能（Phase 1 索引优化时复核）。
- 不做：不在本任务内改 `app/` 接口、前端词卡 UI 或 PROP-01 的 AI 自动六类归类（Q5 明确分开）。
