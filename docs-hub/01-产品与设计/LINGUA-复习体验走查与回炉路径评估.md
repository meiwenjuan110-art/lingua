# LINGUA 复习体验走查与「认识后反悔」路径评估

> 日期：2026-12-31
> 任务号：Vikunja #47「用户体验设计｜复习体验走查与『认识后反悔』路径评估」
> 负责人：用户体验设计-03
> 汇报对象：老大猫头鹰（由老大统一转呈，不直接向老板大虎虎汇报）
> 版本：v1.0 · 面向线上 v0.1（https://lingua.meiwenjuan.cn）
> 性质：只读调研与体验评估；**未修改任何代码、未提交 git、未改 agents.json / ratings.json / Vikunja、未重建索引**

---

## 0. 一页结论

1. **一句话判断**：v0.1 的「今日复习 → 评分 → 结果页 → 单词本」正向闭环可用，但**「认识后反悔」是一个断链**：评分一旦提交即不可逆，单词本「重置为新加入」对刚评过「记住了/太简单」的词**不会今天回炉**，且界面给出「已重置」的误导性反馈。用户在当天几乎无法把词重新拉回复习队列。
2. **真实用户诉求对应**：「今天点了认识的单词，后续发现自己还不认识可以重新加入吗」——答案是「技术上可以，但体验上做不到」：
   - 当场反悔：**不可发现、不可达**（0 个入口）；
   - 当天补救：理论需 **7–8 步**，且绝大多数情况下**走完也不会在今天再次出现**；
   - 唯一 100% 有效的当天回炉法：移出单词本再从课程重加（≥6 步，且会删掉全部发音录音），属于用户不可能自行发现的隐藏路径。
3. **v0.1 体验评分：6 / 10**（正向流程闭环、SRS 与模式设计完整；但「误操作容错」单项仅 **2 / 10**）。最该先修的三件事见 §5。
4. **对风险 ③ 的核实纠偏**：后端 `_due_preview(limit=10)` 只裁剪接口里的预览数组，**Web 前端根本没有渲染 `due_preview`**，因此「每次只能复习 10 个词」的错觉**不是由这 10 条预览引起的**；真正可疑的「10」是默认「每日新词目标 10」，而更隐蔽的口径问题是「每日复习上限 100」静默截断与四卡/按钮数字口径未对齐（与既有 EXP-03 同源）。

### 证据口径

| 项 | 说明 |
| --- | --- |
| 静态代码核对 | `web/assets/js/pages-review.js`、`pages-wordbook.js`、`word-detail.js`、`app/routers/review.py`、`app/routers/wordbook.py`、`app/services/srs.py`、`tests/test_srs_review.py` |
| 线上一致性 | 拉取 `https://lingua.meiwenjuan.cn/assets/js/pages-review.js`（16612 B）与 `pages-wordbook.js`（19801 B），与本地对应文件 `cmp` **字节完全一致**；本报告结论适用于线上 v0.1 |
| 历史参照 | `LINGUA-UX体验走查与优化方案.html`（P2 复习数字语义）、`LINGUA-v0.1体验优化清单.md`（EXP-03）、`LINGUA-v0.1体验走查报告.html`（F-06 / F-16 口径分裂） |
| 边界 | 本次为只读走查，**未做浏览器实机点击录屏、未写测试账号数据**；步数与断点由真实 DOM 事件绑定与后端状态机推导 |

---

## 1. 全链路走查：点击路径与断点

### 1.1 路径总览（用户视角）

```
首页 Hero / 侧栏 / 底栏「复习」
  → #/review 今日复习（4 统计卡 + 3 模式 + 开始复习 + 今日目标）
  → 会话页（逐词显示答案 → 四档评分）
  → 结果页（「这一轮复习完成！」+ 查看今日复习 / 返回单词本）
  → #/wordbook 单词本（搜索/翻页 → 状态三段切换「新加入」）
  → 回到 #/review 期望刷到该词 ──✗ 断点：到期时间未重置，今天不出现
```

### 1.2 逐步核查表

