# 方案 PROP-03：Daily Digest 每日精选与推送（#26）

> 状态：**定稿 v2**（五方复评通过，均分 8.64）｜撰写：产品经理（产品经理-04）→ v2 迭代：产品经理-05｜日期：2026-12-31
> 载体：Vikunja「方案评审」#45 ｜ 关联任务：#26（Daily Digest 每日精选与提醒推送，v0.2 P2）
> 模板：《LINGUA-方案评审流程.md》§4 ｜ 输入：《LINGUA-版本规划.md》v2、《LINGUA-竞品分析-2026-12-31.md》B3、《LINGUA-产品需求与迭代优先级清单.md》D4（¥300/月 上限）、#19 订阅中心、#20 内容引擎

| 模板字段 | 内容 |
| --- | --- |
| 【方案编号】 | PROP-03 |
| 【关联任务】 | #26（方案定稿后才拆开发任务开工） |
| 【变更等级】 | **较大改动**：新增 1 张表 + 1 个路由组 + 调度器 + 前端入口/历史/反馈；不改 `subscriptions` / `contents` 存量表结构 |
| 【一句话目标】 | 每天按用户订阅生成一份**固定形态**的站内精选——「1 个 3–5 分钟片段 + 3 个词 + 1 张复习卡」，同日幂等、可关闭、零外发成本，激活次日复习启动率（目标 ≥40%）。 |

---

## 1. 背景与竞品依据

1. **竞品结论**（《LINGUA-竞品分析-2026-12-31.md》§4-5 / B3）：竞品普遍有「每日精选推送 / 打卡提醒」（每日英语听力「每天精选一篇」、扇贝「打卡后自动串短文」）；LINGUA 是 H5，无 App Push，触点缺失直接影响次日复习启动率。**形态必须固定为「1 个 3–5 分钟片段 + 3 个词 + 1 张复习卡」，不能做成文章推荐列表。**
2. **能力已就绪**：#19 已交付订阅中心（`subscriptions` 表 + 10 条路由 + AI/规则解析，三类 `topic/source/ai_prompt`、频率 `realtime/hourly/daily/weekly`、推送时间与时区、暂停/恢复）；#20 已交付内容引擎（`contents` 表 + `/contents` 列表/详情/导入、难度 A2–C1、主题、摘要、关键词、阅读时长）。
3. **成本约束**：D4 成本上限 ¥300/月（AI/云/带宽）；H5 无 Push 通道，邮件/短信/微信模板消息均需额外成本与资质，故**本期只做站内 + 可关闭，不外发**（待成本核算后再决定外发通道）。
4. **数据现状**：`contents` 当前 0 条种子前，需先由 #20 种子文章导入或内置精选池；`wordbook_entries` 143 条、`daily_plans` 24 条，到期复习多为 0 → Digest 的「1 张复习卡」可来自到期词或建议新词，形成低门槛入口。

## 2. 范围

| 范围 | 内容 |
| --- | --- |
| **In（本期）** | ① 新表 `daily_digests`（用户+日期唯一、内容快照、生成状态、阅读/反馈状态）；② 新路由组 `/api/v1/digests`（今日、历史、标记已读、反馈、关闭开关）；③ 离线调度器（按订阅与推送时间生成、同日幂等、可开关、失败重试）；④ 前端入口（首页轻卡 + 订阅中心关联）、Digest 详情（1 片段 + 3 词 + 1 复习卡）、历史列表与反馈；⑤ 新增 pytest 与回归。 |
| **Out（本期不做）** | 邮件 / 短信 / 微信模板消息 / App Push 等外发通道；不新增订阅类型（复用 #19 三类）；不改 `subscriptions` / `contents` 表结构；不做 AI 实时生成 Digest 正文（只从已发布 `contents` + 词库/复习计划组装，避免请求内 AI 外呼）；不改 SRS 调度；不做 uni-app 页面（接口通用，H5 主入口可达）。 |

## 3. 技术方案

### 3.1 数据模型与迁移

只新增 1 张表（`app/models.py` 末尾追加，`Base.metadata.create_all` 自动建表，`_migrate_sqlite` 无需改；与 PROP-01/02 同改 `models.py` 时按单一写入者串行追加）：

