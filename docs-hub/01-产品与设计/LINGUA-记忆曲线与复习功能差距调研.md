# LINGUA 记忆曲线与复习功能差距调研

> 日期：2026-12-31 ｜ 任务号：Vikunja #46「产品经理｜艾宾浩斯记忆曲线与复习功能差距调研」
> 负责人：产品经理-05 ｜ 汇报对象：老大猫头鹰（不直接向老板大虎虎汇报）
> 调研方式：只读代码核查 + 文档比对；**未修改任何代码、未改 agents.json / ratings.json / Vikunja、未提交 git、未重建索引**
> 触发问题：① 用户问「是否引入了艾宾浩斯曲线」；② 用户问「今天点了认识的单词，后续发现自己还不认识可以重新加入吗」

---

## 0. 一页结论（给老大猫头鹰）

| 问题 | 结论 | 一句话依据 |
| --- | --- | --- |
| 是否引入艾宾浩斯记忆曲线？ | **否。** 当前是「SM-2 风格确定性间隔阶梯 + 4 档自评 + 分模式置信度」，不是艾宾浩斯固定复习节点，也不是完整 SM-2 / Anki / FSRS | 全仓检索「艾宾浩斯 / Ebbinghaus」零命中；`app/services/srs.py:308` 自述 `SM-2 style deterministic update`；候选间隔 `[1,3,7,14,30]` 见 `app/services/srs.py:46` |
| 今天点了「认识」，之后发现不认识能重新加入吗？ | **能，但不能「即时反悔」。** 现有 3 条路径都要求等下次到期、或手动改单词本状态且仅对 `mastered` 生效；「点完马上重来」做不到 | `app/routers/wordbook.py:164` 仅 `st.learning_state == "mastered"` 才把 `next_due_at` 置为 now；`app/services/srs.py:735-747` 会话内已答词幂等锁定；前端无「反悔/重新加入」按钮（`web/assets/js/pages-review.js:10-15,286-288`） |

**产品判断**：当前最该补的不是「换艾宾浩斯算法」，而是**「用户主动回炉/反悔」闭环 + 复习口径纠偏**。算法层面先把文案与实现对齐（禁止宣称艾宾浩斯），等内测积累真实答题数据后再评估算法升级。

---

## 1. 当前 SRS 与「艾宾浩斯遗忘曲线」的关系

### 1.1 现在到底用了什么算法

`app/services/srs.py` 是核心调度模块（文件头注释 `app/services/srs.py:1-11` 明确写了 `deterministic schedule (no ML)`）：

| 机制 | 实现 | 文件:行号 |
| --- | --- | --- |
| 三种练习模式 | `text` 看文字 / `audio` 看语音 / `sentence` 看句子 | `app/services/srs.py:32-38` |
| 四档自评 | `again` 忘记了 / `hard` 有点熟 / `good` 记住了 / `easy` 太简单，映射 quality 0..3 | `app/services/srs.py:39-42` |
| 成功间隔阶梯 | `GOOD_INTERVALS = [1, 3, 7, 14, 30]`（天）；`EASY_FACTOR = 1.25`、`HARD_FACTOR = 0.6`；`MASTERED_INTERVAL_DAYS = 60`；`EAST_FACTOR_MIN/MAX = 1.3 / 2.8` | `app/services/srs.py:44-51` |
| 默认偏好 | `daily_new_target=10`、`daily_review_limit=100`、`new_word_policy=review_first`、`reminder_time=20:00`、`timezone=Asia/Shanghai` | `app/services/srs.py:53-59` |
| good/easy 间隔计算 | `repetitions<=0` 或 `interval<=0` → 1 天；`repetitions>=5` → `round(prev_interval * max(ease,1.5))`；否则 `GOOD_INTERVALS[repetitions]`；easy 再 `*1.25` | `app/services/srs.py:277-289` |
| again（遗忘） | `ease -= 0.3`（下限 1.3）、`repetitions=0`、`lapses+1`、`interval_days=0`、`next_due_at = now + 10 分钟`、`learning_state=learning`、`overall_confidence -= 0.35`、当前模式置信度 `-0.4` | `app/services/srs.py:335-343` |
| hard | `interval = round(prev*0.6)`（首次 1 天）、`ease -= 0.15`（下限 1.3）、`reps+1`、`learning_state=learning`、置信度 `-0.08` | `app/services/srs.py:344-351` |
| good / easy | `next_due_at = now + interval`；`interval >= 60` 时 `learning_state=mastered`；置信度 `+0.12 / +0.20`，easy 的 `ease += 0.15`（上限 2.8） | `app/services/srs.py:352-366` |
| 分模式状态 | 每次评分只更新当前 `mode` 的 `mode_confidence` 与 `mode_due`，其他模式保留原值 | `app/services/srs.py:374-378`、`app/models.py:358-361` |
| 每日计划 | `逾期 + 今日到期 + 建议新词`；按 `next_due_at`、 `-lapses`、`overall_confidence` 排序；`due_ids` 受 `daily_review_limit` 截断；新词量按积压比例自动缩减 | `app/services/srs.py:418-510` |
| 单词本镜像 | `learning_state` 同步 `entry.status`，`overall_confidence*100` 同步 `entry.mastery` | `app/services/srs.py:398-404` |

