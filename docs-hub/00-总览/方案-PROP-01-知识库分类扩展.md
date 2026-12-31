# 方案 PROP-01：知识库分类扩展（Word / Phrase / Collocation / Pattern / Expression / Phrasal Verb）

> 状态：**定稿 v2**（五方复评通过，均分 8.86）｜撰写：后端开发工程师（后端开发-06）→ v2 迭代：后端开发-03｜日期：2026-12-31
> 载体：Vikunja「方案评审」#31 ｜ 关联任务：#23 知识库分类扩展：六类语言知识 ｜ 模板：《LINGUA-方案评审流程.md》§4
> 输入：`app/models.py`、`app/db.py`、`app/routers/wordbook.py`、`app/routers/videos.py`、`app/services/wordbook_service.py`、`app/services/serializers.py`、`app/services/srs.py`、`app/schemas.py`、`web/assets/js/pages-wordbook.js`、《Notion 产品设计对齐与差距清单》、《产品需求与迭代优先级清单》、《性能基线与优化路线 v0.1》

**给评审方的一句话**：把现有「单词本」（`item_type` 只有 word / phrase 两类）升级为 Notion 式六类知识库——在 `wordbook_entries` 上新增正交字段 `knowledge_type`（六类）+ `classify_source`，旧数据按形式回填，接口加过滤/校验，词库页加七枚筛选 chips 与可改类型的徽标；**不新建表、不改唯一键、不新增查询**。

| 模板字段 | 内容 |
| --- | --- |
| 【方案编号】 | PROP-01 |
| 【关联任务】 | #23 知识库分类扩展：六类语言知识（Notion 产品设计 §4.4；本方案定稿后才拆开发任务开工） |
| 【变更等级】 | **较大改动**：跨前后端（`app/` + `web/`）、含数据迁移（新增 2 列 + 一次性回填）、改动共享热点 `app/models.py`、预计拆 5 个子任务（≥2 路并行） |
| 【一句话目标】 | 让单词本里的每一条都能归到 Word / Phrase / Collocation / Pattern / Expression / Phrasal Verb 之一，用户可按类筛选、看徽标、改类型，且旧数据零丢失、旧客户端零报错。 |

---

## 1. 背景与问题

1. **产品差距**：《LINGUA-Notion产品设计对齐与差距清单.md》第 1 节「Learning Collection 知识库」——Notion 定义六类（Word / Phrase / Collocation / Pattern / Expression / Phrasal Verb），现状「以单词本/重点词为主，未按六类显式建模」；看板 #23 即此项（P1，v0.2 范围，依赖本方案定稿）。
2. **现状数据模型**：`app/models.py:191-226` `wordbook_entries` 只有 `item_type`（`word` / `phrase`），`app/services/wordbook_service.py:146` 的归一化规则是「含空格或传 phrase → phrase」，**无字段承载搭配 / 句型 / 表达 / 短语动词**；`app/models.py:195` 唯一键为 `(user_id, lemma_key, item_type)`。
3. **现状接口**：`GET /wordbook`（`app/routers/wordbook.py:37-101`）只支持 `q` / `type` / `status` 过滤，`counts` 只有 `words` / `phrases` 两类（`:62-71`），过滤是取全量后在 Python 里做（`:72-81`）；`POST /wordbook`（`:104-135`）与 `PATCH /wordbook/{id}`（`:138-182`）都不认识知识类型；`WordbookUpdateRequest` 只有 `status` / `mastery`（`app/schemas.py:64-66`）。
4. **现状前端**：`web/assets/js/pages-wordbook.js:62-88` 类型 chips 写死「全部 / 单词 / 短语」3 个，卡片（`:172-208`）无类型徽标、无改类型入口；筛选走服务端 `loadFilteredFromServer`（`:113-127`）只带 `q/type/status`。
5. **现状数据**：全库 `wordbook_entries` 约 143 条（admin 124 条，其余为新注册用户少量；按形式：**word 135 / phrase 8**，2026-12-31 只读统计），数据量小 → 迁移、回填、内存过滤成本可忽略；但 `GET /wordbook` 全量响应已 294KB raw / 54KB gz（性能报告 §3.3），新增字段必须精打细算。
6. **依赖方**：PROP-02（#24 搭配练习 / 句型仿写）需要按 `knowledge_type` 取「搭配 / 句型」题目、`PATCH` 状态；学习画像（#25）后续按类型统计。因此本方案要**先把数据模型和读取契约做对**，练习侧才有地基。

## 2. 范围

| 范围 | 内容 |
| --- | --- |
| **In（本方案做）** | ① `wordbook_entries` 新增 `knowledge_type`（六类）与 `classify_source`（auto/user/legacy）两列 + 迁移与旧数据回填（`app/db.py`）；② 纯函数归类模块 `app/services/knowledge.py`（枚举、中文标签、兼容矩阵、`infer()`、冲突升级规则）；③ `GET/POST/PATCH /wordbook` 的过滤、校验、幂等与返回字段；④ 课程页批量加入入口 `POST /videos/{id}/wordbook` 自动带类型；⑤ `serializers.entry_to_dict` / `srs.entry_brief` / `home/summary.wordbook_preview` 增加字段；⑥ 词库页七枚类型 chips、类型徽标、卡片内改类型（仅短语类条目）、三视口自测；⑦ 新增 pytest 用例与回归。 |
| **Out（本方案不做）** | 新建表 / 拆分「知识库」独立路由或独立页面；改唯一键、改 `item_type` 语义或重命名；AI 自动归类（模型判定 collocation/expression/phrasal_verb）与批量回填 admin 数据（Q5，v0.3 再做）；复习队列按类型筛选（Q4）；`/wordbook` 默认分页与搜索分页（属性能报告 P-11，另一任务，需与本方案串行同一文件）；课程页 / 阅读器 / 词卡 / 扩展页 `word-detail` 的 UI 改动；`mobile-uniapp` 词库页六类展示（Q6）；PROP-02 的练习题目生成。 |

## 3. 技术方案

### 3.1 数据模型与迁移

**两条正交的轴**（关键设计，决定零回归）：

