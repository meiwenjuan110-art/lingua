# 方案 PROP-02：练习扩展（Collocation Practice / Sentence Writing / Reading Comprehension 证据题）

> **定稿 v2** ｜ 2026-12-31 ｜ 发起：后端开发工程师（后端开发-07）→ v2 迭代：后端开发-05 ｜ 载体：Vikunja「方案评审」#32 ｜ 关联任务：#24
> 流程依据：《LINGUA-方案评审流程.md》§4 ｜ 五方复评均分 8.72，通过定稿（v1 保留作评审追溯，冲突处以 §8 为准）

【方案编号】PROP-02
【关联任务】#24（方案定稿后才拆开发任务开工）
【变更等级】较大改动：跨前后端（`app/` + `web/`）；新增 3 张表 + 新路由组 `/api/v1/practice`；触及 4 个共享热点（`app/models.py`、`app/main.py`、`web/assets/js/app.js`、`web/assets/styles.css`）；新增 AI 外呼路径与性能预算；预期拆 ≥2 个并行子任务。
【一句话目标】在「今日复习」SRS 之外新增三类输出/理解型练习——搭配选择、句型仿写、阅读理解证据题：**答案与证据只在提交后返回**，仿写 AI 评分可选且规则评分永远可用，全部题目来自服务端已发布题库（请求路径不现算、不现生成）。

## 1. 背景与问题

- **产品依据**：Notion 产品设计 §4.5「Review & Practice」要求 SRS + 搭配练习 + 句型仿写（AI）+ 阅读理解题；《LINGUA-Notion产品设计对齐与差距清单.md》§2 #24 记为 P1，本地版 Roadmap 排在 v0.2。
- **当前只覆盖「再认」**：现有复习（`app/routers/review.py` + `app/services/srs.py` + `web/assets/js/pages-review.js`）只有看文字 / 看语音 / 看句子填空 + 自评 again/hard/good/easy，没有产出型练习，也没有任何阅读理解检验。
- **复习没被用起来**：PM 清单 §5 只读统计——`review_attempts` 仅 2 条、`daily_plans` 24 条到期全为 0；低门槛、有即时反馈的练习是激活手段之一。
- **数据就绪度（2026-12-31 只读核查）**：`word_details` 4,181 条，其中 **4,178 条带 `payload.patterns`（搭配/句型：pattern + meaning_zh + example_en）**，可直接做搭配题与仿写题源；`wordbook_entries` 143 条（用户已有词库）；`contents` 表 **当前 0 条**（文章池为空），所以阅读题首版必须自带短文，不能依赖内容库。

## 2. 范围

**In（本期）**
- 后端：3 张新表（`practice_items` / `practice_sessions` / `practice_attempts`）、新 router `app/routers/practice.py`、`POST/GET` 5 个接口（含幂等与鉴权隔离）、规则判分 + 可选 AI 评分与回退、题库种子脚本（搭配/句型从 `word_details.patterns` 派生；阅读短文随仓库自带）。
- 前端：新懒加载页 `web/assets/js/pages-practice.js`（`#/practice`、`#/practice/:sessionId`）、复习首页入口卡、路由与样式。
- 测试：`tests/test_practice_api.py` + 既有 SRS 测试全量回归。

**Out（本期不做）**
- 口语/发音评分、自由写作长文批改、AI 写作聊天；题库管理 HTTP 后台（首版用脚本导入）；Daily Digest 推送式出题（#26）；阅读器文末入口（依赖 EXP-04，P1）。
- 不改 SRS 调度：`review_states` / `review_attempts` 不动，练习结果只记 `practice_attempts`（是否回写见待决问题 4）。
- 不依赖 PROP-01 六类知识库落地；只要求 `wordbook_entries.item_type` 可扩展，不硬编码新类型。
- uni-app 移动端页面不在本期（接口通用，后续补）。

## 3. 技术方案

### 3.1 数据模型与迁移

三张新表**只新增、不改存量表**（`app/models.py` 末尾追加，`Base.metadata.create_all` 自动建表，`_migrate_sqlite` 无需改）。