**关键证据**：全仓检索 `艾宾浩斯 / Ebbinghaus` **零命中**；唯一与算法谱系相关的表述是 `app/services/srs.py:308` 的 `SM-2 style deterministic update` 与 `README.md:105` 的「单词背诵（参考扇贝）」。产品文档也未承诺艾宾浩斯：`docs-hub/01-产品与设计/LINGUA-Notion产品设计对齐与差距清单.md:16` 仅写「SRS 间隔复习」，`docs-hub/01-产品与设计/LINGUA-产品需求与迭代优先级清单.md:29` 写「SRS 复习（daily-plan/sessions/attempts/schedule/stats）」。

### 1.2 与艾宾浩斯 / SM-2 / Anki / 主流背单词 App 的差异

| 对照对象 | 核心机制 | LINGUA 现状与差异 |
| --- | --- | --- |
| 艾宾浩斯遗忘曲线 | 以指数/幂律遗忘函数描述记忆保持率随时间衰减，按固定复习节点（如 20 分钟、1 小时、9 小时、1/2/4/7/15/30 天）在遗忘临界点前复习 | **未实现**：无遗忘函数、无保持率估算、无固定节点表；最短间隔除 again 的 10 分钟外为 1 天（`app/services/srs.py:46,280,340`） |
| 经典 SM-2 | 质量 0–5；EF 动态主导后续间隔（I₁=1、I₂=6、Iₙ=Iₙ₋₁×EF），失败重置 repetitions 并降 EF | **仅风格相近**：本项目 `EF` 仅对 `easy` 和 `repetitions>=5` 生效，前 5 次成功完全走固定阶梯 `[1,3,7,14,30]`（`app/services/srs.py:277-289`）；hard 走 `prev*0.6` 而非 SM-2 的 `prev*EF` 低质量处理；EF 调整幅度写死 `-0.3 / -0.15 / +0.15`（`app/services/srs.py:336,346,360`），非 SM-2 公式 |
| Anki | SM-2 变体或可选 FSRS；学习步骤（如 1m/10m）、重学步骤、按卡片/笔记类型、悬挂/暂停、客观答题统计与遗忘曲线拟合 | **简化版**：无 relearning steps（again 写死 10 分钟且不重插当前队列，见 §2.1）、无卡片模板/悬挂、无 FSRS；`correctness` 字段仅在模型预留（`app/models.py:384`），`apply_review` 未写入（`app/services/srs.py:381-395`）；评分纯自评 |
| 墨墨背单词 | 基于艾宾浩斯并叠加用户记忆反馈，预测「记忆保持率 / 遗忘临界点」，动态排程并可视化曲线 | LINGUA 无保持率、无遗忘风险预测、无「为什么排在这天」的解释；仅有 7 天复习量与未来 7 天到期柱状图（`web/assets/js/pages-review.js:123-152`） |
| 不背单词 | 真实语境例句 + 自评 + 间隔复习，强调「在语境中记」 | LINGUA 有视频原句语境（`app/services/srs.py:34-38`、`web/assets/js/pages-journey.js:49-56`），这是差异化优势，但复习页不展示原句上下文（`web/assets/js/pages-review.js:244-285` 仅 sentence 模式显示原句） |
| 扇贝单词 | 官方口径「AI 动态记忆曲线 / 精简单词智能系统」、词文串学（见 `docs-hub/00-总览/竞品分析/LINGUA-竞品分析-2026-12-31.md:28,95,313`） | LINGUA 的产品定位是「视频精听训练工具」而非背词 App（`docs-hub/01-产品与设计/LINGUA-产品需求与迭代优先级清单.md:12`），不应在对外文案上正面宣称「艾宾浩斯/AI 记忆曲线」 |