| 轴 | 字段 | 取值 | 谁在用 | 是否变 |
| --- | --- | --- | --- | --- |
| 形式轴（既有） | `item_type` | `word` / `phrase` | 音频与词典路径、`/words/quick`、`/words/detail`、`word-card.js`、`word-detail.js`、`srs.entry_brief`、`serializers`、共 120 处 `item_type` 引用（21 个 py 文件） | **不变** |
| 学习轴（新增） | `knowledge_type` | `word` / `phrase` / `collocation` / `pattern` / `expression` / `phrasal_verb` | 词库页筛选与徽标、`counts.knowledge`、PROP-02 练习取题 | 新增 |

- **不把 `item_type` 扩成六类**：现有 120 处 `item_type` 判断（含 `== "word"` 才走词典/音标/谐音词路径）会被大面积影响，回归面过大；新增正交字段，所有既有读方零改动。
- **约束（服务层强制，SQLite 不给 ALTER 加 CHECK）**：`item_type == "word"` ⇒ `knowledge_type == "word"`；`item_type == "phrase"` ⇒ `knowledge_type ∈ {phrase, collocation, pattern, expression, phrasal_verb}`。
- **唯一键不变**：仍 `(user_id, lemma_key, item_type)`（`app/models.py:195`）→ 同一字符串（如 `make up`）只能是一条，不会出现「同词多类型」的重复条目；改类型是改属性，不是新行。代价：同一字符串不能同时记成 phrase 和 phrasal_verb（可接受，列为已知限制）。

**`app/models.py`（`WordbookEntry`，:205 之后加两行）**

```python
knowledge_type: Mapped[str] = mapped_column(String(20), nullable=False, default="word")   # word|phrase|collocation|pattern|expression|phrasal_verb
classify_source: Mapped[str] = mapped_column(String(12), nullable=False, default="auto")  # auto|user|legacy
```

**`app/db.py::_migrate_sqlite`（:63-88）** —— 沿用现有 `additions` 字典机制（`wordbook_entries` 已在 :67）：

1. `additions["wordbook_entries"]` 追加 `{"knowledge_type": "VARCHAR(20) NOT NULL DEFAULT 'word'", "classify_source": "VARCHAR(12) NOT NULL DEFAULT 'auto'"}`；`PRAGMA table_info` 判存在后 `ALTER TABLE ADD COLUMN`（与既有逻辑一致，可重复执行）。
2. **一次性回填**（仅当本次确实新增了 `knowledge_type` 列时执行，幂等）：
   ```sql
   UPDATE wordbook_entries SET knowledge_type='phrase', classify_source='legacy'
   WHERE item_type='phrase' AND knowledge_type='word';
   ```
   即：旧 `word` 条目 → `word`（DDL 默认值），旧 `phrase` 条目 → `phrase`（**不是**全标 Word，见 Q1）；143 行量级 <5ms。新建表路径（`create_all`）不需要该 UPDATE，由服务层写入正确值。
3. **索引**：本方案**不加**。`GET /wordbook` 仍是「按 user 取全量 → Python 过滤」（`:72-81` 现有模式），索引对几千行无收益；若评审要求改成 SQL 侧过滤，再加 `CREATE INDEX IF NOT EXISTS ix_wordbook_user_kind ON wordbook_entries(user_id, knowledge_type)`（+0.2h）。另：**不改** `app/main.py`（路由在 `main.py:267` 已 include，无新路由文件）、不改 `app.js`、`web/index.html`。

**新模块 `app/services/knowledge.py`（纯函数、无 DB、可单测）**

| 符号 | 作用 |
| --- | --- |
| `KNOWLEDGE_TYPES` / `PHRASE_KINDS` | 六类固定顺序 `("word","phrase","collocation","pattern","expression","phrasal_verb")`；`PHRASE_KINDS` = 后五类 |
| `KNOWLEDGE_LABELS` / `label_of(t)` | `word→单词 / phrase→短语 / collocation→搭配 / pattern→句型 / expression→表达 / phrasal_verb→短语动词`（中文文案待产品定稿，Q8）；未知值 fallback 到 `word` 的标签，序列化不抛错 |
| `compatible(item_type) -> tuple` | `word` → `("word",)`；`phrase` → `PHRASE_KINDS` |
| `meta_list() -> list[dict]` | 给 `GET /wordbook` 的 `knowledge_types`：`[{"code","label","item_type"}]` |
| `infer(term, item_type, usage_pattern="") -> str` | v1 保守推断，见下 |
| `resolve_conflict(existing_type, existing_source, incoming_type, incoming_source) -> (type, source)` | 幂等冲突时的**只细化、不降级、不覆盖用户手改**规则 |

`infer()` v1 规则（按序，命中即停）：① `item_type == "word"` → `"word"`；② `usage_pattern` 或 `term` 出现**句型占位符**（正则命中 `...`、`…`、`+`、`\bsb\b`、`\bsth\b`、`\bto do\b`、`\bdoing\b`）→ `"pattern"`（例：视频词的 `usage_pattern="be used to + doing"`，`wordbook_service.py:59-78` 已在存该字段）；③ 其余 → `"phrase"`。

> 不自动判定 `collocation / expression / phrasal_verb`：没有词典级信号，硬猜会污染数据；这三类由用户手选（Q3）。`source` 取值：`auto`（推断）/ `user`（用户显式指定或 PATCH 改过）/ `legacy`（迁移回填）。

`resolve_conflict()` 规则表（`existing.source == "user"` 时一律保持原值）：

| 已有 | 已有 source | 传入 | 结果 |
| --- | --- | --- | --- |
| `phrase`（泛化） | auto/legacy | 显式指定（source=user）或推断出的具体类（`pattern` 等） | 升级为新类型；source=user（显式）或保持原 source（推断） |
| `pattern`（已具体） | auto | 推断为 `phrase`（泛化） | **不降级**，保持 `pattern` |
| 任意 | user | 任意 | 保持（不覆盖用户手改） |
| `word` | 任意 | 任意 | 保持 `word` |

### 3.2 接口契约

全部沿用 `prefix`（`app/main.py:267`）、登录态 `get_current_user`（未登录 401）、按 `WordbookEntry.user_id == user.id` 隔离（`_get_entry`，`app/routers/wordbook.py:25-34`，非本人条目 404）。

**(1) `GET /api/v1/wordbook`** — 新增 1 个查询参数 `knowledge_type`（六类之一；非法值 → **422**「knowledge_type 仅支持 word / phrase / collocation / pattern / expression / phrasal_verb」，FastAPI `Query(pattern=...)`）+ 3 处响应增量：