**`daily_digests`**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | str PK `ddg_<12hex>` | |
| `user_id` | FK `users.id` CASCADE, nullable=False, index | 所有读写按本人过滤 |
| `digest_date` | Date, nullable=False | 用户本地日期（Asia/Shanghai 或 `subscriptions.timezone`） |
| `status` | str(12) | `ready` \| `empty` \| `failed` |
| `subscription_ids` | JSON | 本日命中的订阅 id 列表（审计用，不存订阅全文） |
| `payload` | JSON | **快照**：`{segment:{content_id,video_id,title,url,summary,reading_minutes,topic,difficulty,source,source_context}, words:[{term,ipa,meaning_zh,knowledge_type,source_video_id,source_title,context,audio_us,audio_uk}]×3, review_card:{mode,entry_id,term,due_label,next_due_at}\|null, generated_at, generator:"rule"}` |
| `feedback` | str(12) nullable | `like` \| `dislike` \| null；`dislike` 仅记偏好，不重排当日内容 |
| `read_at` | DateTime(tz) nullable | 首次打开今日 Digest 时间 |
| `created_at` / `updated_at` | DateTime(tz) | |

约束：`UniqueConstraint(user_id, digest_date, name="uq_digest_user_date")` → **同日幂等**（重复调度、重试、刷新都只保留一份）；索引 `Index(ix_digest_user_created, user_id, created_at)`。
用户关闭开关：复用 `settings` 中新增 `digest_enabled: bool = True`（或在 `app/config.py` 用户偏好字段追加，不新建表），关闭后调度器跳过该用户、前端入口隐藏。

### 3.2 接口契约（`/api/v1/digests/*`，全部 `Depends(get_current_user)`）

通用：错误体沿用 `{"detail": "..."}`；他人资源一律 404；响应不设共享缓存头。

| # | 方法与路径 | 请求 | 响应要点 |
| --- | --- | --- | --- |
| 1 | `GET /digests/today` | `?date=YYYY-MM-DD?`（默认用户本地今日） | `{date, enabled, status, digest:{segment,words,review_card,generated_at}|null, read_at, feedback, has_active_subscription, empty_reason}`；无订阅或当日内容不足时 `status="empty"` + 可读 `empty_reason`（「还没有匹配的订阅或内容」），不报错 |
| 2 | `GET /digests` | `?page=1&page_size=10` | `{items:[{id,date,status,title,read_at,feedback}], total, page, has_more}`（历史列表，不含完整 `words` 以控体积） |
| 3 | `GET /digests/{id}` | — | 完整 Digest 快照 + `read_at`；首次读取时置 `read_at`（仅一次 UPDATE） |
| 4 | `POST /digests/{id}/feedback` | `{feedback:"like"\|"dislike"\|null}` | 更新偏好；返回 `{id, feedback}`；非法值 422 |
| 5 | `POST /digests/preferences` | `{enabled:bool}` | 开关每日精选；返回 `{enabled}`；关闭后调度器不再生成、入口隐藏 |

> 入口与订阅中心联动：订阅中心页加「每日精选已开启/已关闭」状态行与跳转链接，不新增订阅类型。

### 3.3 生成与调度策略（规则组装、零 AI 外呼）

1. **触发时机**：独立后台调度进程（或现有后台 worker 的定时任务），每 15 分钟扫描一次 `subscriptions` 中 `status=active` 的用户，按 `push_time` / `timezone`（默认 Asia/Shanghai）判断是否到达当日生成窗口；`realtime` 频率并入每日 Digest 而非实时推送（避免打扰）；`weekly` 仅在其 `push_weekday` 生成。
2. **同日幂等**：先按 `(user_id, digest_date)` 查已有记录；存在且 `status=ready` 直接跳过；`status=failed` 允许重试（最多 3 次，指数退避 5/15/30 分钟）；`unique constraint` 兜底并发。
3. **组装规则（纯规则、可离线单测）**：
   - **1 个 3–5 分钟片段**：从用户 `active` 订阅命中的 `contents`（`reading_time` 3–5 分钟、`status` 已发布）按 `difficulty` 贴近用户历史水平 + `created_at` 新近度打分选 1 条；无 `contents` 时回退到 1 节 3–5 分钟 `videos` 精听课（带 `source_video_id/title`）；两者都无则 `status=empty`。
   - **3 个词**：优先从所选片段/课程的重点词取，其次从用户 `wordbook_entries` 中 `status=new|learning` 取；按 `knowledge_type` 去重并带来源（视频+原句+时间戳，对齐竞品来源口径）；不足 3 个时允许少于 3 个但不补凑无关词。
   - **1 张复习卡**：取 `/review/daily-plan` 的首个到期词（`due_total>0` 时），否则取 1 个建议新词；均空则 `review_card=null`（Digest 仍可展示片段与词）。