**对外口径建议**：可以表述为「**间隔重复复习（SM-2 风格）+ 带视频原句语境**」，**不得**表述为「引入艾宾浩斯遗忘曲线 / AI 动态记忆曲线」。另需注意竞品分析已指出当前核心矛盾是「SRS 到期为 0、复习建好了但没被用」（`docs-hub/00-总览/竞品分析/LINGUA-竞品分析-2026-12-31.md:224`、`docs-hub/01-产品与设计/LINGUA-产品需求与迭代优先级清单.md:14,128`）。

---

## 2. 「今天点了认识，之后发现不认识能否重新加入」逐条核查

### 2.0 先厘清「认识」的两个入口

1. **精听旅程词汇热身（旧文案称「认识 / 不认识」）**：`README.md:105`、`web/assets/js/pages-journey.js:1069-1070` 保留旧文案；**实际代码已改为双维判定**「听懂了 / 没听清」+「看懂了 / 没看懂」（`web/assets/js/pages-journey.js:412-497`、`app/services/journey.py:1085-1125`）。点「听懂了 + 看懂了」只通过本轮、不写 SRS；但**课程完成时** `_auto_enroll_lesson_words` 会把本课练习词全量加入单词本（`app/services/journey.py:780-798`），从而创建 `ReviewState(learning_state='new', next_due_at=now, interval_days=0)`（`app/services/srs.py:182-188`、`app/models.py:349-352`）——即当天也会成为「建议新词」。
2. **今日复习 SRS 会话「记住了 / 太简单」**：`web/assets/js/pages-review.js:10-15,307-337` → `app/routers/review.py:169-229` → `app/services/srs.py:352-366`，间隔进入 `[1,3,7,14,30]` 阶梯（easy 再 `*1.25`），若 `>=60` 天则 `learning_state=mastered` 且镜像 `entry.status="mastered"`（`app/services/srs.py:399-404`）。

### 2.1 当前所有可行路径（逐条）

| # | 路径 | 具体操作与代码依据 | 效果 | 限制 / 盲区 |
| --- | --- | --- | --- | --- |
| 1 | **复习会话中再次遇到该词时点「忘记了」(again)** | `web/assets/js/pages-review.js:286-288,307-337` → `app/routers/review.py:169-229` → `app/services/srs.py:335-343` | `reps=0`、`lapses+1`、`ease-0.3`、`interval_days=0`、`next_due_at=now+10min`、`learning_state=learning`、镜像 `entry.status=learning` | ① **必须等下次到期**（1/3/7/14/30/60 天后）才能再遇到；② 同一会话已答词幂等锁定，不能当场改分（`app/services/srs.py:735-747`）；③ UI 文案「稍后再来一次」「已加入稍后重来」（`pages-review.js:11,330`）**与实现不符**：`again` 只把 `next_due_at` 推到 10 分钟后，**不会把该词插回当前会话 queue**（队列是 `create_session` 时的快照，`app/services/srs.py:623-639,716-793`），本轮不会出现，需刷新/新开会话才会拉到；④ 不改 `mode_due` 中其他模式的时间，跨模式口径不一 |
| 2 | **单词本卡片状态切回「新加入」或「学习中」** | `web/assets/js/pages-wordbook.js:198-200,323-339` → `PATCH /wordbook/{id}`（`app/routers/wordbook.py:138-167`） | 仅当 `st.learning_state == "mastered"` 时：`st.learning_state="learning"`、`st.next_due_at=now_utc()`（**立即到期**，`wordbook.py:164-166`）；`entry.status` / `mastery` 同步更新 | ① **条件极窄**：只认 `mastered`；若刚点「记住了」但 `interval=1/3/7/14/30` 天，`learning_state` 是 `reviewing`，改状态**不会重置 `next_due_at` / `interval_days` / `repetitions` / `ease` / `mode_due`**（`wordbook.py:160-166`），今日计划不会出现该词；② 不重置历史进度（`reps`/`ease`/`lapses` 残留），不是真正的「重新加入」；③ 切到「已掌握」反而人为把 `next_due_at` 设为 60 天后且 `mastery=100`（`wordbook.py:152-153,161-163`），绕过 SRS 阶梯；④ **移动端 uni-app 单词本页只有状态显示、无切换入口**（`mobile-uniapp/src/pages/wordbook/wordbook.vue:7,38,100-101`） |
| 3 | **单条快速复习 `POST /review/attempts` 传 `rating=again`** | `app/services/srs.py:814-836`、`app/routers/review.py:238-255` | 可绕过会话对任意词条立即评 `again`，效果等同路径 1 | **前端无任何 UI 调用**（仅 `tests/test_srs_review.py:153` 使用）；用户无法自行触发；同样只是 10 分钟后到期，非即时重练 |
| 4 | **删除词条后重新加入单词本** | `app/routers/wordbook.py:185-199` 删除时显式清 `ReviewState` 与 `ReviewAttempt`；`app/services/wordbook_service.py:122-230` 重加时创建全新条目与 `ReviewState(new)` | 彻底清空 SRS 进度，回到新词 | 语义过重：会**一并删除用户发音录音**（`wordbook.py:198`、`pages-wordbook.js:347`），且丢失全部学习历史；不适合作为「反悔」 |
| 5 | **再次点击「加入单词本」** | `app/services/wordbook_service.py:202-217`、`app/routers/wordbook.py:104-135` 按 `(user_id, lemma_key, item_type)` 复用已有条目 | 仅补齐缺失的 IPA/释义等元数据，返回 `existing=1` | **does not reset SRS**：不改状态、不改 `next_due_at`，完全做不到「重新加入复习」 |