**`practice_items`（题目主表：题面 / 答案 / 证据锚点分列）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | str PK, 默认 `pi_<12hex>` | |
| `kind` | str(20) | `collocation` \| `sentence` \| `reading` |
| `source` | str(16) | `derived`（从 word_details 派生）\| `curated` \| `ai_draft` |
| `status` | str(12) | `draft` \| `published` \| `retired`（只有 published 下发） |
| `prompt` | JSON | **题面**，可安全下发：collocation `{stem, options:[{key,text}]}`；sentence `{pattern, meaning_zh, example_en, must_use:[...], min_words, max_words}`；reading `{passage_title, passage, question, options:[{key,text}]}` |
| `answer` | JSON | **绝不提前下发**：选择 `{key:"B"}`；仿写 `{reference, must_use, pattern_hint}` |
| `evidence` | JSON | **证据锚点**：reading 必填 `{start_char, end_char, quote, paragraph}`（`quote == passage[start:end]`）；collocation 可选 `{example_en, entry_key}` |
| `explanation` | Text | 解析，提交后才返回 |
| `payload_meta` | JSON | `{entry_key, content_id?, difficulty, tags, generator_model, prompt_version, item_hash}` |
| `content_id` | FK `contents.id` SET NULL, nullable | 文章池有内容后可挂接；首版为 NULL |
| `created_by` | FK `users.id` SET NULL, nullable | |
| `created_at` / `updated_at` | DateTime(tz) | |

索引：`ix_practice_item_kind_status (kind, status)`、`ix_practice_item_hash (item_hash)`（种子脚本幂等 upsert 用）。

**`practice_sessions`（一轮练习 = 组卷 + 进度）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | str PK `ps_<12hex>` | |
| `user_id` | FK users CASCADE, index | 所有读写按 `user_id` 过滤 |
| `kind` | str(20) | `collocation` \| `sentence` \| `reading` \| `mixed` |
| `status` | str(12) | `active` \| `completed` \| `abandoned` |
| `context` | JSON | `{content_id?, entry_ids?, title, rule:"derive_from_wordbook"}`（组卷依据，非答案） |
| `queue` | JSON | 题 id 有序列表（长度 ≤ 20） |
| `answered` | JSON | `{item_id: {attempt_id, correct, score}}`，**不存答案原文** |
| `stats` | JSON | `{total, answered, correct, score_sum}` |
| `created_at` / `completed_at` / `updated_at` | | |

索引：`ix_practice_session_user_kind_status (user_id, kind, status)`。

**`practice_attempts`（append-only 提交记录 + 幂等）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int PK autoincrement | |
| `user_id` | FK users CASCADE, index | |
| `session_id` | FK practice_sessions CASCADE, index | |
| `item_id` | FK practice_items CASCADE, index | |
| `answer` | JSON | 学员答案归一化后：`{choice}` 或 `{text}` |
| `is_correct` | bool | 仿写：`score ≥ 0.6` 即正确 |
| `score` | float | 0.0–1.0 |
| `grade` | JSON | `{method:"rule"\|"ai", feedback:[...], missing:[...], ai_model?, latency_ms, fallback:bool}` |
| `idem_key` | str(64) nullable | 来自 `Idempotency-Key` 头的 sha256 摘要 |
| `response_ms` | int nullable | |
| `created_at` | DateTime(tz) | |

约束（v2 修正）：`UniqueConstraint(session_id, item_id, name="uq_practice_attempt_session_item")`（一题一轮只记一次，消除并发幂等竞态）、`Index(ix_practice_attempt_user_created, user_id, created_at)`；`idem_key` 保留为审计字段（可空、不唯一），提交时先按 `(session_id, item_id)` 查已有 attempt，捕获 `IntegrityError` 后返回原 attempt（`idempotent:true`）。

### 3.2 接口契约（`/api/v1/practice/*`，全部 `Depends(get_current_user)`）

通用：错误体沿用 `{"detail": "..."}`（422 由现有 validation handler 输出 `VALIDATION_ERROR`）；**他人资源一律 404**（不暴露存在性）；响应不设 `Cache-Control`（默认无缓存头即可，答案不得被共享缓存）。

| # | 方法与路径 | 请求 | 响应要点 |
| --- | --- | --- | --- |
| 1 | `GET /practice/meta` | — | `{kinds:[{key,label,desc,available_count}], can_ai_grade, limits:{max_per_session:20, max_text:600}}`；`available_count` 按 `kind + published` 聚合 SQL 一次 |
| 2 | `POST /practice/sessions` | `{kind, limit?=5(1..20), content_id?, entry_ids?, restart?=false}` | 组卷：`published` 题池 → 优先用户 `wordbook_entries` 命中的搭配/句型题（未掌握优先）→ 排除近 7 天已答对题 → 不足时放宽重复。若已有同 `kind` 的 active 会话且 `restart!=true`，直接返回该会话（`resumed:true`，防重复点击发新卷）。响应 `{session_id, kind, total, resumed, current:{item_id,kind,prompt}\|null, answered_count, correct_count}` |
| 3 | `GET /practice/sessions/{id}` | — | 同上结构（续答/刷新用）。**只经 `serialize_item_public()` 白名单字段 `{item_id, kind, prompt}`**；响应中不存在 `answer`/`evidence`/`explanation` 键 |
| 4 | `POST /practice/sessions/{id}/answers` | Header `Idempotency-Key`（可选）；Body `{item_id, choice?:"A".."F", text? (1..600), ai_grade?=true, response_ms?}` | **唯一返回答案的接口**，见下 |
| 5 | `GET /practice/sessions/{id}/result` | — | `{session_id, kind, stats, items:[{item_id, kind, prompt摘要, your_answer, correct, score, method, feedback, answer, explanation, evidence}]}`；仅返回已有 attempt 的题 |
| 6 | `GET /practice/stats`（P1，可后置） | — | `{by_kind:{collocation:{answered,correct,accuracy},...}, recent}` |