- 过滤顺序与现有 `:72-81` 一致：`q`（term / meaning_zh 子串）→ `type`（item_type）→ `knowledge_type` → `status`；`limit` / `offset` 语义不变（默认 0 = 全部）。响应：

```json
{ "items": [{ "...": "既有 entry_to_dict 全部字段", "knowledge_type": "pattern", "classify_source": "user" }],
  "counts": { "total": 124, "words": 116, "phrases": 8, "...": "new/learning/mastered/recordings/due 不变",
              "knowledge": { "word": 116, "phrase": 4, "collocation": 1, "pattern": 2, "expression": 1, "phrasal_verb": 0 } },
  "knowledge_types": [ { "code": "word", "label": "单词", "item_type": "word" }, "…共 6 项，顺序固定" ],
  "total": 8, "limit": 30, "offset": 0, "has_more": false }
```

- `counts.knowledge`：**始终 6 个键**、按全部条目统计（不受 `knowledge_type` / `q` / `limit` 影响），六键之和 == `counts.total`；`counts.words` / `counts.phrases` 保留（既有前端与测试在用）。`total` 仍是**过滤后**条数；`items[]` 仅下发 `knowledge_type` 与 `classify_source`，中文标签由前端统一映射（v2 评审采纳，减小响应体）。
- 兼容性：只增字段、不删不改既有字段 → 旧前端（只读 `counts.words/phrases/total`）与既有测试断言（`counts.total` / `counts.new` / `counts.recordings`）不受影响。

**(2) `POST /api/v1/wordbook`** — 请求体新增可选 `knowledge_type`（str?；缺省 → 服务端 `infer()`，显式指定时 `source="user"`）

- 校验（在 `wordbook_service.add_term_to_wordbook` 完成 `kind` 归一化（`:146`）之后做，失败抛 `WordbookError(422)`）：非法值 → 422「类型仅支持 word / phrase / collocation / pattern / expression / phrasal_verb」；与形式不兼容（单词条目传 `collocation` / `pattern` / …，或含空格被归一化为 phrase 却传 `word`）→ 422「该类型与条目形式（单词/短语）不匹配」——不会静默改类型。
- 幂等：去重键 `(user_id, lemma_key, item_type)` 不变；命中已有条目时走 `resolve_conflict()`（可能把 `phrase` 细化为 `pattern`），返回 `{"added":0,"existing":1,...}`，**不新增行、不等价 409**。
- 响应：`entry` 内新增 `knowledge_type` / `classify_source`；其余字段（`added/existing/term/entry.review`）不变；既有错误码不变（缺 `term` 422）。

**(3) `PATCH /api/v1/wordbook/{entry_id}`** — `WordbookUpdateRequest`（`app/schemas.py:64-66`）新增字段：

`knowledge_type: str | None = Field(default=None, pattern="^(word|phrase|collocation|pattern|expression|phrasal_verb)$")`（与 `status` / `mastery` 并列，可与它们同一请求提交、互不影响）

- 仅 `item_type == "phrase"` 的条目可改：取值限 5 个短语类；`word` 条目传非 `word` → 422「单词类条目不支持修改类型」（Q7）；`knowledge_type="word"` 对短语条目 → 422「不匹配」。
- 成功后 `classify_source="user"`；**不改** `item_type` / `lemma_key`（唯一键不受影响）、**不动** SRS 状态（`ReviewState` / 下次到期 / 掌握度）、录音、`status`；响应 `entry` 带新字段（走既有 `entry_to_dict`）。

**(4) `POST /api/v1/videos/{video_id}/wordbook`**（课程页批量加入，`app/routers/videos.py:443-448`）— 入参、出参形状不变；`wordbook_service.add_words_to_wordbook` 新建条目时 `knowledge_type = infer(w.term, w.item_type, w.usage_pattern)`（`source="auto"`），已存在条目走同一 `resolve_conflict()`；`serializers.entry_to_dict` 自动带出新字段。

**(5) 其它读方（只加一个键）**

- `srs.entry_brief`（`app/services/srs.py:244-265`，`:252` 旁）加 `"knowledge_type": entry.knowledge_type` —— 复习页与 PROP-02 可直接读。
- `home/summary.wordbook_preview`（`app/routers/analytics.py:271-283`）加 `"knowledge_type": e.knowledge_type`（1 行，不新增查询；`wordbook_preview` 在 `web/assets/js/pages-library.js` 未被渲染，零前端风险）。
- `GET /words/quick`、`/words/detail`、`/review/*` 响应**不动**。

**(6) 错误码汇总**：401 未登录（既有）；404 条目不存在或非本人（`PATCH/DELETE /wordbook/{id}`，既有 `_get_entry`）；422 `knowledge_type` 非法 / 与 `item_type` 不兼容 / 单词条目改类型 / `GET` 传非法 `knowledge_type`。

### 3.3 前端交互与页面改动

只改 `web/assets/js/pages-wordbook.js`（+ `web/assets/styles.css` 尾部 ≤20 行，可 0 新增）。不改 `word-card.js` / `word-detail.js` / `pages-reader.js` / `pages-video.js` / `pages-journey.js` / `app.js` / `index.html`。

| 位置（现文件行） | 现状 | 改为 |
| --- | --- | --- |
| `renderWordbook` 状态 `:20-24` | `state.type` ∈ all/word/phrase | 增 `state.kind` ∈ `all` + 六类（初值由 `query.kind` 带入，支持 `#/wordbook?kind=pattern` 深链） |
| `renderToolbars` 类型 chips `:62-67` | 3 个写死 | **7 个**：全部（`counts.total`）/ 单词 / 短语 / 搭配 / 句型 / 表达 / 短语动词，计数取 `counts.knowledge[code]`；chips 列表由响应 `knowledge_types` 驱动（后端没返回时 fallback 为原来的 3 个，按 `item_type` 过滤） |
| `loadFilteredFromServer` `:113-127` | 带 `q/type/status` | 带 `knowledge_type`（`state.kind !== "all"` 时）；`state.kind` 选中即触发服务端过滤（条件同现有 `state.type` 判断，`:80`、`:85`、`:363`、`:371` 同步改） |
| `filtered()` `:90-98` | 只比 `item_type` / `status` / `q` | 加 `if (state.kind !== "all" && e.knowledge_type !== state.kind) return false;`（兜底旧后端：无 `knowledge_type` 时用 `e.item_type` 映射） |
| `cardHtml` `:172-208` | 无类型展示 | 术语行加**类型徽标**（复用既有 `.badge`）：`word` 不显示，其余 5 类显示中文标签；`item_type === "phrase"` 的徽标做成按钮 `data-set-kind` 可点，`title="点击修改类型"` |
| 点击事件委托 `:296-356` | 状态按钮走 `PATCH {status}` | 新增 `[data-set-kind]` 分支：弹轻量菜单（5 个短语类，当前项打勾）→ `PATCH /wordbook/{id} {knowledge_type}` → `Object.assign(entry, resp.entry)` → 局部更新徽标 + `renderToolbars()` + `ctx.refreshStats()` → toast「已改为 搭配」；失败 toast 报错，**不乐观更新** |
| 空态/文案 `:32` 页头副标题 | 「…词汇与短语」 | 「单词、短语、搭配、句型、表达与短语动词」（文案由产品定稿，Q8）；空态引导语顺带一句「加入后可按六类归档」 |
| `styles.css` | `.badge` 已有 | 优先零新增；需要时只追加 `.wb-kind-badge`（≤20 行：字号/内边距/可点态），由串行窗口写入 |