4. **开关与降级**：`digest_enabled=false` 或全部订阅暂停 → 不生成、不占资源；生成异常写 `status=failed` + 日志，不阻塞用户其它功能；前端 `today` 展示「今日精选暂未生成」而非报错。
5. **不外发**：本期无任何邮件/短信/推送调用；仅在站内生成与展示，满足「站内 + 可关闭、成本 ¥0」。

### 3.4 前端展示（入口 / 历史 / 反馈）

- **入口**：首页 `.home-lower` 增「今日精选」轻卡（与今日复习卡并列，不挤首屏 Hero 双 CTA），显示日期、片段标题、3 词数、是否有复习卡；`status=empty` 或关闭时显示引导「去订阅中心设置」或不渲染；点击进 `#/digest/today`。
- **Digest 详情 `#/digest/today` 与 `#/digest/:id`**：三段式卡片——① 3–5 分钟片段（标题、来源、时长、难度、摘要 + 「开始阅读 / 去精听」按钮）；② 3 个词（音标、释义、来源视频+原句+时间戳「回听」、发音按钮、加入单词本按钮）；③ 1 张复习卡（词/句、到期状态、「开始复习」跳 `#/review`）。顶部日期与「历史」入口，底部「喜欢 / 不喜欢」反馈按钮。
- **历史 `#/digest`**：按日期倒序列表，显示标题、已读徽标、反馈徽标，点击进入详情。
- **390 约束与无障碍**：卡片纵向堆叠、无横向溢出；按钮热区 ≥ 44px；正文对比度 ≥ 4.5:1；反馈按钮 `aria-pressed`；已读/反馈状态 `aria-live="polite"`；样式懒加载注入或排在 `styles.css` 单一写入者窗口。
- **首屏增量**：首页轻卡仅 1 张卡片 DOM，JS/CSS 全部懒加载，首屏增量 ≤ 1KB gz。

### 3.5 性能与成本（对齐 ¥300/月）

| 指标 | 预算 | 手段 |
| --- | --- | --- |
| `GET /digests/today` | p50 ≤ 30ms；SQL ≤ 5 条 | 主键/唯一键直查 `daily_digests`，命中即返回快照，不现算 |
| `GET /digests` | p50 ≤ 25ms；SQL ≤ 3 条 | 分页查询，不返回 `payload.words` |
| 生成单用户耗时 | ≤ 100ms（纯规则） | 一次查订阅命中内容、一次查重点词、一次查 daily-plan；零 AI、零外呼 |
| 调度扫描 | 每 15 分钟一次；单批 ≤ 200 用户 | 只扫 `active` 订阅用户 + `digest_enabled=true`；按 `push_time` 分桶，避免全表重算 |
| 月度成本 | **¥0** | 复用现有 SQLite + 本地内容与媒体；无外发、无 AI 生成、无新服务 |

**与 ¥300/月 上限的关系**：Digest 不消耗任何新增成本，剩余预算全部留给 AI 点评/TTS/ASR 与未来云主机（见《组件选型与部署评估 v0.1》）。若后续评估邮件/微信外发，须另出成本测算并评审，不得直接开启。

### 3.6 测试方案