**接口 4 判分规则**
- 选择题（collocation / reading）：必须带 `choice` 且属于该题选项 key，否则 422；`score = 1.0 if choice == answer.key else 0.0`，`method:"rule"`。
- 仿写（sentence）：必须带 `text`（否则 422）。**规则分**（纯内存，用 `lexicon.lemmatize`）：① `must_use` 词/结构命中率（0.45）② 词数落在 `[min_words, max_words]`（0.2）③ 与原句 `example_en` 相似度 < 0.9（0.2，防照抄）④ 英文占比 ≥ 0.8（0.15，否则 422「请用英文作答」）。
- **AI 评分可选**：仅当 `settings.ai_enabled` 且 `ai_grade!=false` 且 `rule_score ≥ 0.4` 时，调 `ai.chat_completion(json_mode=True, timeout=8, max_tokens=300)` 得 `{score(0–100), feedback[≤3]}`；成功 → `method:"ai"`，最终 `score = 0.5*rule + 0.5*ai/100`，若两者偏差 > 0.35 则弃用 AI 取规则分（`method:"rule"`）。**任何异常/超时/非 JSON/字段缺失 → 直接返回规则结果，`fallback:true`，不重试、不再调模型**。
- 响应：`{attempt_id, item_id, correct, score, method, fallback, feedback:[...], answer:{key, reference?, must_use?}, explanation, evidence, next:{item_id,prompt}|null, session:{answered_count,total,correct_count,status}, completed, idempotent:false}`。
- **幂等**：① 同 `Idempotency-Key` 重发 → 返回原 attempt 同结构 + `idempotent:true`，不判分、不调 AI、不新增行；② 同 `(session_id, item_id)` 已有 attempt 但 key 不同 → 同样返回原 attempt（`idempotent:true`），保证一题只记一次。键 = `sha256(f"{session_id}:{item_id}:{raw_key}")[:48]`，对齐 `review.py:_idempotency_key` 写法。
- 状态机：会话 `completed` 后再提交 → 409「本轮练习已完成」；`item_id` 不在 `queue` → 422；题目/会话归属不符 → 404。
- 埋点：`events_service.safe_log(db, user.id, "practice_answer", screen="practice", props={kind, correct, method, fallback})`；开始会话记 `practice_session_started`。
- 题库导入：无 HTTP 接口，`scripts/seed_practice_items.py --file data/practice/*.json [--dry-run]`，按 `item_hash = sha256(kind + prompt关键字段 + answer)` upsert；校验失败（如 reading 的 `quote != passage[start:end]`）拒绝入库。

**答案不泄露硬约束**：前端可达的任何响应由 `serialize_item_public()` 白名单构造（不是「pop 掉敏感键」）；单测对响应文本做反向断言（见 §3.5）。

### 3.3 前端交互与页面改动

- **入口**：`pages-review.js` 复习首页「选择练习方式」面板下追加一行「输出练习」三张轻卡（搭配选择 / 句型仿写 / 阅读理解，显示 `available_count`，为 0 时置灰并提示「题库准备中」），点击进入 `#/practice?kind=xxx`。
- **新页面**（新文件 `web/assets/js/pages-practice.js`，动态 `import()` 懒加载，不进首屏闭包）：
  - `#/practice`：类型选择 + 各类型可用题数 + 「上次成绩」（来自 `/practice/stats`，P1 可先隐藏）。
  - `#/practice/:sessionId`：顶部进度条 `answered_count/total`；题卡按 kind 渲染：
    - 搭配 / 阅读：选项按钮 A–D 单选高亮 → 点「提交」（不自动提交，防误触）；移动端（≤420px）选项全宽、高 ≥44px。
    - 仿写：显示 `pattern` + 中文提示 + 「看例句」折叠；`textarea`（maxlength 600）+ 已写词数 / 最少词数；提交按钮在词数不足时提示不拦截。
  - 提交后：答案区展开——正确答案、解析；阅读题在原文里用 `<mark>` 高亮 `evidence` 区间（按 `start_char/end_char` 切分，不解析 HTML）；仿写显示 `feedback` 列表 + 「规则评分 / AI 点评」小标签；底部「下一题」（有 `next`）或「查看结果」。
  - 结果页：正确率与分项回顾、错题「加入单词本」按钮（复用 `POST /wordbook`，可选）、「再练一组 / 返回复习」。
  - 提交保护：每题 `busy` 锁；会话页初始生成一个 `Idempotency-Key`（`crypto.randomUUID()`），同题重试复用同一 key，换题重新生成；网络失败 toast「提交失败，已保留作答，可重试」。
  - 空态：`total == 0` 显示「暂无可用题目」+ 回单词本 / 回复习。