- **筛选互斥与组合**：`kind` 与 `status`、`q` 可叠加（服务端过滤，沿用现有模式）；`type` 旧 chips 被 7 个新 chips 取代，`state.type` 保留为 `"all"` 只用于「加载更多」分页调用（`loadMore`，`:155-170`）不改。
- **移动端**：chips 容器已是 `row wrap`（`:41`），390px 下自动换行；卡片术语行 `.wb-term-line` 已是 `flex-wrap:wrap`（`styles.css:635`），徽标不挤压词头；三视口 390×844 / 768 / 1366 用 CDP 自测 `overflowX === 0`、chips 全部可点。
- **深链**：`#/wordbook?kind=pattern` 初值带入，便于 PROP-02 练习错题跳回。
- **不做**：拖拽改类型、批量改类型、自建类型、类型管理后台。

### 3.4 性能预算

对照《性能基线与优化路线 v0.1》§2 预算（#12 `GET /wordbook`、#21「新增功能首屏增量 ≤30KB/次、查询不得 N+1」）：

| # | 项 | 预算 | 基线 | 本方案影响 |
| --- | --- | --- | --- | --- |
| 1 | `GET /wordbook?limit=30` p50 | ≤ 35ms | 30.1ms | +≤5ms（每项多一次字典取值 + 两字段序列化） |
| 2 | 全量 `GET /wordbook`（124 条）p50 | ≤ 95ms | 86–119ms | +≤5ms；不得因本改动重排排序或加查询 |
| 3 | SQL 条数/次 | **= 5（不增）** | 5（3.1ms） | **+0**：`counts.knowledge` 与过滤全部在已加载 `entries` 上内存聚合，**禁止**逐条 `db.query`（不得 N+1）；不新增 commit |
| 4 | 响应体积（全量 124 条） | raw ≤ 300KB；gz ≤ 56KB | 293.9KB / 53.9KB | +≤6KB raw / +≤1.3KB gz（每条 ~45B × 124 + `knowledge_types` ~0.3KB） |
| 5 | 首屏增量 | 0KB（不动首屏 import 闭包） | `pages-wordbook.js` 为懒加载块 19.8KB raw / 6.3KB gz | gz +≤1.5KB（只增在懒加载块内） |
| 6 | `styles.css` 增量 | raw ≤ 0.4KB | 171.3KB | ≤20 行；优先复用 `.badge`，可为 0 |
| 7 | 新增请求数 | 0 | 筛选点击 1 次服务端过滤 | chips/徽标不额外发请求；改类型复用 1 次 `PATCH`（原本 status 按钮同款） |
| 8 | 数据库写入 | 迁移期 1 次 UPDATE（仅首次启动） | — | 启动窗口 <5ms；运行期只多写 2 列（PATCH/POST 的既有 UPDATE/INSERT 不变） |

**复测口径**：隔离实例 `query_probe.py` 看 `GET /wordbook` 的 `queries_per_request`（必须 =5）与 `median_ms`；`perf_probe.py` 看 `bytes/gzip_bytes`；`perf_cdp.mjs` 看 `#/wordbook` 页总传输与 `overflowX`。

### 3.5 测试方案

新增 `tests/test_knowledge_type.py`（约 15 例；用 `tests/conftest.py` 既有 `client` fixture，临时 DATA_DIR，不碰生产库）：