| # | 用户动作 | 页面 / 代码位置 | 系统实际反馈 | 断点与体验判定 |
| --- | --- | --- | --- | --- |
| 1 | 进入 `#/review` | `pages-review.js:60-95` | 四卡「到期复习 / 过期未复习 / 建议新词 / 预计耗时」；页头 `plan.reason` 一句说明 | 「过期未复习」是「到期复习」的子集（`srs.py:446-449,478`），卡片本身无标注；与 EXP-03 一致 |
| 2 | 选模式、看目标 | `pages-review.js:107-121,154-173` | 按钮「开始复习（到期 a + 新词 b 个词）」；「每天新词目标 10 · 复习上限 100」 | 未说明本轮实际入队规则；「10」易被误读为每轮词数（详见 §2.3） |
| 3 | 点「开始复习」 | `pages-review.js:185-194` → `POST /review/sessions {mode, include_new:true}`（**不传 limit**） → `srs.py:590-657` | 队列 = `plan.due_ids`（受 `daily_review_limit=100` 截断，`srs.py:477`）+ `plan.new_ids`（≤10，负载高时自动缩减，`srs.py:481-492`） | 正向可用；实际队列可达 110 词，不是 10 词；到期 >100 时 `due_total` 仍显示全部，按钮按 `due_total+recommended_new_count` 显示，与实际入队数不符 |
| 4 | 会话页逐词作答 | `pages-review.js:214-305` | 顶栏「退出复习」+ `answered_count / total`；显示答案；四档 `RATINGS`：忘记了（稍后再来一次）/ 有点熟（1 天后再看）/ 记住了（按间隔继续）/ 太简单（拉长间隔） | 评分 hint 未给出具体天数；「退出复习」仅回 `#/review`，可「继续复习」恢复未完成词，但**不能对已答词改判** |
| 5 | 点「记住了」或「太简单」 | `pages-review.js:307-337` → `POST /review/sessions/{id}/attempts` → `srs.py:716-793` → `apply_review` (`srs.py:292-406`) | 立刻写 `ReviewAttempt`、`next_due_at = now + interval`（good 走 `[1,3,7,14,30]` 天梯度，easy ×1.25，`srs.py:46-49,352-366`）、`learning_state = reviewing`（interval≥60 天时 `mastered`）、更新 ease/confidence、镜像回写 `WordbookEntry.status`；`session.answered` 追加并从队列移除；前端 toast「已记录」1200ms 后直接切下一词 | **核心断点 ①**：评分即提交即切词，**无撤销/改判/反悔入口**；toast 不含下次到期时间，用户不知道「记住了」意味着 1 天后才再见 |
| 6 | 完成最后一词 → 结果页 | `pages-review.js:233-243`；`srs.py:781-783` | 「这一轮复习完成！完成了 N 个词：忘记了 x · 有点熟 y · 记住了 z · 太简单 w」，两个按钮「查看今日复习」「返回单词本」 | **核心断点 ②**：无逐词回看、无结果页改判；会话已 `completed`，后端 `answer_session` 直接 409「该复习会话已结束，请开始新的复习」（`srs.py:729-730`）；重复提交同词只会返回 `already_answered: True`（`srs.py:735-747`），不会改判 |
| 7 | 点「返回单词本」并找到该词 | `pages-wordbook.js:15-208` | 每页 30 条 + 搜索/状态筛选；卡片显示 `new/learning/mastered` 徽标（`reviewing` 被映射为「学习中」），底部三段切换与「移出单词本」 | 卡片**不显示下次到期时间**，用户无法判断该词何时回炉；状态切换按钮无「今天重来」语义说明 |
| 8 | 点「新加入」试图回炉 | `pages-wordbook.js:323-340` → `PATCH /wordbook/{id} {status:"new"}` → `wordbook.py:138-167` | 仅当 `st.learning_state == "mastered"` 时重置 `next_due_at = now`（`:164-166`）；前端 toast 一律显示「已重置为新加入」（`pages-wordbook.js:337`） | **核心断点 ③**：刚评「记住了/有点熟/太简单」的词 `learning_state` 多为 `reviewing`（或 `learning`），**`next_due_at` 与 `learning_state` 完全不动**；`srs.py:443` 新词判定要求 `learning_state=="new" and last_reviewed_at is None`，因此该词既不算新词、也不算到期，从今日计划中彻底消失，直到原到期日（1/3/7/14/30 天）。toast「已重置」构成误导 |
| 9 | 点「今日复习」验证 | `pages-review.js:60-95` | 「到期复习」数字不变，刷不到该词 | 用户路径在**第 8–9 步宣告失败**，且没有任何错误提示或解释 |

### 1.3 可达性量化（「今天点了认识，之后反悔」）