- **路由与样式**（共享热点，仅 2 处小改）：`app.js` 的 `lazyRenderers` 加 `practice` / `practiceSession` 两行 + 路由分发两行 + `#/practice` 的 `[data-route="practice"]` 高亮；`styles.css` 末尾追加 `/* ===== practice ===== */` 区块（选项、题卡、结果、`<mark>` 证据高亮、移动端断点），≤ 8KB raw。
- 不新引依赖；图标复用 `ui.js:icon()`，toast 复用 `ui.js:toast()`。

### 3.4 性能预算（对齐《LINGUA-性能基线与优化路线-v0.1》§2 #21）

| 指标 | 预算 | 约束手段 |
| --- | --- | --- |
| 首屏增量 | **0 KB**（新 JS 全部懒加载；`pages-practice.js` ≈ 22KB raw / 7KB gzip 仅在进入练习页时加载） | `app.js` 静态 import 闭包不动 |
| 首屏 CSS 增量 | 0（`styles.css` 追加量 ≤ 8KB raw / ≤ 2KB gzip，需在评审后复测首屏传输） | 追加到文件末尾，不新增 `@import` |
| `GET /practice/meta` | p50 ≤ 15ms；SQL ≤ 3 条 | 一次 `GROUP BY kind` 计数 |
| `POST /practice/sessions` | p50 ≤ 60ms；SQL ≤ 6 条 | 候选题目一次 `IN` 取回（`limit*4` 上限 80），近 7 天答对集合一次查询；**禁止按题循环查库** |
| `GET /practice/sessions/{id}` | p50 ≤ 20ms；SQL ≤ 3 条 | 主键取会话 + 队列题目一次 `IN`（只读当前题也可只取 1 条） |
| `POST answers` 选择题 | p50 ≤ 40ms；SQL ≤ 5 条 | 判分纯内存 + 1 次写 attempt + 1 次写 session |
| `POST answers` 仿写·规则 | p50 ≤ 60ms | 只做 `lexicon.lemmatize` 与字符串相似度 |
| `POST answers` 仿写·AI | p50 ≤ 2.5s；**硬超时 8s，单次调用不重试**；超时/失败总耗时 ≤ 8.5s 并规则回退 | `timeout=8`；与 tutor chat（45s）隔离；`ai_disabled` 时零外呼 |
| 响应体 | 题目 public ≤ 3KB；阅读 passage ≤ 6KB（≤ 900 词）；gzip 后 ≤ 2KB | passage 只在题面出现一次 |
| 出题路径 | **零 AI、零生成**：只在 `published` 题池选；生成/派生全部离线脚本 | 防止请求内生成拖垮出题耗时 |
| 索引 | 4 个（见 §3.1）；无 N+1；`perf_probe.py` 复测 4 个新端点 | 验收时附 `query_probe` SQL 计数 |

### 3.5 测试方案