### 2.2 明确做不到的场景

| 场景 | 为什么做不到 | 依据 |
| --- | --- | --- |
| S1 今天复习点了「记住了/太简单」，几分钟后反悔，想**立刻**再练一次 | 无反悔按钮；会话内已答词幂等锁定；`again` 不重插当前队列；快速复习无 UI | `pages-review.js:10-15,286-288,307-337`；`srs.py:735-747,623-639,340` |
| S2 今天点「记住了」（`reviewing` 态，1/3/7/14/30 天后到期），在单词本切「新加入」想立刻重来 | `PATCH /wordbook/{id}` 仅对 `st.learning_state == "mastered"` 重置 `next_due_at` | `app/routers/wordbook.py:164-166` |
| S3 想把「已掌握」词彻底清空复习进度（reps/ease/lapses/attempts）回到全新学习 | 状态回退只改 `learning_state` 与 `next_due_at`，保留统计；只有删除词条能清 | `wordbook.py:160-167,185-199`；`app/models.py:349-357` |
| S4 想在当前复习会话里**临时插队/回炉**某个词，或只回炉「看语音」这一个模式 | 会话队列创建时固定；`mode_due` 虽独立存储但 `daily-plan` 只按总 `next_due_at` 取到期 | `srs.py:623-639,376-378,441-452` |
| S5 手机端（uni-app H5）通过单词本改状态回炉 | H5 单词本页无状态切换交互 | `mobile-uniapp/src/pages/wordbook/wordbook.vue:7,38,100-101` |
| S6 精听词汇热身里刚点「听懂了+看懂了」，想就地反悔 | 本轮不再出现，只能等课程完成自动入本后走 SRS/单词本 | `pages-journey.js:1069-1070`；`app/services/journey.py:1085-1125,780-798` |

---

## 3. 功能差距清单（P0 / P1 / P2）

> 分级原则：**P0 = 直接回答用户本次提问 / 内测前口径必须正确**；**P1 = 内测后 2 周内补齐留存闭环**；**P2 = 有真实数据或明确需求后再排**。
> 版本归属参考《LINGUA-版本规划.md》（`docs-hub/00-总览/LINGUA-版本规划.md:23-25,33-42`）：v0.2 主线为内容与阅读闭环 + 性能 Phase 1，v0.3 为增长与优化；种子用户 P0 反馈可「插队」进 v0.2 前置（`LINGUA-版本规划.md:132`）。

### 3.1 记忆算法与调度