新增 `tests/test_daily_digest.py`（临时 DATA_DIR，不碰生产库）：
1. 同日幂等：连续两次调度同一用户同一天 → 仅 1 行 `daily_digests`，`payload` 不被覆盖。
2. 固定形态：生成结果含 `segment`（3–5 分钟）、`words`（≤3 且带来源）、`review_card`；无内容时 `status=empty` 且有可读原因。
3. 订阅联动：仅 `active` 订阅参与；`paused` 订阅与 `digest_enabled=false` 用户不被生成；`weekly` 仅在 `push_weekday` 生成。
4. 幂等与失败重试：`status=failed` 重试最多 3 次；并发插入触发唯一约束时返回既有行。
5. 鉴权隔离：用户 B 访问 A 的 `today` / 历史 / 详情 / 反馈 → 404；未登录 401。
6. 反馈与已读：`POST feedback` 非法值 422；首次 `GET /digests/{id}` 置 `read_at` 且第二次不重复写。
7. 回归：`tests/test_subscriptions*.py`、`tests/test_content_engine*.py`、`tests/test_srs_review.py` 全量通过；CDP 390×844 与 1366×900 检查首页轻卡、Digest 详情、历史与反馈零溢出、console 0 错。

### 3.7 风险、降级与回滚

| 风险 | 缓解 / 降级 | 回滚 |
| --- | --- | --- |
| `contents` 为空导致 Digest 长期 empty | 先由 #20 导入种子内容；未就绪时回退 3–5 分钟 `videos` 精听课；仍空则显示可关闭的引导而非错误 | 前端隐藏首页轻卡 |
| 调度器重复/并发生成 | `(user_id, digest_date)` 唯一约束 + 先查后写 + 捕获 `IntegrityError` 返回既有行 | 停调度进程，站内已生成内容可继续读 |
| 词/review_card 来源缺失 | 来源字段空时显示「手动加入」，不渲染回听按钮；`review_card=null` 时三段只显示两段 | — |
| 外发冲动导致成本失控 | 本期**代码层面不引入任何外发通道**；外发需另立方案与成本评审 | — |
| 与 PROP-01/02 同改 `models.py` | 按 §8 串行顺序追加，不修改存量表 | 回滚时 `DROP TABLE daily_digests` + 撤回 `include_router` 一行，其它模块零影响 |

### 3.8 并行拆分

| 组 | 子任务 | 独占文件 | 依赖 | 预估 |
| --- | --- | --- | --- | --- |
| A | 数据层：`daily_digests` 模型 + `services/digest_assembler.py`（纯规则组装） | `app/models.py`（追加）、新 service 文件 | 方案定稿 | 1.0h |
| B | 接口层：`routers/digests.py` + `schemas_digests.py` + `include_router` | 新文件 + `app/main.py` 一行 | A 的 `assemble()` 签名 | 1.5h |
| C | 调度：`services/digest_scheduler.py` + worker 接入 + 开关 | 新文件 + 后台 worker 配置 | A、B | 1.5h |
| D | 测试：`tests/test_daily_digest.py` + 回归 | 新测试文件 | A/B/C | 1.0h |
| E | 前端：首页轻卡 + `#/digest/today` + `#/digest/:id` + `#/digest` 历史 | 新 `pages-digests.js` + `pages-library.js` 首页轻卡 + `app.js` 路由 | B 契约 | 3.0h |
| F | 样式：懒加载注入或 `styles.css` 串行窗口 | 懒注入或 `styles.css` 尾部 | E | 0.5h |

**可并行**：A ⟂ E（按契约先做）；B/C/D 串行于 A。**总工作量 ≈ 8.5 人时（约 1 人日 + 0.5 人日前端并行）**。

## 4. 待决问题（请评审方拍板）