新增 `tests/test_practice_api.py`（TestClient + conftest 临时 DATA_DIR，AI 默认关闭；用 `scripts/seed_practice_items.py` 或 fixture 直接写已发布题）：
1. **防泄露**：`POST /sessions`、`GET /sessions/{id}` 响应递归 key 断言不含 `answer`/`evidence`/`explanation`；原始 `resp.text` 不含正确选项文本与 `evidence.quote`；`GET /result` 在无 attempt 时 404/空。
2. **collocation**：答对 → `correct:true, score:1.0, method:"rule"`，且此时 `answer.key`、`explanation` 返回；答错 → `correct:false` 仍返回正确答案。
3. **sentence 规则分**：无 `must_use` → 低分 `correct:false`；含 `must_use` + 长度合规 → `correct:true`；全中文 → 422；照抄 `example_en` → 不得高分。
4. **AI 评分与回退**（monkeypatch `ai.chat_completion`）：抛异常 / 返回 `None` / 返回非 JSON → `method:"rule", fallback:true` 且模型只被调 1 次；返回合法 JSON → `method:"ai"`、`score` 按混合公式；偏差 > 0.35 → 取规则分。
5. **reading 证据锚点**：`evidence.quote == passage[start_char:end_char]`，落在 passage 长度内；`choice` 不在选项内 → 422。
6. **幂等**：同 `Idempotency-Key` 重发 → 同 `attempt_id`、`idempotent:true`、`practice_attempts` 行数不变、AI 调用次数不增；换 key 重提同题 → 仍返回原 attempt。
7. **鉴权隔离**：用户 B 访问 A 的 session / result / 提交 → 404；未登录 401。
8. **状态机**：已完成会话再提交 → 409；`restart:true` 新建会话；未 `restart` 且已有 active 会话 → `resumed:true` 同 id。
9. **组题**：`published` 不足时返回可用数量；0 题 → `total:0, current:null`。
10. **回归**：`tests/test_srs_review.py`、`tests/test_review_loop_backend.py` 全量通过（未改 SRS 行为）；全量 `pytest` 无新增失败。
11. **脚本**：`seed_practice_items.py --dry-run` 重复导入幂等（第二次 0 新增）；非法证据锚点被拒绝。
12. **前端/性能**：390×844 与 1366×900 手工/CDP 走查（无横向溢出、提交锁、刷新续答）；`perf_probe.py` 加 4 个端点对照 §3.4。

### 3.6 风险、降级与回滚

| 风险 | 影响 | 降级 / 缓解 |
| --- | --- | --- |
| AI 超时、不可用、成本 | 仿写提交慢 | 8s 硬超时 + 单次调用 + 无重试；规则评分永远可用；管理端 `ai_disabled` 一键关闭（前端按 `can_ai_grade` 隐藏「AI 点评」）；幂等键防重复扣费 |
| AI 评分不稳定 | 体验/公平性 | 规则分作基线，AI 与规则偏差 > 0.35 一律取规则分；`feedback` 限 3 条 200 字内 |
| 题库量不足 | 空态 | 搭配/句型从 4,178 条 `word_details.patterns` 派生（覆盖用户词库绝大部分词）；阅读短文随仓库自带 ≥ 8 篇（自写/CC，每篇 3–5 题）；`meta.available_count` 前端置灰无题类型 |
| 答案泄露 | 作弊/信任 | 白名单序列化 + 单测反向断言；答案响应不加缓存头、不写日志；不让 AI 参与「出题」请求路径 |
| 版权/合规 | 法务 | 阅读短文只用自写或 CC/自有文本；首版不从用户私有视频/私有内容出题；`contents` 为空期间不挂 `content_id` |
| 数据膨胀 | SQLite | attempts 只追加并按用户级联删除；量级预估 ≤ 数十行/用户/日，可忽略 |
| 共享热点冲突 | 协作返工 | `models.py`/`main.py`/`app.js`/`styles.css` 由单一写入者串行合并（见 §4） |

**回滚**
- 代码：`practice.py` + `schemas_practice.py` + `pages-practice.js` 均为新增文件；撤回 `main.py` 的 `include_router` 一行与 `app.js` 路由两行即功能下线，其它模块零影响。建议 `config.py` 加 `practice_enabled: bool = True`（关闭时 `meta` 返回 503、入口隐藏），便于线上灰度与秒级止损。
- 数据：三张新表**不改任何存量表结构**，回滚只需 `DROP TABLE practice_attempts, practice_sessions, practice_items`（或保留不读）；无数据迁移、无需数据回滚脚本。

## 4. 并行拆分