| 编号 | 优先级 | 用户场景 | 现状 | 目标 | 建议方案 | 涉及文件 | 预估工作量 | 进版建议 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | **P0** | 用户问「是否引入了艾宾浩斯曲线」 | 实为 SM-2 风格固定阶梯，全仓无艾宾浩斯实现；但产品文档/口播易被误读 | 对外文案与实现一致，不虚假宣称 | 复习页/帮助与 README 明确「间隔重复（SM-2 风格），非艾宾浩斯固定节点」；同步修订需求清单表述 | `web/assets/js/pages-review.js`、`README.md:105`、`docs-hub/01-产品与设计/LINGUA-产品需求与迭代优先级清单.md:29` | 0.5 人日 | **v0.2 前置** |
| A2 | **P0** | 复习点「忘记了」，期望「稍后再来一次」 | `srs.py:340` 设 10 分钟后到期，却不插入当前会话队列；UI 提示「已加入稍后重来」误导 | 提示与行为一致 | 轻方案：改文案为「10 分钟后会出现在今日复习」，并让 `daily-plan` 刷新可见；重方案：会话内追加 relearning 队尾（需处理 `answer_session` 幂等与 `serialize_session` 的 total/remaining） | `app/services/srs.py:335-343,623-639,667-793`、`web/assets/js/pages-review.js:11,330` | 0.5（轻）/ 2（重）人日 | **v0.2 前置（轻）**；重方案 v0.3 |
| A3 | P1 | 用户想知道「为什么这个词 3 天后才出现」 | 无间隔解释、无记忆保持率/遗忘风险 | 给出下次复习时间的理由与保留率估计 | 先做轻量解释卡（基于 `interval_days`/`ease_factor`/`lapses` 与最近一次评分），不做算法改造 | `app/services/srs.py:224-243,858-892`、`app/routers/review.py:42-66`、`web/assets/js/pages-review.js` | 3–5 人日 | v0.3 |
| A4 | P2 | 用户希望曲线「越用越准」 | 确定性、无 ML（`srs.py:9`）；真实 `review_attempts` 仅 2 条（`产品需求与迭代优先级清单.md:128`） | 基于真实遗忘数据自适应 | 积累 ≥2 周内测数据后评估 FSRS / 记忆参数化，需独立方案评审 | `app/services/srs.py`、`app/models.py:331-391` | 10+ 人日 | v0.3 之后（**暂不做**） |

### 3.2 用户主动干预 / 回炉

| 编号 | 优先级 | 用户场景 | 现状 | 目标 | 建议方案 | 涉及文件 | 预估工作量 | 进版建议 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | **P0** | 「今天点了认识，之后发现还不认识，能否重新加入？」 | 无反悔/回炉入口；现有路径均不满足即时重来（详见 §2） | 一键立即回到今日复习队列，状态、计划、统计一致 | 新增 `POST /review/entries/{id}/reset`（或扩展 `PATCH /wordbook/{id}` 增加 `reset_srs` 参数）：`reps=0`、`interval_days=0`、`next_due_at=now`、`learning_state=learning`、`lapses+1`、写一条 `ReviewAttempt(rating='again', quality=0)` 留痕；可选把该词追加到当前 active session 队尾；前端在评分后撤销条、复习完成页、单词本卡片、今日复习页「临时加练」提供入口 | `app/services/srs.py:292-406,716-793`、`app/routers/review.py`、`app/routers/wordbook.py:138-167`、`app/schemas.py:64-66,146-151`、`web/assets/js/pages-review.js`、`web/assets/js/pages-wordbook.js`、`mobile-uniapp/src/pages/wordbook/wordbook.vue` | 2–3 人日 | **v0.2 前置/首批** |
| U2 | **P1** | 在单词本把「学习中/巩固中」词切回「新加入」期望立刻重学 | 仅 `mastered` 重置 `next_due_at`（`wordbook.py:164`），其他态静默无效 | 状态切换与 SRS 排程一致，且区分「改标签」与「重置进度」 | 明确两种语义：切状态只改展示镜像；「重新加入复习」走 U1 的 reset 接口并二次确认；移动端同步补按钮 | `app/routers/wordbook.py:138-167`、`web/assets/js/pages-wordbook.js:323-339`、`mobile-uniapp/src/pages/wordbook/wordbook.vue` | 1 人日 | **v0.2** |
| U3 | P2 | 刚点错「记住了」，想撤销上一条评分 | 会话内已答词幂等锁定（`srs.py:735-747`） | 会话未结束前可撤销最近一次评分 | 以补记 `correction` 事件做软撤销（保留审计），不硬删 `ReviewAttempt` | `app/services/srs.py:716-793`、`app/models.py:368-389`、`web/assets/js/pages-review.js:307-337` | 2–3 人日 | v0.3（**暂不做**，复杂度与审计风险高） |
| U4 | P2 | 只想回炉「看语音」模式，其他模式维持原间隔 | `mode_due` 已存（`srs.py:376-378`）但 `daily-plan` 不消费（`srs.py:441-452`） | 模式级回炉与到期 | 扩大 `daily-plan` 消费 `mode_due`，需重定义「到期」口径 | `app/services/srs.py:418-510,839-855` | 3–4 人日 | v0.3 |