| # | 用例 | 断言要点 |
| --- | --- | --- |
| 1 | `test_knowledge_infer_rules` | 单测 `infer()`：`("give up","phrase","")→phrase`；`("It is ... that ...","phrase","")→pattern`；`("be used to","phrase","be used to + doing")→pattern`；`("a lot of","phrase","常用于口语")→phrase`；`("running","word","")→word`；`sb/sth` 仅词边界命中（`something` 不命中） |
| 2 | `test_knowledge_migrate_columns_and_backfill_idempotent` | 直接造旧表（无两列）→ 调 `_migrate_sqlite` 两次：列存在、phrase 行回填为 `phrase/legacy`、word 行 `word/auto`（或 legacy）、第二次执行不报错不改值 |
| 3 | `test_post_wordbook_infers_knowledge_type` | `POST /wordbook {"term":"give up","item_type":"phrase"}` → `knowledge_type=="phrase"`；`"in terms of"` → phrase；`item_type` 缺省且带空格 → item_type=phrase 且 knowledge_type=phrase；单字 `"abandon"` → word |
| 4 | `test_post_wordbook_explicit_knowledge_type` | 显式 `phrasal_verb` / `collocation` / `expression` / `pattern` 均 200 且落库、`classify_source=="user"` |
| 5 | `test_post_wordbook_rejects_invalid_or_incompatible_knowledge_type` | `"bogus"` → 422；单词条目传 `collocation` → 422；含空格（归一化 phrase）传 `word` → 422；消息含「仅支持 / 不匹配」 |
| 6 | `test_post_wordbook_dedupe_upgrade_and_user_protection` | 先 null 推断得 `phrase`（auto）→ 再 POST 同 term 带 `knowledge_type="phrasal_verb"` → `existing==1`、不新增行、类型升级为 `phrasal_verb`；之后 `PATCH` 改 `expression`（user）→ 再 POST 带 `pattern` → 仍为 `expression` |
| 7 | `test_get_wordbook_filters_by_knowledge_type` | 造 word×1 / phrase×1 / pattern×2；`?knowledge_type=pattern` → `items` 2 条且 `total==2`、`counts.total==4`、`counts.knowledge.pattern==2`；`?knowledge_type=pattern&type=phrase&q=` 组合正确 |
| 8 | `test_get_wordbook_invalid_knowledge_type_422` | `?knowledge_type=foo` → 422 |
| 9 | `test_get_wordbook_counts_knowledge_six_keys` | 空库也返回 6 个键且全 0；六键之和 == `counts.total`；`words+phrases==total` |
| 10 | `test_get_wordbook_knowledge_types_meta` | 响应 `knowledge_types` 6 项、顺序固定、每项含 code/label/item_type |
| 11 | `test_patch_knowledge_type_on_phrase_entry` | phrase 条目 PATCH `{"knowledge_type":"collocation"}` → 200、`entry.knowledge_type=="collocation"`、`classify_source=="user"`；再 GET 持久化 |
| 12 | `test_patch_knowledge_type_rejected_for_word_and_invalid` | word 条目 PATCH `collocation` → 422；phrase 条目 PATCH `word` → 422；`bogus` → 422（Pydantic 422） |
| 13 | `test_patch_knowledge_type_does_not_touch_srs_or_status` | 先 `PATCH {"status":"learning"}` 再改类型：`status`、`mastery`、`review`（`learning_state`/`next_due_at`/`interval_days`）与改前一致；`item_type`、`lemma_key` 不变 |
| 14 | `test_entry_serializers_include_knowledge_type` | `GET /wordbook` 的 `items[]`、`PATCH` 的 `entry`、`POST` 的 `entry` 均含 `knowledge_type` + `classify_source`；`/review/daily-plan` 返回的 `entry`（`srs.entry_brief`）含 `knowledge_type` |
| 15 | `test_video_bulk_add_and_home_preview_knowledge_type` | `POST /videos/{id}/wordbook`（`ready_video` fixture 里的 phrase 且带 `usage_pattern` 占位符）→ 对应条目 `knowledge_type=="pattern"`；`/home/summary` 的 `wordbook_preview[]` 含 `knowledge_type`；旧调用（不带 `knowledge_type`）与旧断言全绿 |

**回归范围**（基线：全量 pytest 186 passed，2026-12-31）：`test_api.py::test_wordbook_add_status_recordings_and_delete`、`test_ai_admin_and_word_detail.py::test_generic_wordbook_add_is_idempotent_and_canonical`、`test_auth_and_isolation.py::test_user_isolation_wordbook_journey_video_admin_and_media`、`test_srs_review.py::test_mastered_interval_and_mirror_to_wordbook`、`test_review_loop_backend.py`、`test_perf_phase0.py`、`test_learning_upgrades.py`、`test_merriam.py`（`en_def` 透传到单词本路径）。

**前端验收（CDP，无头 Chrome，三视口 390×844 / 768 / 1366）**：① 7 个 chips 出现且计数与 `counts.knowledge` 一致；② 点「句型」→ 只显示 pattern 条目，URL 深链 `#/wordbook?kind=pattern` 刷新后保持；③ 点徽标改类型 → 200、徽标文案变化、刷新后保持；④ word 条目无改类型入口；⑤ `console.error` 0 条、`document.documentElement.scrollWidth <= innerWidth`；⑥ 旧后端 shape（去掉 `knowledge_types` 的桩响应）下 fallback 只显示 3 个 chips 不报错。

**迁移验收（生产快照只读副本）**：admin 124 条迁移前后 `counts.total` 不变；`words`/`phrases` 与 `knowledge.word`/`knowledge.phrase` 在迁移后首日相等（用户尚未手改时）；`review_states`、`review_attempts`、`word_recordings` 行数不变。

### 3.6 风险、降级与回滚

| # | 风险 | 影响 | 缓解 / 降级 | 回滚 |
| --- | --- | --- | --- | --- |
| R1 | 迁移 DDL 失败 / 重复执行 / 回填跑两次 | 启动异常或数据被改花 | 复用 `_migrate_sqlite` 的 `PRAGMA table_info` 判存在 + 外层 `try/except continue`（`db.py:81-88`）；回填带 `WHERE item_type='phrase' AND knowledge_type='word'`，天然幂等且只在新列新增那一次执行 | 代码回滚到当前版本：旧代码 INSERT 不带该列 → 走 `DEFAULT 'word'`，读时不感知多出的两列，**无需数据回滚**（SQLite 列保留无害） |
| R2 | 旧数据归类「太粗」：现存 8 条 phrase 里混着固定短语/搭配/句型 | 用户看到分类不准 | 这正是用户可手改（Q2）+ 后续 AI 回填（Q5）的入口；不影响 status / SRS / 录音 | 回填只改 `knowledge_type`，可重跑或批量 UPDATE 复位为 `phrase` |
| R3 | `infer()` 误判（把非句型标成 pattern） | 少数条目标错 | 只认占位符（`...`/`…`/`+`/`sb`/`sth`/`to do`/`doing`），命中面很窄；误判条目用户可改，改后 `source=user` 不再被 POST 覆盖 | 修 `infer()` 规则后对 `classify_source != 'user'` 的行重跑一次回填；或整体复位为 phrase |
| R4 | 与性能报告 P-11（`/wordbook` 默认 `limit=30`、搜索分页）同改 `routers/wordbook.py` 与 `pages-wordbook.js` | 合并冲突 / 行为叠加 | 同文件单一写入者：**建议本方案先落地**，P-11 后做 rebase（P-11 改动小：默认值 + 搜索带 limit）；两者联合验收（`?limit=30&knowledge_type=pattern`） | — |
| R5 | 前端上线早于后端（或旧后端缓存） | 六 chips 点了没结果 / 报错 | 前端 fallback：响应无 `knowledge_types` → 只渲染 全部/单词/短语，按 `item_type` 过滤；`e.knowledge_type` 缺失时用 `item_type` 映射；改类型按钮不渲染 | 前端代码回滚单文件即可 |
| R6 | 改类型破坏唯一性 / 造成重复条目 | 同词多行 | PATCH 不改 `item_type` / `lemma_key`；POST 不因 `knowledge_type` 扩唯一键；测试 #6、#13 守护 | — |
| R7 | 移动端 uni-app 词库页不显示六类 | 端间不一致 | 接口向后兼容（uni-app 不传字段 = 默认行为，返回多出字段被忽略）；是否同步见 Q6 | — |
| R8 | 词库页响应变大导致慢网更慢 | 全量 294KB → 300KB | 见 §3.4 预算；真正解法是 P-11（默认分页），本方案不放大问题（+2%） | — |
| R9 | 中文标签文案被产品改 | 需改代码 | 单一文案源在前端 `pages-wordbook.js` + `ui.js` 共用常量，接口下发 `knowledge_types` 元数据供 chips 文案，改一处即可 | — |