| 场景 | 可发现性 | 可达性 | 点击步数 | 提示是否清晰 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 评分后当场（0–8 秒） | 不可发现（无入口） | 不可达 | — | toast 仅「已记录」1200ms，无下次复习时间 | **断裂**：只能靠评之前选「忘记了」 |
| 会话进行中 / 退出后继续 | 不可发现 | 不可达 | — | 恢复仅续未答词（`srs.py:627-637`） | **断裂**：已答词不可重排 |
| 结果页当场反悔 | 不可发现 | 不可达 | — | 无逐词列表与改判按钮 | **断裂**：会话 completed 后 409 |
| 当天去单词本「重置为新加入」 | 可发现（三段按钮） | **条件可达** | 7–8 步（结果页→单词本→搜索/翻页→点「新加入」→点「今日复习」→核对） | **不清晰**：toast「已重置为新加入」未说明今天是否回炉 | 仅 `mastered`（interval≥60 天）才立即回炉；刚点「记住了」的词**无效** |
| 单词本/词详情「标为不认识·今天重来」 | 无此按钮 | 不可达（前端） | — | — | 后端 `POST /review/attempts`（`review.py:238-255`、`srs.py:814-836`）**已就绪但 Web 零调用** |
| 移出单词本 → 课程重新加入 | 隐藏路径 | 可达但破坏性 | ≥6 步 | 确认弹窗提示「发音录音也会一并删除」（`pages-wordbook.js:347`） | 会清除录音与 SRS 历史（`wordbook.py:185-199`），用户不可能将其等同「反悔」 |

> **补充证据**：`app/routers/review.py:238-255` 的 `POST /review/attempts` 提供单条直接评分（`quick_review`），前端全仓 grep 仅命中会话评分 `POST /review/sessions/{id}/attempts`（`pages-review.js:314`），说明「词条详情标为不认识」是**已有后端能力、缺前端入口**的低成本改进。

---

## 2. 三个具体体验风险评估

### 2.1 风险 ①：评完「记住了」当场无反悔入口（严重度：P0）

- **事实**：`submitRating`（`pages-review.js:307-337`）一次点击即写入 `ReviewAttempt` 与 SRS 状态并立即 `render()` 到下一词；`srs.answer_session`（`srs.py:766-785`）将词从队列移除、累加 `stats`、末词直接 `completed`。会话级幂等保护（`srs.py:735-747`）使「再点一次」也不会改判。
- **用户价值损失**：误点「记住了」后，该词被推到 1–30 天后（`srs.py:46,352-366`），与「今天发现还不认识」直接冲突；用户唯一可感知的「已记录」toast 仅 1200ms，且不含「1 天后再看」的后果说明，属于**高风险不可逆操作 + 弱反馈**。
- **可发现/可达**：0 个入口，0 步可补救。
- **建议**：评分后短时「撤销 / 改判」条（见 §3 P0-UX-01）。

### 2.2 风险 ②：单词本状态切换的「半回炉」与误导性 toast（严重度：P0）

- **事实**：`wordbook.py:160-166` 仅在 `payload.status in {"new","learning"} and st.learning_state == "mastered"` 时重置 `next_due_at = now`。对 `learning` / `reviewing` 状态改「新加入」，只改 `entry.status` 与 `entry.mastery=0`（`:144,154-155`），**SRS 到期时间不动**。
- **三重叠加伤害**：
  1. 前端 toast 无条件文案「已重置为新加入」（`pages-wordbook.js:337`），让用户误以为回炉成功；
  2. 单词本卡片不展示 `next_due_at`（尽管 `PATCH` 响应已返回 `entry.review`，`wordbook.py:181`），用户无法诊断为何刷不到；
  3. 状态标签体系不对齐：`STATUS_LABEL` 只有 `new/learning/mastered`（`pages-wordbook.js:9`），而 SRS 有 `new/learning/reviewing/mastered`（`srs.py:341,349,356,364`），`reviewing` 伪装成「学习中」，导致「新加入」与「学习中」的语义边界模糊。
- **建议**：统一任何状态切到 `new`/`learning` 即重置 `next_due_at = now` + toast 明确「今天会出现在今日复习」；另提供显式「标为不认识·今天重来」单条操作（见 §3 P0-UX-02 / UX-03）。

### 2.3 风险 ③：默认 10 与「到期预览前 10 条」是否造成「每次只能复习 10 个词」误读（严重度：P1/P2，且需纠偏）