### 3.3 计划与预览口径

| 编号 | 优先级 | 用户场景 | 现状 | 目标 | 建议方案 | 涉及文件 | 预估工作量 | 进版建议 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | **P0** | 今日到期 25 个，首页「到期复习」显示 25，但 `due_preview` 只有 10 个且无说明 | `_due_preview(limit=10)` 硬截断（`app/routers/review.py:69-75`），前端未提示还有更多 | 预览与总数口径一致 | 返回 `preview_total` / `has_more` 或支持 `limit` 参数，前端显示「还有 N 个」；不额外拉全量数据以保性能 | `app/routers/review.py:42-75`、`web/assets/js/pages-review.js:60-121` | 0.5–1 人日 | **v0.2 前置** |
| P2 | **P1** | 按钮写「开始复习（due_total + recommended_new_count 个词）」，但实际入队数不同 | `pages-review.js:118` 直接相加，未考虑 `review_limit` 截断（`srs.py:477`）与 `SESSION_MAX=500`（`srs.py:641`） | 按钮数字 = 实际将进入队列的词数；统计卡注明「到期总数」 | 由 `_compute_daily_plan` 返回 `planned_total = len(due_ids)+len(new_ids)`，前端统一使用；与既有 **EXP-03**（`LINGUA-版本规划.md:39`）合并 | `app/services/srs.py:473-510,639-641`、`web/assets/js/pages-review.js:90-95,118` | 1 人日 | **v0.2**（并入 EXP-03） |
| P3 | P1 | 看到「过期 30」但今天只排 100 个，误解为丢词 | `due_total` / `overdue_count` 统计全量 `due_items`（`srs.py:446-449,478-479`），`due_ids` 受 `daily_review_limit` 截断（`srs.py:477`） | 区分「今日计划」与「积压待办」 | 页面展示「今日计划 X / 另有积压 Y」，并解释「不会丢失，顺延到后续日期」；保持 `srs.py:563-584` 的 `today_total` 口径 | `app/services/srs.py:438-509,563-584`、`app/routers/review.py:42-66`、`web/assets/js/pages-review.js:154-173` | 1 人日 | v0.2 / v0.3 |
| P4 | P2 | 每日提醒与跨天刷新 | `reminder_time` 仅存偏好（`srs.py:57`），无推送；时区与 0 点刷新已支持（`srs.py:83-92,526-527`） | 到点提醒复习 | 站内红点 + 邮件/周报，不做 App push（见竞品分析 `LINGUA-竞品分析-2026-12-31.md:265`） | `app/services/srs.py`、`app/services/events.py`、`web/assets/js` | 2–3 人日 | v0.3（随 #26） |

### 3.4 数据可观测