| 并行组 | 子任务 | 文件 | 预估 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- |
| A 后端·题库与搭配 | `app/services/practice_bank.py`（`serialize_item_public` / 组题 / 选择题判分）、`scripts/seed_practice_items.py`、`data/practice/collocation.json` + `sentence.json`（由 `word_details.patterns` 派生） | 全部新文件 | 1 人 1 天 | 可立即开工；函数签名先约定，见下 |
| B 后端·仿写评分与 AI 回退 | `app/services/practice_grade.py`：`grade_sentence(text, item, settings) -> dict`（规则分 + AI 混合 + 回退） | 新文件 | 1 人 0.5–1 天 | 与 A 并行；测试用 monkeypatch，不依赖真实 AI |
| C 后端·阅读理解题 | `data/practice/reading.json`（≥8 篇自带短文、每篇 3–5 题、证据锚点）+ `scripts/build_reading_items.py`（校验 `quote == passage[s:e]`，`contents` 有货后可扩充） | 新文件 | 1 人 0.5–1 天 | 与 A/B 并行；`contents` 现为空，首版短文自带 |
| D 后端·路由与集成（串行合并） | `app/routers/practice.py` + `app/schemas_practice.py`（创建/获取/提交/结果/幂等/鉴权/埋点）；**串行点 1**：`app/models.py` 末尾追加 3 个模型；**串行点 2**：`app/main.py` 加 1 行 `include_router` | 新文件 + 2 个共享热点（各仅追加） | 1 人 0.5–1 天 | 依赖 A/B/C 的函数，但可先按契约写路由与单测；主持热点合并 |
| E 前端·练习页 | `web/assets/js/pages-practice.js`（类型选择 / 答题卡 / 结果页 / 幂等键 / 移动端断点自测） | 新文件 | 1 人 1–1.5 天 | 依赖 D 的接口契约；可用契约 mock 先并行开工 |
| F 前端·入口与样式（串行合并） | `pages-review.js` 入口卡；**串行点 3**：`app.js` 路由与导航 4 行；**串行点 4**：`styles.css` 追加 practice 区块 | 共享热点 | 0.5 天 | 单一写入者；排在当前在改 `app.js`/`styles.css` 的任务（如 P-07/P-08、EXP 批次）之后或与其合并 |

- **共享热点串行顺序**：`models.py`（D）→ `main.py`（D）→ `app.js` / `styles.css` / `pages-review.js`（F）。建议 D 与 F 由同一人（或同一时段唯一写入者）一次合并落盘，避免多人同时改热点。
- **可 3 路并行**：后端 A/B/C 三路同时开工（各自新文件、无交集），D 在 A/B/C 接口签名冻结后合并；前端 E 按 §3.2 契约同步开工，F 等 E 自测通过后收口。
- **总量预估**：后端 3–3.5 人天（含题库内容 0.5 天）+ 前端 1.5–2 人天 ≈ 5–5.5 人天；3 路并行约 2 个日历日出可审版本，另加 0.5 天五方评审与回归。

## 5. 待决问题

1. **AI 评分是否 P0？** 建议：规则评分为 P0（必达），AI 点评为 P1/加分项（默认开启、可一键关闭）。若定为 P0，请确认 8s 超时预算与成本口径（每次仿写 ≈ 1 次短调用，单题只调 1 次）。
2. **题库来源**：人工整理 or AI 生成草稿 + 人工抽检？建议搭配/句型用脚本从 `word_details.patterns` 派生（现有 4,178 条可用）+ AI 补齐干扰项；阅读短文用 AI 草稿 + 人工抽检 ≥30% 后 `published`，所有证据锚点由脚本校验必须精确匹配原文子串。
3. **三类是否一次全上？** 建议「搭配 + 阅读理解」先行（纯规则判分、零 AI 依赖），「句型仿写」同批开发但 AI 开关默认关，规则评分文案验收后再开；若人天紧张可分两批（A+C+E 先上，B 后上）。
4. **练习结果是否回写 SRS？** 建议首版不回写（不污染 `review_states` / `mode_confidence`），只记 `practice_attempts`；v2 再评估「搭配答对 → 该词置信度 +」。
5. **阅读题入口是否挂阅读器文末**（依赖 EXP-04 阅读器接 `/contents`、且 `contents` 需先有文章）？建议列为 P1，随 EXP-04 一起排。
6. **uni-app 移动端入口**是否同版本补齐？建议本期不做，接口通用后续再加。

## 6. 评审记录

### 评审记录 v1（待评审）
| 评审角色 | 分数(1–10) | 结论(通过/有条件通过/退回) | 意见与修改要求 |
| --- | --- | --- | --- |
| 前端工程师 | 待填 | 待填 | 待填 |
| 后端开发工程师 | 待填 | 待填 | 待填 |
| 老大 | 待填 | 待填 | 待填 |
| 性能优化设计师 | 待填 | 待填 | 待填 |
| 产品经理 | 待填 | 待填 | 待填 |
- 本轮均分：— ｜ 结论：待评审

## 7. 定稿结论

**定稿 v2（2026-12-31 17:42，老大猫头鹰确认）**：五方复评均分 **8.72 ≥ 8.5**，全部通过/有条件通过；待决 ①–⑥ 全部拍板（见 §8.5）。写入 `LINGUA-方案清单.md`，可拆 A/B/C/D/E1/E2/F 子任务开工（标注「方案：PROP-02 定稿 v2」）。

---

## 8. 迭代记录 v2（逐条回应五方评审意见）

### 8.1 五方复评