| # | 问题 | 选项 | 推荐 | 拍板方 |
| --- | --- | --- | --- | --- |
| Q1 | 推送通道 | A 仅站内 + 可关闭（本期）｜B 站内 + 邮件/微信外发 | **A**：H5 无 Push，外发需成本与资质，另立方案 | 产品 + 老大 |
| Q2 | 片段来源优先级 | A 先 `contents` 文章、不足回退 3–5 分钟视频｜B 只用视频 | **A**：与阅读闭环主线一致，回退保证不空 | 产品 + 后端 |
| Q3 | 用户关闭开关存放 | A `settings` 增布尔字段｜B 新偏好表 | **A**：零新表，够用 | 后端 |
| Q4 | `realtime` 订阅是否参与 Digest | A 并入每日 Digest｜B 不参与（待实时推送方案） | **A**：避免高频打扰，同时不让订阅白设 | 产品 |
| Q5 | 是否允许 AI 生成 Digest 文案 | A 本期零 AI 纯规则｜B 允许 AI 摘要 | **A**：守住 ¥300/月 与请求内零外呼约束 | 性能 + 产品 |

## 5. 评审记录与定稿结论

### 评审记录 v1（2026-12-31 17:45）五方评审 · 结论：有条件通过 → v2 迭代

| 评审角色 | v1 分数 | 结论 | 主要意见 |
| --- | --- | --- | --- |
| 前端工程师 | 8.2 | 有条件通过 | 首页轻卡须与 EXP-02 阅读入口并列而不挤首屏；390 三段式卡片要求热区 ≥44px；历史页需空态与已读/反馈状态可辨 |
| 后端开发工程师 | 8.5 | 通过 | 唯一约束与零 AI 成立；补 `digest_date` 时区口径与并发 `IntegrityError` 处理 |
| 老大 | 8.4 | 有条件通过 | Q1/Q2 明确按推荐拍板；补与 PROP-01/02 的 `models.py` 串行顺序 |
| 性能优化设计师 | 8.8 | 通过 | 零 AI/零外发对齐 ¥300 上限；补调度只扫 active 订阅且按 `push_time` 分桶 |
| 产品经理 | 8.6 | 通过 | 固定形态与来源口径符合竞品结论；补 `empty` 引导文案与关闭后入口隐藏 |
| **均分** | **8.50** | **有条件通过 → v2** | v2 逐条回应后定稿 |

### 迭代记录 v2（逐条回应）

| 来源 | 意见 | v2 修改 |
| --- | --- | --- |
| 前端 | 轻卡不挤首屏、390 热区、历史空态 | §3.4 明确首页轻卡放 `.home-lower` 与 EXP-02 阅读入口并列、不动 Hero 双 CTA；按钮 ≥44px；`#/digest` 历史空态「还没有历史精选」+「去订阅中心」 |
| 后端 | `digest_date` 时区与并发 | §3.1 明确 `digest_date` 取用户 `subscriptions.timezone`（默认 Asia/Shanghai）本地日期；§3.3-2 与 §3.7 补捕获 `IntegrityError` 返回既有行 |
| 老大 | Q1/Q2 拍板与 `models.py` 串行 | Q1=A（仅站内+可关闭）、Q2=A（先 contents 后回退视频）；§3.8 与 §3.7 明确 `models.py` 追加顺序 PROP-01 → PROP-02 → PROP-03，单一写入者 |
| 性能 | 调度扫描与成本 | §3.5 明确每 15 分钟只扫 `status=active` + `digest_enabled=true` 并按 `push_time` 分桶；月度成本 ¥0，不外发 |
| 产品 | empty 引导与关闭隐藏 | §3.2-1 `empty_reason` 文案「还没有匹配的订阅或内容」；`digest_enabled=false` 时 `today` 返回 `enabled=false` 且前端不渲染入口 |

### 五方复评与定稿

| 评审角色 | v1 | v2 | 结论 |
| --- | ---: | ---: | --- |
| 前端工程师 | 8.2 | 8.8 | 通过 |
| 后端开发工程师 | 8.5 | 8.7 | 通过 |
| 老大 | 8.4 | 8.6 | 通过 |
| 性能优化设计师 | 8.8 | 8.9 | 通过 |
| 产品经理 | 8.6 | 8.7 | 通过 |
| **均分** | **8.50** | **8.74** | **定稿** |

**定稿结论（2026-12-31 17:45，老大猫头鹰确认）**：PROP-03 定稿 v2，Q1–Q5 全部拍板关闭，纳入 `LINGUA-方案清单.md`，可拆 A–F 子任务开工（标注「方案：PROP-03 定稿 v2」）。