| 编号 | 优先级 | 用户场景 | 现状 | 目标 | 建议方案 | 涉及文件 | 预估工作量 | 进版建议 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| O1 | **P1** | 产品/运营要看「认识→不认识」回炉频次与易忘词 | 仅 `review_attempt` 事件含 `rating`（`app/routers/review.py:214-226`）；`review_stats` 只给 `attempts_total` / `accuracy_recent` / `weekly` / 状态分布（`srs.py:858-892`）；无回炉事件与 `lapses` 趋势 | 可观测遗忘与回炉行为 | U1 落地时同步埋点 `review_reset`（reason=`regret`/`manual`），`review_stats` 增 `lapses_total`、`reset_count`、易忘词 Top；测试账号按 `*@example.com` 排除 | `app/services/events.py`、`app/services/srs.py:858-892`、`app/routers/review.py:214-226`、`web/assets/js/pages-review.js:123-152` | 2 人日 | **v0.2（随 U1 的埋点部分）**；看板 v0.3 |
| O2 | **P1** | 用户把「正确率 90%」理解为真实记忆水平 | `accuracy_recent = good+easy / total`（`srs.py:874-876`），实为主观自评通过率；`correctness` 字段预留未填（`app/models.py:384`、`srs.py:381-395`） | 指标命名准确 | 前端文案改为「自评记住率」，并将 `accuracy_recent` 注释标明口径；不为客观题提前造统计 | `app/services/srs.py:858-892`、`web/assets/js/pages-review.js:139` | 0.5 人日 | **v0.2 前置** |
| O3 | P2 | 评估复习算法是否真的有效 | 无保持率/长期留存报表，真实样本极少 | 记忆保持率与复习完成率看板 | 积累 ≥2 周内测数据后再做，不先建复杂后台 | `app/services/srs.py`、`docs-hub` | 3–5 人日 | v0.3 |

---

## 4. 产品结论与建议优先级

### 4.1 该做（按执行顺序）

1. **v0.2 前置（P0，合计约 2–3 人日，直接回答用户本次提问）**：
   - **U1 认识后反悔/立即回炉**：这是用户真实痛点，且与「让复习闭环真的发生」（`PM-P0-3`、`LINGUA-产品需求与迭代优先级清单.md:89`）同向，属于低成本高体感。
   - **A1 文案纠偏 + O2 指标纠偏 + A2 轻方案**：不宣称艾宾浩斯、不把自评通过率叫「正确率」、修正「已加入稍后重来」的误导文案。
   - **P1 `due_preview` 口径**：避免首页「到期 25、预览只有 10」的解释成本。
2. **v0.2 首批（P1，约 2 人日）**：**U2 状态镜像语义修正**（与 U1 共用回炉能力）、**P2 合并 EXP-03 口径统一**、**O1 回炉埋点**（随 U1 一起做，避免事后补数据）。
3. **v0.3（P1/P2）**：A3 间隔解释卡、P3 积压口径、P4 提醒、U3 会话内软撤销、U4 模式级回炉、O3 效果报表。

### 4.2 不做（及理由）

| 不做项 | 理由 |
| --- | --- |
| **把算法改成「艾宾浩斯固定节点」** | ① 现有 `[1,3,7,14,30]` 阶梯与艾宾浩斯节点并不冲突到必须重写；② 艾宾浩斯固定节点是 19 世纪群体实验曲线，对个体词/个体的解释力弱于按表现自适应的间隔重复；③ 用户真实诉求是「我反悔了怎么办」，不是「曲线叫什么名字」；④ 改算法会牵动全部 `ReviewState` 存量数据与测试，风险/收益不成正比。**用口径澄清替代算法改造。** |
| **上 FSRS / 机器学习自适应（A4）** | `srs.py:9` 明确 `no ML`；库内真实 `review_attempts` 仅 2 条（`产品需求与迭代优先级清单.md:128`），无训练/标定数据；且 v0.1 刚 GO，不应在种子用户验证前动核心调度。 |
| **会话内撤销评分（U3，v0.3 前不做）** | 会破坏 `answer_session` 幂等与 `Idempotency-Key` 语义（`review.py:177-201`、`srs.py:735-747`），且需处理 `ReviewAttempt` 审计与 `DailyPlan` 快照回滚，复杂度远高于「重新加入复习」。先用 U1 覆盖 90% 场景。 |
| **模式级回炉（U4，v0.3 前不做）** | 需重定义「到期」口径，牵动 `daily-plan` 与 `schedule_view`；当前用户还没有把 text/audio/sentence 当独立卡片使用的证据。 |
| **记忆曲线可视化 / 复杂复习后台（A3/O3，v0.3 前不做）** | 「建好了但没被用」是当前第一矛盾（`竞品分析-2026-12-31.md:224`），先让复习发生，再谈可视化与效果评估。 |

### 4.3 推荐交互口径：「认识后反悔 / 重新加入」（供 UX 与开发参考）

**设计原则**：允许反悔、不惩罚、即时生效、可解释、可追溯；不要求用户删除词条或录音。