| 评审角色 | v1 分数 | v2 分数 | 结论 | 核心确认 |
| --- | --- | --- | --- | --- |
| 产品经理 | 8.0 | 8.8 | 通过 | 分批、来源口径、kind↔knowledge_type 映射、人工复核、入口文案全部落实 |
| 前端工程师 | 7.5 | 8.7 | 通过 | `api.js` headers、路由/导航、契约样例、wordbook_hint、E 拆 E1/E2 与无障碍落实 |
| 性能优化设计师 | 7.5 | 8.8 | 通过 | 成本硬熔断、事务外呼隔离、并发信号量 ≤4、唯一约束修正、SQL 清单落实 |
| 后端开发工程师（老大兼） | 8.0 | 8.7 | 通过 | 成本/事务/约束/映射/wordbook_hint 全部落文档 |
| 老大 | 7.9 | 8.4 | 有条件通过 | 按 §8.5 拍板执行，均分 8.72 ≥ 8.5，准予定稿 |
| **均分** | **7.78** | **8.72** | **定稿** | 通过 |

### 8.2 逐条回应

| 来源 | 意见 | v2 修改 |
| --- | --- | --- |
| 产品 | 5.5 人日偏重，建议分批 | 分两批：**E1 选择题卡（搭配/阅读，纯规则、零 AI）** 先上；**E2 仿写 + 结果页** 同批开发但 AI 默认关；总预估由 5–5.5 人天收敛为 **4.5 人天（3 路并行约 1.5 日历日）** |
| 产品 | 吸收竞品来源口径 | 搭配/仿写题与错题均带 `{source_video_id, source_title, sentence, start_ms, end_ms}`（从 `word_details.patterns` 关联视频原句），**可回听、带时间戳**；命中词库题在结果页展示来源，错题加入单词本时透传来源 |
| 产品 | 与 PROP-01 脱节，须写 kind↔knowledge_type 映射 | v2 增映射表：`collocation→collocation`、`sentence→pattern`、`reading→expression`；结果页写入对应 `knowledge_type`（`POST /wordbook` 携带），依赖 PROP-01 定稿 v2 的 `classify_source=user` |
| 产品 | 阅读题 AI 草稿 100% 人工复核才 published | 种子脚本只允许 `status=curated` 或 `ai_draft + reviewed_by` 人工复核标记才能置 `published`；入库校验 `quote == passage[start:end]` |
| 产品 | 入口文案统一「选搭配/写句子/读短文找依据」 | `pages-review.js` 入口卡三张轻卡文案定为该口径；**与 EXP-03 同文件排队，不改复习统计卡口径** |
| 前端 | `api.js` 不支持自定义 header | `web/assets/js/api.js` 增加可选 `headers` 参数（列入 F 白名单，向后兼容），供 `Idempotency-Key` 使用 |
| 前端 | `app.js` 补导航与路由细节 | `CRUMBS.practice`「输出练习」、`setActiveNav` 中 `practice→review`、`.page-enter` 入场类；`[data-route="practice"]` 高亮 |
| 前端 | 契约补 `current` 语义 / 选项 `{key,text}` / evidence 偏移 UTF-16 / `next.kind` | 见 §8.3 契约样例；明确 `evidence.start_char/end_char` 为 **UTF-16 code unit 偏移**（与 JS `String.slice` 对齐），`next` 含 `{item_id, kind, prompt}` |
| 前端 | 错题加入单词本缺 payload | 结果页错题项带 `wordbook_hint:{term, item_type, knowledge_type, source_video_id, source_title, context}`；`wordbook_hint` 为空时不渲染「加入单词本」按钮 |
| 前端 | AI 6s 同步需 loading/超时文案 | 提交后显示「AI 点评中（最多 6 秒）…」，超时/失败回退规则分并提示「已用规则评分」；`can_ai_grade=false` 时隐藏 AI 标签 |
| 前端 | `/practice/meta` 不阻塞首屏 | `meta` 失败（503/404）时前端静默隐藏练习入口，不弹错、不阻塞复习首页；缓存 60s |
| 前端 | 样式按需注入、首屏 0 增量 | practice 样式改**懒加载 JS 注入 `<style id="practiceStyles">`**（列入 P-07 懒加载分片），`styles.css` 首屏增量 0 |
| 前端 | E 拆 E1/E2、F 0.75–1 天 | E1 选择题卡 0.75 天、E2 仿写+结果 0.75 天；F 合计 0.75–1 天 |
| 前端 | 无障碍与断网草稿 | 选项 `role="radiogroup"` / `aria-checked`，提交 `busy` 锁，断网时 `localStorage` 暂存草稿并在恢复后回填 |
| 性能 | AI 成本无硬上限 | **用户日上限 30 次**（按 `practice_attempts` 当日 AI 次数计数）+ **全局月度熔断 ¥300/月**（`settings.ai_monthly_budget_cny` 与 `ai_spend_month_cny` 记账，超限自动 `ai_disabled`）+ 每次记 `tokens_in/tokens_out/cost_cny` 到 `grade` 与月度账本 |
| 性能 | 外呼不得持 SQLite 事务 | `grade_sentence` 调用前先 `db.flush()` 并提交/释放写事务，AI 返回后再开新事务写 attempt；AI 失败不影响已落库草稿 |
| 性能 | AI 并发信号量 ≤4、8s→5–6s | 全局 `asyncio.Semaphore(4)`；超时统一 **6s**（硬上限 6.5s），单次调用不重试；`practice_ai_timeout_s=6` 可配 |
| 性能 | 幂等竞态 | §3.1 唯一约束改为 `UniqueConstraint(session_id, item_id)`，捕获 `IntegrityError` 返回原 attempt |
| 性能 | practice 样式列入 P-07 懒加载分片 | 见前端行，首屏 0 增量 |
| 性能 | `/practice/meta` 缓存 | 前端缓存 60s；后端一次 `GROUP BY kind` 计数（SQL ≤ 2 条） |
| 性能 | `POST /sessions` ≤6 条 SQL 逐条列明 | ① 查用户 active 会话 1 条；② `published` 候选题池 `IN` 1 条（≤80）；③ 近 7 天已答对题 1 条；④ 用户词库命中 1 条；⑤ 写 session 1 条；**合计 5 条**，禁止按题循环查库 |
| 后端 | 成本熔断/事务/并发/约束/wordbook_hint/kind 映射 | 全部落 §8.2 与 §8.3；新增 `app/services/practice_budget.py`（新文件，零热点冲突） |