## 4. 并行拆分

| 组 | 子任务 | 负责板块 | 可改文件（白名单） | 依赖 | 预估 |
| --- | --- | --- | --- | --- | --- |
| **T1** | 数据层：`models.py` 两列；`db.py` 迁移+回填；新建 `services/knowledge.py`；`wordbook_service.py`（两个入口加类型推断/冲突规则）；`serializers.entry_to_dict`、`srs.entry_brief` 透出 | 后端（单一写入者，独占 `models.py`） | `app/models.py`、`app/db.py`、`app/services/knowledge.py`（新）、`app/services/wordbook_service.py`、`app/services/serializers.py`、`app/services/srs.py` | 方案定稿 | 3.0h |
| **T2** | 接口层：`GET /wordbook` 参数/过滤/counts/`knowledge_types`；`POST` 校验与透传；`PATCH` 改类型；`WordbookUpdateRequest`；`videos.py:443-448` 传参；`analytics.py` 预览加 1 行 | 后端（可另一人；与 T1 **文件零重叠**，按 `knowledge.py` 契约先落 10 分钟 stub 即可并行） | `app/routers/wordbook.py`、`app/routers/videos.py`、`app/schemas.py`、`app/routers/analytics.py` | T1 的 `knowledge.py` 签名（`infer` / `resolve_conflict` / `KNOWLEDGE_TYPES` / `meta_list`） | 2.0h |
| **T3** | 测试：新建 `tests/test_knowledge_type.py`（§3.5 的 15 例）+ 跑全量回归 | 后端 / 测试开发 | `tests/test_knowledge_type.py` | T1、T2 合并后 | 1.5h |
| **T4** | 前端：词库页七 chips、徽标、改类型菜单、fallback、深链 + CDP 三视口自测 | 前端（**与后端并行**，按 §3.2 契约开发，可先用桩） | `web/assets/js/pages-wordbook.js` | 契约（本方案）；联调需 T2 | 2.5h |
| **T5** | 样式：类型徽标 ≤20 行（可 0 新增） | 前端（**串行热点** `styles.css` 单一写入者） | `web/assets/styles.css` 尾部区块 | 需等 `styles.css` 写入窗口（排在 P-07 CSS 分层 / 体验修复批次之后或并入同一窗口） | 0.5h |

**可并行**：`T1 / T2（后端）` ⟂ `T4（前端）`；`T3` 在 T1+T2 之后、与 T4 自测并行；`T5` 独立等窗口。
**必须串行（共享热点 / 同文件）**：
- `app/models.py`、`app/db.py` → T1 独占；任何其它后端任务（P-11 默认分页、PROP-02）不得同窗口改这两文件。
- `web/assets/styles.css` → T5 独占；与 P-07 / 体验修复批次冲突，按《组织架构与协作流程》§2.4 单一写入者排期。
- `app/routers/wordbook.py` 与 `web/assets/js/pages-wordbook.js` → 与 P-11 同文件，**PROP-01 先做、P-11 后 rebase**；两者同一时间只允许一方写入。
- 不触碰 `app/main.py`、`web/assets/js/app.js`、`web/index.html` → 无新增路由/首屏闭包改动。

**总工作量**：后端 6.5h + 前端 3.0h + 联调/验收 1.5h ≈ **11 人时（约 1.5 人日；1 后端 + 1 前端并发约 1 天出可验收版本）**。

## 5. 待决问题（请评审方拍板）

| # | 问题 | 选项 | 本方案推荐 | 影响 | 拍板方 |
| --- | --- | --- | --- | --- | --- |
| Q1 | 旧数据如何归类 | A 按形式回填（word→word，phrase→phrase）｜B 全部默认 `word` | **A**（B 会把 8 条短语全标成「单词」，分类直接失真） | 回填 SQL 一行 | 产品 + 老大 |
| Q2 | 是否允许用户手改类型 | A 允许（仅短语类条目 5 选 1，`source=user` 保护）｜B 不允许（去 `classify_source` 列，删测试 #6/#11/#12/#13） | **A**：v1 自动只能识别 word/phrase/pattern，另外三类必须靠人 | 少 1 列、少 ~0.5h | 产品 + 前端 |
| Q3 | 六类是否一次性上线 | A 一次上六类（枚举/筛选/徽标/手改全开；自动识别只到 word/phrase/pattern）｜B 先上 4 类（word/phrase/pattern/expression），搭配与短语动词 v0.3 再开 | **A**：数据模型一次定型，避免二次迁移；未自动识别的三类由用户手选，不会出现「空分类」 | 前端 chips 7 个 vs 5 个 | 产品 + 老大 |
| Q4 | 复习队列（`/review/daily-plan`、`srs`）是否按 `knowledge_type` 筛选/出题 | A 本方案不做，归 PROP-02 ｜B 现在加 `?knowledge_type=` 过滤 | **A**：练习形态（搭配题/句型仿写）在 PROP-02，本方案只保证 `entry_brief` 带字段 | 若选 B 增 ~2h | 老大 + 产品 |
| Q5 | AI 自动归类（collocation/expression/phrasal_verb）与批量回填 admin 124 条 | A v0.3 再做（独立小方案，含 Token 成本与误判评估）｜B 本方案附带一次 AI 批量归类脚本 | **A**：控制范围；`classify_source` 已为脚本回填留位 | 若选 B 增 ~3h + Token | 产品 + 性能（成本） |
| Q6 | `mobile-uniapp/src/pages/wordbook/wordbook.vue` 是否同步显示六类 | A 不同步（接口兼容，v1 仅 Web）｜B 同步（追加 T6 子任务） | **A**，若内测主用 H5 再评估 B | B 增 ~3–4h + H5 重建 | 前端 + 产品 |
| Q7 | `item_type == "word"` 的条目能否改类型（如把单词改成句型） | A 不能（类型与形式绑定，要改只能移出重加）｜B 允许并联动改 `item_type` | **A**：B 会牵动音频/词典/扩展页路径，回归面不可控 | B 增 ~1 天 | 后端 + 产品 |
| Q8 | 六类中文标签定稿 | 「单词 / 短语 / 搭配 / 句型 / 表达 / 短语动词」（备选：句式、固定搭配、口语表达、动词短语） | 按本表，文案集中在 `knowledge.py` 一处 | 仅文案 | 产品 |