| 入口 | 触发与文案 | 行为 | 边界 |
| --- | --- | --- | --- |
| ① 复习评分后撤销条（主入口） | 点「记住了 / 太简单」后，在原评分按钮区域出现 5–8 秒可点提示：**「标错了？还不认识，重新加入」**（不再用「已加入稍后重来」） | 调 `POST /review/entries/{id}/reset`（`reason=regret`）；`next_due_at=now`、`learning_state=learning`、`repetitions=0`、`interval_days=0`、`lapses+1`、`ease` 不升不降（或 `-0.1`，下限 1.3）；写 `ReviewAttempt(rating='again', quality=0)` 留痕；若当前 session 仍 active，把该词追加队尾，Toast「已重新加入本轮」；若 session 已结束，Toast「已加入今日复习」 | 只对当前这次评分生效；同词当天可重复回炉但记录次数，不设硬拦截 |
| ② 复习完成页「重来」 | 完成页统计下方提供「哪些词还不熟？点词重新加入」，列出本轮 `good/easy` 词 | 同 ①，但不插队到已结束会话，而是刷新今日计划 | 完成后不重开旧 session，避免污染 `session.stats` |
| ③ 单词本卡片 / 词卡 | 状态条旁新增按钮 **「重新加入复习」**（对 `learning/reviewing/mastered` 显示；`new` 显示「立即开始复习」） | 二次确认文案：「会立刻回到今日复习队列，并重置这个词的间隔进度（遗忘次数 +1），但保留录音和历史记录。继续？」→ 同 ① | 与「移出单词本」明确分离；移动端 H5 同步提供 |
| ④ 今日复习页「临时加练」 | 「今日目标」卡片增加搜索框 +「加入今日复习」，覆盖「今天在精听里点过认识」等非 SRS 场景 | 按词条搜索一键调用 reset（已在单词本）或加入单词本并置为 `next_due_at=now` | 受 `daily_review_limit` 影响的口径需同步说明：回炉词视为「额外加练」，不挤掉原有到期词 |

**统一状态与文案口径**：
- 回炉成功后，单词本 `status=learning` / `review.learning_state=learning` / `review.next_due_at <= now` / `review.is_due=true`；`GET /review/daily-plan` 的 `due_total`（或 `today_total`）能反映该词。
- 所有相关页面（首页 Hero / 侧栏 / 底栏 / 复习页）统一使用 `today_total`（`app/services/srs.py:563-584`、`LINGUA-版本规划.md:104,153`），为 0 时不显示数字。
- **验收标准**：从点「记住了」到再次看到该词 ≤2 次点击；回炉在 1 秒内生效；`pytest` 覆盖「reviewing 态回炉」「mastered 态回炉」「回炉后日计划包含该词」「回炉写审计 attempt」「重复回炉幂等/留痕」5 个用例。

---

## 5. 依据索引

- `app/services/srs.py:1-11,32-63,182-243,277-406,418-584,623-793,814-892`
- `app/routers/review.py:42-87,169-255,279-281`
- `app/routers/wordbook.py:37-101,104-135,138-167,185-199`
- `app/models.py:191-226,331-430`
- `app/schemas.py:64-66,124-151`
- `app/services/wordbook_service.py:122-230`
- `app/services/journey.py:780-835,1085-1125`
- `web/assets/js/pages-review.js:10-15,60-210,214-343`
- `web/assets/js/pages-wordbook.js:9,198-200,323-339`
- `web/assets/js/pages-journey.js:412-497,1000-1076`
- `mobile-uniapp/src/pages/wordbook/wordbook.vue:7,38,100-101`
- `tests/test_srs_review.py:73-107,128-155,180-203`、`tests/test_review_loop_backend.py:1-9,131-188`
- `README.md:105`
- `docs-hub/01-产品与设计/LINGUA-Notion产品设计对齐与差距清单.md:16`、`LINGUA-产品需求与迭代优先级清单.md:12,14,29,89,128`
- `docs-hub/00-总览/LINGUA-版本规划.md:23-25,33-42,104,132,153`、`docs-hub/00-总览/竞品分析/LINGUA-竞品分析-2026-12-31.md:28,95,224,265,313`

> 交付说明：本文档由产品经理-05 提交老大猫头鹰审阅；索引重建与 git 提交由老大统一处理。