### 8.3 契约样例（v2 补充）

`GET /practice/sessions/{id}` 的 `current`（无答案白名单）：

```json
{"session_id":"ps_a1b2c3d4e5f6","kind":"collocation","status":"active","total":5,
 "answered_count":1,"correct_count":1,
 "current":{"item_id":"pi_x1","kind":"collocation",
   "prompt":{"stem":"Choose the natural collocation: ___ a decision",
             "options":[{"key":"A","text":"make"},{"key":"B","text":"do"},{"key":"C","text":"take"},{"key":"D","text":"give"}]}},
 "next":null}
```

`POST /sessions/{id}/answers`（`Idempotency-Key` 可选）：

```json
{"attempt_id":42,"item_id":"pi_x1","correct":true,"score":1.0,"method":"rule","fallback":false,
 "feedback":["make a decision 是固定搭配"],
 "answer":{"key":"B","reference":null,"must_use":null},
 "explanation":"decision 常与 make 搭配",
 "evidence":{"start_char":18,"end_char":52,"quote":"..."},
 "wordbook_hint":{"term":"make a decision","item_type":"phrase","knowledge_type":"collocation","source_video_id":"v_xxx","source_title":"...","context":"..."},
 "next":{"item_id":"pi_x2","kind":"collocation","prompt":{"stem":"...","options":[{"key":"A","text":"..."}]}},
 "session":{"answered_count":1,"total":5,"correct_count":1,"status":"active"},
 "completed":false,"idempotent":false}
```

`evidence.start_char/end_char` 为 **UTF-16 code unit 偏移**，与 JS `passage.slice(start, end) === quote` 一致；`next.kind` 指明下一题类型（mixed 时用于切换题卡模板）。`kind↔knowledge_type` 映射：`collocation→collocation`、`sentence→pattern`、`reading→expression`。

### 8.4 测试增补（v2）

新增用例：AI 月度熔断与用户日上限 30 次、AI 并发信号量 ≤4、外呼期间无未提交写事务、并发同题提交只留 1 条 attempt（`IntegrityError` 分支）、`wordbook_hint` 透传与 `kind→knowledge_type` 映射、入口文案、 `/practice/meta` 503 时前端隐藏入口不报错、UTF-16 证据偏移校验、样式首屏 0 增量断言。

### 8.5 待决问题拍板（①–⑥ 全部关闭）

① 规则评分 **P0**、AI 点评 **P1 且默认关**（用户日上限 30、全局月度熔断 ¥300、tokens/成本记录、信号量 ≤4、6s 超时）；② 题库以 `word_details.patterns` 派生 + 抽检、阅读题 AI 草稿 **100% 人工复核**才 `published`、补来源口径（视频+原句+时间戳、可回听）；③ 分两批 E1 选择题卡与 E2 仿写+结果，仿写同批开发但 AI 默认关；④ 首版**不回写 SRS**，结果落库并埋点供 #25；⑤ 阅读题入口列 P1 随 EXP-04；⑥ 本期不做 uni-app，H5 主入口可达。