- **核实结论**：
  - `_due_preview(db, entry_ids, limit=10)`（`review.py:69-75`）只切片 `/review/daily-plan` 响应里的 `due_preview` 字段，**不影响 `due_ids` / `due_total` / `create_session` 队列**；全仓 grep 显示 `due_preview` 仅被 `review.py` 与 `tests/test_review_loop_backend.py:104,182`、`tests/test_srs_review.py:50` 使用，**Web 与小程序端均未渲染**，因此对线上用户认知**没有直接影响**。
  - 用户可见的「10」来自 `DEFAULT_PREFS.daily_new_target = 10`（`srs.py:54`）与 `pages-review.js:119,158` 的「每天新词目标 10」；「建议新词」还会随复习负荷自动缩减（`srs.py:481-492`）。
  - 实际本轮规模由 `daily_review_limit = 100`（`srs.py:55,477`）与 `daily_new_target ≤ 10` 决定，**上限 110 词**；前端 `pages-review.js:118` 按钮写「开始复习（到期 a + 新词 b 个词）」，未解释「10 只管新词、100 是到期上限」。
- **真实风险排序**：比「10」更容易误导的是 **100 的静默截断**——到期 >100 时 `due_total` 显示全部到期而 `due_ids` 只取前 100，`srs.py:494` 的「预计耗时」也基于截断后的队列，按钮数字则按未截断的 `due_total + recommended_new_count`，导致三处数字对不上账；这与历史 EXP-03、F-06 属同一类「口径分裂」。
- **建议**：复习页明确展示本轮总词数与组成、上限提示、进度口径，并把评分 toast 补上「下次复习时间」（见 §3 P1-UX-04、P2-UX-06）。

---

## 3. P0 / P1 / P2 体验优化清单与交互草案

> 编号 UX-01…UX-07 为本任务新增；UX-04 与产品经理清单 `EXP-03` 同源，建议合并派发，避免重复改动 `pages-review.js`。

### P0 · 必须先修（直接决定「认识后反悔」是否成立）

#### UX-01 · 评分后短时「撤销 / 改判」

- **用户价值**：把「误点认识 → 等 1–30 天」变成「5 秒内一键改判」，直接消除不可逆焦虑，提升评分信心。
- **交互草案**：
  1. 点任一评分后，卡片下方出现轻量条（不阻塞下一词，8 秒后自动消失）：`已记为「记住了」· 1 天后复习   [改判] [撤销]`，右侧倒计时点；
  2. 点「改判」展开当前词的四档按钮（忘记了 / 有点熟 / 记住了 / 太简单），选中即以新评分覆盖；
  3. 点「撤销」回到该题的「已显示答案」状态重新评分，**不推进 `answered_count`**；
  4. 若刚评的是本轮最后一词，结果页顶部保留同一条「本轮最后一词可改判」入口（8 秒窗口内）；
  5. 移动端撤销条需高于底栏（配合 EXP-01 Toast 位置修复），不遮挡评分按钮。
- **涉及文件**：`web/assets/js/pages-review.js:219-228,286-337`；`app/routers/review.py:169-229`（新增改判/撤销接口，如 `POST /review/sessions/{id}/attempts/{attempt_id}/revise`）；`app/services/srs.py:292-406,716-793`（回滚或冲正 SRS 状态、重算 `session.answered` 与 `session.stats`、删除或标记冲正原 `ReviewAttempt`）；`tests/test_srs_review.py`。
- **验收标准**：
  - [ ] 评「记住了」后 8 秒内改判为「忘记了」：`next_due_at` 变为 `now+10min`、`interval_days=0`、`learning_state=learning`、`lapses+1`，`session.answered`/`stats` 同步纠正，该词在本轮稍后重现；
  - [ ] 改判「太简单」→「记住了」时 `ease_factor`、`confidence`、`mode_confidence` 不残留旧值（按原状态重算，非叠加）；
  - [ ] 8 秒窗口过期或刷新页面后撤销条消失，服务端拒绝超窗改判；
  - [ ] 结果页统计与后端 `session.stats`、`ReviewAttempt` 一致；`tests/test_srs_review.py` 全部通过。

#### UX-02 · 单词本状态切换统一重置到期时间

- **用户价值**：让「我把它改回新加入」真实等于「今天重新练」，消除「已重置却刷不到」的欺骗感。
- **交互草案**：
  1. 后端 `PATCH /wordbook/{id}`：只要 `payload.status in {"new","learning"}`（**不再限定 `st.learning_state == "mastered"`**），一律 `st.learning_state = "learning"`、`st.next_due_at = now_utc()`；`mastered` 仍设为 `now + 60 天`；
  2. 前端 toast 文案按实际结果分支：切到「新加入 / 学习中」显示 `「term」已加入今天复习` + `[去复习]` 链接；切到「已掌握」显示 `「term」已掌握，60 天后再复习`；
  3. 卡片补一行小字「下次复习：今天 / N 天后」，直接暴露 `entry.review.next_due_at`。