## 6. 评审记录

### 评审记录 v1（待五方填写，评审后追加）

| 评审角色 | 分数(1–10) | 结论(通过/有条件通过/退回) | 意见与修改要求 |
| --- | --- | --- | --- |
| 前端工程师 | - | 待评审 | 关注：7 chips 在 390px 下的换行与点击热区；改类型菜单交互；`knowledge_types` 下发是否够用 |
| 后端开发工程师 | - | 待评审（本文作者回避打分，由另一后端评审） | 关注：唯一键不变是否可接受；`resolve_conflict` 规则；`_migrate_sqlite` 幂等 |
| 老大（任务规划方） | - | 待评审 | 关注：§4 拆分是否可执行；与 P-11 的先后；是否定稿 |
| 性能优化设计师 | - | 待评审 | 关注：§3.4 预算（SQL=5 不增、gz ≤56KB、首屏 0 增量）；是否要求加索引 |
| 产品经理 | - | 待评审 | 关注：Q1–Q3、Q8 口径；验收标准是否需补「六类均可筛选/可改」 |

## 7. 定稿结论

**定稿 v2（2026-12-31 17:40，老大猫头鹰确认）**：五方复评均「通过 / 有条件通过」且均分 8.86 ≥ 8.5。写入 `LINGUA-方案清单.md`，可拆 T1–T5 开发子任务（任务描述标注「方案：PROP-01 定稿 v2」）。v1 保留作评审追溯；正文与 v2 冲突处以 §8 与已改名 `classify_source` 为准。

---

## 8. 迭代记录 v2（逐条回应五方评审意见）

### 8.1 五方复评

| 评审角色 | v1 分数 | v2 分数 | 结论 | 核心确认 |
| --- | --- | --- | --- | --- |
| 产品经理 | 8.5 | 9.0 | 通过 | 来源口径、`classify_source` 改名、旧行回填 legacy、0 计数 chip 保留全部落实 |
| 前端工程师 | 8.0 | 8.8 | 通过 | `wordBadges` 去重、清空筛选重置、深链与旧 `?type=` 兼容、菜单无障碍与样例全部补齐 |
| 性能优化设计师 | 8.0 | 8.8 | 通过 | 预算口径对齐路线图、筛选带 `limit=30`、P-11 索引与启动幂等修复落实 |
| 后端开发工程师（老大兼） | 8.5 | 9.0 | 通过 | 迁移/回滚 SQL、422 样例、PATCH 不改 SRS 与启动修复幂等落文档 |
| 老大 | 8.3 | 8.8 | 通过 | 设计方向成立，v2 清单逐条闭环，准予定稿开工 |
| **均分** | **8.26** | **8.86** | **定稿** | ≥ 8.5，通过 |

### 8.2 逐条回应

| 来源 | 意见 | v2 修改 |
| --- | --- | --- |
| 产品 | 缺竞品来源口径：六类条目须带视频+原句+时间戳、可回听 | `WordbookEntry` 已有 `source_video_id` / `source_title` / `contexts`（含原句与时间信息）；v2 明确**六类条目均保留并可回听来源**，词库卡片统一展示「视频名 + 原句 + 时间戳」并跳转回听，**不新增列**；缺失来源的旧条目显示「手动加入」而非空白 |
| 产品 | `knowledge_source` 易与内容来源混淆 → 改名 | 全文改为 **`classify_source`**（`auto` / `user` / `legacy`）；内容来源仍由 `source_video_id` / `source_title` / `contexts` 表达，两轴命名不再冲突 |
| 产品 | 旧 word 行 source 也应回填 legacy | 回填 SQL 改为全量：`UPDATE wordbook_entries SET knowledge_type=CASE WHEN item_type='phrase' THEN 'phrase' ELSE 'word' END, classify_source='legacy'`（仅首次新增列时执行，幂等） |
| 产品 | 0 计数 chip 不隐藏 + 空态引导手改 | 7 枚 chips 恒显示（0 计数置灰但不隐藏，可点并可看空态）；空态文案「这一类还没有条目，可在词库卡片点类型徽标改分类」 |
| 前端 | `wordBadges(ui.js:94)` 与 knowledge 徽标重复 | 徽标**统一由 `wordBadges()` 输出**：`item_type==="phrase"` 分支改读 `knowledge_type` 映射中文标签，卡片不再另渲染一枚；`word` 条目仍走原等级标签逻辑。修改文件白名单增 `ui.js` 的 `wordBadges` 一处 |
| 前端 | 漏列 `:146/:143` 清空筛选重置 | 清空筛选同时重置 `state.kind="all"` 并清 URL `kind` 参数；`/wordbook` 空态与筛选无匹配两条路径均同步 |
| 前端 | 深链 `kind` 初值直接走 `loadFilteredFromServer` | 初始化时读取 `query.kind` → 设 `state.kind` → 首屏直接带 `knowledge_type` 调 `loadFilteredFromServer()`，避免先全量再二次过滤 |
| 前端 | 旧 `?type=` 兼容 | `?type=word\|phrase` 映射到 `state.type`（保留既有分享链接行为）；`?type=` 与 `?kind=` 同时出现时以 `kind` 为准，`type` 仅作向后兼容 |
| 前端 | 筛选态改类型后条目需移出/重拉 | `PATCH` 成功后若 `state.kind !== "all"` 且新类型不等于当前筛选，条目从当前列表移除并重拉 `counts` + 当前页；否则仅局部更新徽标 |
| 前端 | 旧后端用 `Array.isArray(knowledge_types)` 判定 | `Array.isArray(resp.knowledge_types)` 为真才启用 7 chips，否则 fallback 3 chips；`e.knowledge_type` 缺失时用 `item_type` 映射；无 `data-set-kind` 入口 |
| 前端 | 改类型菜单 fixed/Esc/焦点/aria | 菜单用 `position:fixed` 定位到徽标下方并视口内钳制；`Esc` 关闭、点击外部关闭、焦点落在当前项、按钮 `aria-haspopup="menu"` / `aria-expanded` / `role="menu"` / `role="menuitemradio"` |
| 前端 | 补响应样例 JSON | 见 §8.3 |
| 性能 | 预算口径错位（路线图 p50≤50ms / ≤60KB） | §3.4 预算表改为**对齐路线图目标**：`GET /wordbook?limit=30` p50 ≤ 50ms、全量 gz ≤ 60KB（P-11 负责最终达标）；本方案承诺增量 ≤5ms / ≤1.3KB gz、SQL 不增、首屏 0 增量 |
| 性能 | 筛选请求立即带 `limit=30` | 引入 `state.kind` 后所有筛选请求（含 chips 点击与深链首屏）统一带 `limit=30`，由 P-11 的分页契约承接；`has_more` 正确驱动「加载更多」 |
| 性能 | P-11 SQL 下推补索引 | P-11 将过滤下推 SQL 时同步建 `CREATE INDEX IF NOT EXISTS ix_wordbook_user_kind ON wordbook_entries(user_id, item_type, knowledge_type)`；本方案不加索引（保持 SQL=5），顺序为**PROP-01 先落地、P-11 rebase** |
| 性能 | 回滚再升级有漏洞 | 每次启动**幂等修复**：`UPDATE wordbook_entries SET knowledge_type='word' WHERE item_type='word' AND knowledge_type!='word'; UPDATE wordbook_entries SET knowledge_type='phrase', classify_source='legacy' WHERE item_type='phrase' AND knowledge_type='word' AND classify_source!='user';`（仅在新增列后执行，不覆盖 `classify_source='user'` 的手改值——见 §8.4） |
| 性能 | `knowledge_label` 改前端映射 | 服务端只下发 `knowledge_type` 与 `knowledge_types` 元数据 code/label（用于 chips 文案），**`items[]` 不再加 `knowledge_label` 字段**；中文标签唯一映射源在 `pages-wordbook.js` + `ui.js` 共用常量，减小响应体 |
| 后端 | 迁移与回滚 SQL 落文档、`PATCH` 边界、样例与 422 detail、启动幂等 | 见 §8.3、§8.4；`PATCH` 只写 `knowledge_type` + `classify_source`，显式禁止触碰 `status` / `mastery` / `review_states` / `word_recordings` / `item_type` / `lemma_key`，由测试 #13 守护 |

### 8.3 接口样例与错误形状（v2 补充）

`GET /api/v1/wordbook?knowledge_type=pattern&limit=30`：

```json
{
  "items": [
    {"id": 12, "term": "be used to", "lemma_key": "be used to", "item_type": "phrase",
     "knowledge_type": "pattern", "classify_source": "user",
     "source_video_id": "v_xxx", "source_title": "TED: How habits form",
     "contexts": [{"sentence": "You may be used to + doing ...", "start_ms": 14200, "end_ms": 16800}],
     "status": "learning", "...": "其余既有字段不变"}
  ],
  "counts": {"total": 124, "words": 116, "phrases": 8,
             "knowledge": {"word": 116, "phrase": 4, "collocation": 1, "pattern": 2, "expression": 1, "phrasal_verb": 0}},
  "knowledge_types": [{"code": "word", "label": "单词", "item_type": "word"}, "...共 6 项"],
  "total": 2, "limit": 30, "offset": 0, "has_more": false
}
```

`POST /api/v1/wordbook` 请求 `{"term":"give up","item_type":"phrase","knowledge_type":"phrasal_verb"}` → 200 `{"added":1,"existing":0,"entry":{"knowledge_type":"phrasal_verb","classify_source":"user",...}}`。
`PATCH /api/v1/wordbook/12` 请求 `{"knowledge_type":"collocation"}` → 200 `{"entry":{...}}`（仅 `knowledge_type` 与 `classify_source` 变更）。

422 统一形状（沿用 FastAPI validation handler）：`{"detail": "VALIDATION_ERROR", "message": "knowledge_type 仅支持 word / phrase / collocation / pattern / expression / phrasal_verb"}`；类型不兼容 `{"detail": "VALIDATION_ERROR", "message": "该类型与条目形式（单词/短语）不匹配"}`；单词条目改类型 `{"detail": "VALIDATION_ERROR", "message": "单词类条目不支持修改类型"}`。

### 8.4 迁移与回滚 SQL（v2 定稿）

```sql
-- 首次启动（仅当新增列时执行，幂等）
ALTER TABLE wordbook_entries ADD COLUMN knowledge_type VARCHAR(20) NOT NULL DEFAULT 'word';
ALTER TABLE wordbook_entries ADD COLUMN classify_source VARCHAR(12) NOT NULL DEFAULT 'auto';
UPDATE wordbook_entries
   SET knowledge_type = CASE WHEN item_type='phrase' THEN 'phrase' ELSE 'word' END,
       classify_source = 'legacy';
-- 每次启动幂等修复（回滚旧代码后再升级，修复被 DEFAULT 'word' 抹掉的 phrase）
UPDATE wordbook_entries SET knowledge_type='word'
 WHERE item_type='word' AND knowledge_type!='word';
UPDATE wordbook_entries SET knowledge_type='phrase', classify_source='legacy'
 WHERE item_type='phrase' AND knowledge_type='word' AND classify_source!='user';
-- 回滚：代码回滚后旧代码忽略新增两列，无需 DROP；如需复位分类
UPDATE wordbook_entries SET knowledge_type='word' WHERE item_type='word';
UPDATE wordbook_entries SET knowledge_type='phrase', classify_source='legacy' WHERE item_type='phrase';
```

### 8.5 待决问题拍板（Q1–Q8 全部关闭）

Q1=A（按形式回填，旧行 `classify_source=legacy`）；Q2=A（仅短语类 5 选 1 手改，`classify_source=user` 保护）；Q3=A（六类一次上线，0 计数 chip 不隐藏并引导手改）；Q4=A（复习筛选归 PROP-02）；Q5=A（AI 自动归类与 admin 批量回填放 v0.3，须带 token 预算 / 月度成本记账 / 离线脚本）；Q6=A（本期 v0.2 不同步 uni-app，Web 含移动 H5 已覆盖，接口兼容）；Q7=A（word 条目不可手改）；Q8=采纳「单词 / 短语 / 搭配 / 句型 / 表达 / 短语动词」。`classify_source` 改名生效。