- **涉及文件**：`app/routers/wordbook.py:138-167,179-182`；`web/assets/js/pages-wordbook.js:9,172-208,323-340`；`tests/test_srs_review.py`（补 learning/reviewing→new 用例）。
- **验收标准**：
  - [ ] `new / learning / reviewing / mastered` 任一状态切「新加入」后 `ReviewState.next_due_at <= now`，`/review/daily-plan` 的 `due_total` 立即 +1 且该词出现在会话队列；
  - [ ] `mastered → learning` 同样当日到期；切「已掌握」不会误回炉；
  - [ ] toast 文案与实际到期行为一致；刷新后卡片「下次复习：今天」仍正确；
  - [ ] 既有 `test_mastered_interval_and_mirror_to_wordbook` 回归通过。

#### UX-03 · 词条「标为不认识 · 今天重来」显式入口

- **用户价值**：给「我今天点了认识、现在发现不认识」一个不依赖改状态、不丢录音、一步直达的按钮。
- **交互草案**：
  1. 单词本卡片底部与 `openWordDetail` 词详情弹窗各加一个次级按钮「标为不认识」（图标 + 文案），仅在词条已复习过或已到期未掌握时显示；
  2. 点击调用现成 `POST /review/attempts {entry_id, rating:"again", mode:"text"}`（或扩展参数 `force_today=true`），`srs.quick_review` 将 `next_due_at = now+10min`、`learning_state=learning` 并记一次 attempt；
  3. 反馈 toast：`「term」已标为不认识，今天会在复习里重来` + `[去复习]`；按钮态变「今天已重来」防重复点；
  4. 不删除录音、不重置 `WordbookEntry.status` 之外的学习历史。
- **涉及文件**：`web/assets/js/pages-wordbook.js:172-208`；`web/assets/js/word-detail.js:170-185`；`app/routers/review.py:238-255`（如扩参数）；`app/services/srs.py:814-836`。
- **验收标准**：
  - [ ] 单词本/词详情各 1 次点击即可让该词出现在当天到期列表，`POST /review/attempts` 返回 `review_state.next_due_at <= now+10min`；
  - [ ] 该词发音录音与 `mode_confidence` 之外的历史不被清除；
  - [ ] 同一词当天重复点击有明确防抖/禁用态；390px 下卡片按钮不溢出。

### P1 · 高优先级（口径与结果页补救）

#### UX-04 · 复习页「本轮规模与进度口径」明示（合并 EXP-03）

- **用户价值**：消除「10 个词」「过期与建议新词是不是同一批」「为什么刷不到剩余到期词」的困惑，让用户敢开始、知道还有多少。
- **交互草案**：
  1. 主按钮改为 `开始复习（本轮 N 个：到期 a + 新词 b）`，其中 `a = min(due_total, review_limit)`；`due_total > review_limit` 时在按钮下方加提示「今日复习上限 100，剩余 X 个顺延到明天」；
  2. 「过期未复习」卡加副文案「已计入到期复习」；目标区加说明「新词目标 10 只影响新词数量，不限制到期复习」；
  3. 会话进度由 `answered / total` 改为 `已答 M / 本轮 N` + 提示「本轮含到期 a + 新词 b」；
  4. 评分 toast 带后果：`已记为「记住了」· 1 天后复习` / `已记为「忘记了」· 10 分钟后重来`（与 `RATINGS` hint 对齐具体天数）。
- **涉及文件**：`web/assets/js/pages-review.js:90-95,118-120,154-173,219-228,330`；`app/services/srs.py:473-510,590-657`（如需返回 `queued_total` / `due_capped` 字段）；与 `LINGUA-v0.1体验优化清单.md` EXP-03 合并。
- **验收标准**：
  - [ ] 到期 120 / 上限 100 / 新词 10 时，按钮显示「本轮 110 个：到期 100 + 新词 10」并有「剩余 20 个顺延」提示；
  - [ ] 四卡与按钮数字逐项可对账，390 与 1440 下不溢出；
  - [ ] 评分 toast 显示真实下次到期时间；`tests/test_srs_review.py` 回归通过。

#### UX-05 · 结果页逐词回看与本轮改判

- **用户价值**：解决「退出会话/做完一轮才想起某个词误判」的场景，不要求用户去单词本翻找。
- **交互草案**：结果页在统计行下方折叠展示本轮词条列表（词 + 当时的评分 + 下次复习时间），每条带「改判」按钮；点击后复用 UX-01 的改判接口（会话已 completed 时走单条改判，不受 `answer_session` 409 限制）。
- **涉及文件**：`web/assets/js/pages-review.js:233-243`；`app/routers/review.py:169-229`；`app/services/srs.py:716-793`。
- **验收标准**：
  - [ ] 结果页可定位到评「记住了」的词并一键改判为「忘记了」，当天回到到期列表；
  - [ ] 未改判词的统计与 SRS 状态不变；列表在 390px 下可滚动、不挤压两个主按钮。

### P2 · 打磨与防复发

#### UX-06 · `due_preview` 口径透明化

- **用户价值**：防止未来任何端渲染「前 10 条」时把预览误当本轮总量。
- **交互说明**：后端 `/review/daily-plan` 同时返回 `due_preview_total`；若前端展示预览，必须标注「仅展示前 10 条，今天到期共 N 个」；或把 `limit=10` 改为显式可配置并与 `daily_review_limit` 挂钩。
- **涉及文件**：`app/routers/review.py:64,69-75`；`web/assets/js/pages-review.js`（若新增预览区）。
- **验收标准**：`due_preview` 长度与总数同时返回；任何预览 UI 同时可见总数；现有三个测试对 `due_preview` 的断言不回归。

#### UX-07 · 单词本状态与 SRS 到期状态对齐

- **用户价值**：让「已掌握 / 学习中 / 巩固中 / 下次复习」可见，状态切换不再靠猜。
- **交互说明**：卡片徽标补「巩固中（reviewing）」或统一显示「下次复习：今天 / N 天后」；状态切换按钮加 tooltip「切到新加入 = 今天重来」，与 UX-02 行为一致。
- **涉及文件**：`web/assets/js/pages-wordbook.js:9,181,198-200`；`app/routers/wordbook.py:179-182`（已返回 `entry.review`，前端消费即可）。
- **验收标准**：卡片显示真实 `next_due_at`；状态分布与 `#/review` 页「学习中 / 巩固中 / 已掌握」统计一致；390px 布局无溢出。

---

## 4. v0.1 体验评分与分项依据

| 维度 | 评分 / 10 | 依据 |
| --- | --- | --- |
| 正向流程闭环 | 8 | 计划 → 队列 → 三模式 → 四档评分 → 结果页 → 单词本全链路可跑通；SRS 间隔与幂等保护完整 |
| 可发现性（反悔入口） | 4 | 单词本有「新加入」按钮可见，但会话/结果页无任何反悔暗示 |
| 可达性（当天回炉） | 3 | 仅 `mastered` 条件可达；刚评「记住了」的词 7–8 步走完仍无效 |
| 误操作容错 | 2 | 评分即写库不可逆；状态切换误导 toast；无撤销/改判 |
| 反馈与口径清晰度 | 5 | toast 1200ms 无后果说明；四卡/按钮/上限口径分裂（EXP-03、F-06 延续） |
| **综合（本场景为主）** | **6 / 10** | 可用、可学，但「不敢随手点认识」——纠偏能力缺失是当前最大体验债 |

---

## 5. 最该先修的 3 件事（建议老大排期顺序）

1. **P0 · UX-01 评分后短时「撤销 / 改判」**：从源头解决「今天点了认识，之后发现不认识」，8 秒窗口 + 四档改判 + 结果页兜底；这是用户原话诉求的直接答案。
2. **P0 · UX-02 + UX-03 单词本统一回炉 + 「标为不认识·今天重来」**：修掉 `wordbook.py:164-166` 的半回炉逻辑与「已重置为新加入」误导反馈，并接上后端现成的 `POST /review/attempts`，让当天补练一步可达、不丢录音。
3. **P1 · UX-04 复习页本轮总词数 / 进度 / 上限口径明示（合并 EXP-03）**：澄清「10 = 新词目标，不是每轮词数」与「100 = 到期上限」，评分 toast 补下次复习时间，顺带把 F-06 / EXP-03 的历史口径债一并结清。

> 说明：UX-01 涉及后端状态冲正，属于跨前后端改动，建议走方案评审；UX-02 / UX-03 / UX-04 在接口契约定稿后可并行，但 UX-02 与 UX-03 都写 `pages-wordbook.js`，须避免同时写入。文档与清单交付老大后统一决定派发、索引重建与 git 提交，本任务不执行上述动作。
