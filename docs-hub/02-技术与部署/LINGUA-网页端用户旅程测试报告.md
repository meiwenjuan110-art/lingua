# LINGUA 网页端（桌面）端到端用户旅程测试报告

> 对应任务：Vikunja **#51「网页端端到端用户旅程功能测试」**｜执行角色：**测试开发-03**（档案 `a-15` 复用，不新建员工）
> 汇报对象：**老大猫头鹰**（`report_to=lead`）
> 日期：**2026-12-31**｜范围：**仅网页端（桌面）**，手机端由测试开发-04 负责
> 结论：**有条件 GO（Conditional GO）** — 核心学习闭环可用，存在 1 个 P1 功能异常与 2 个 P2 瑕疵，建议修复 P1 后发版

---

## 1. 测试环境与只读约束

| 项 | 值 |
| --- | --- |
| 被测系统 | 本地 `http://localhost:8010`；线上 `https://lingua.meiwenjuan.cn`（静态文件同源复核） |
| 工程根目录 | `C:\lingua-video`；文档库 `C:\lingua-video\docs-hub` |
| 浏览器 | **Chrome 159.0.8154.113**（`C:/Program Files/Google/Chrome/Application/chrome.exe`）、**Edge 159.0.4402.78**（`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`） |
| 视口 | 1920×1080、1440×900、1280×720、1024×768（均桌面 `mobile=false`） |
| CDP | 端口固定 **9343**（参考 `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\ux-cdp.mjs`）；独立 profile：`qa03/chrome-profile`、`qa03/edge-profile`，与其他三位并行员工隔离 |
| 测试账号 | `reader.qa.1798683151416@lingua.test` / `Qacq5k1hbm9`；`POST /api/v1/auth/login` 返回 `token`，前端存 `localStorage.lingua_token` |
| 证据目录 | `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\qa03\`（脚本、JSON 结果、截图） |

**只读边界**：未修改任何代码/CSS/HTML、未 git 提交、未改 `agents.json` / `ratings.json` / Vikunja、未直接写生产库、未创建课程/用户/管理员配置。仅使用专用 QA 账号通过正常 UI 完成登录、精听会话、单词本状态与复习目标（已恢复为 10）等账号自身学习数据验证，未触碰其他用户数据。测试结束已关闭 9343 浏览器进程。

---

## 2. 汇总（TL;DR）

| 指标 | 结果 |
| --- | --- |
| 用例总数 | **41** |
| 通过 / 失败 / 阻塞 | **38 / 3 / 0** |
| 通过率 | **92.7%**（38/41） |
| P0（阻塞） | **0** |
| P1（功能异常） | **1**（DEF-01 今日复习「退出复习」点击无响应） |
| P2（瑕疵） | **2**（DEF-02 单词本无结果空态错误；DEF-03 重复 `#modalRoot` DOM ID） |
| P3（观察项） | 1（线上 `/api/v1/journey/prefs` 偶发 502，重试 200，未复现） |
| 控制台 JS 异常 | 0 个未处理 JS exception；401 为无效 token 主动测试，Media `ERR_ABORTED` 为切页中止 Range 请求（媒体 `readyState=4`） |
| 4xx / 5xx | 主动触发的 401 ×1；线上偶发 502 ×1；无 404，无常驻 500 |
| 横向溢出 | 2 浏览器 × 4 视口 × 6 路由全部 `scrollWidth <= clientWidth` |
| Go / No-Go | **有条件 GO**：修复 DEF-01 后可转正式 GO；DEF-02/03 可并入下一批前端修复 |

---

## 3. 用例执行明细

### 3.1 桌面端端到端用户旅程（Chrome 159，1920×1080 主路径；关键路径同步在 Edge 159 复跑）

| 编号 | 用例 | 结果 | 关键实测 |
| --- | --- | --- | --- |
| TC-01 | 登录页渲染、空表单校验、邮箱密码登录 | 通过 | 空密码提示「请输入密码」；登录后 `localStorage.lingua_token` 写入、`#/home`、侧栏「阅读器QA」 |
| TC-02 | 首页 Hero / 统计 / 课程卡片 | 通过 | 91 节课程、12327 句、8611 词；首屏 3 张推荐卡 |
| TC-03 | 首页难度筛选与清除 | 通过 | 「进阶」→ 3 节；「基础」→ 21 节；还原 91 节 |
| TC-04 | 首页时长筛选 | 通过 | 「10 分钟以内」→ 8 节；还原正常 |
| TC-05 | 首页搜索与空结果/清除 | 通过 | 无匹配显示「没有匹配的课程」+「清除筛选」；搜「Hinton」命中 1 节 |
| TC-06 | 卡片进入视频详情与主视频加载 | 通过 | `#/video/v_demo_ai_risks`，`<video>` `readyState=4`、`duration=88.12s`，无媒体错误 |
| TC-07 | 详情字幕模式/硬字幕遮挡/语速/重听本句 | 通过 | 中英/仅英/仅中/关闭；遮挡条激活；0.75×/1.0×/1.25× 生效；重听本句从 0 起播 |
| TC-08 | 开始精听之旅与等级弹窗 | 通过 | 7 个等级可选，确认生成会话 `#/journey/j_de01ceb96141` |
| TC-09 | 听词认词：发音/口音/原句/查看单词/查看意思 | 通过 | 美音/英音切换；「听整句」「查看原句」「查看单词」「查看意思」均响应，原句展开正确 |
| TC-10 | 听词认词判断提交与自动入词本 | 通过 | 选「没听清+没看懂」自动提交，`humanity` 入单词本 |
| TC-11 | 精听之旅「保存并退出」与返回路径 | 通过 | 返回 `#/video/v_demo_ai_risks`，显示「继续精听 · 听词认词（10 词）」 |
| TC-12 | 跳过听词认词进入逐句精听 | 通过 | 确认弹窗后进入「逐句精听 第 1 / 17 句」 |
| TC-13 | 逐句精听音频切片加载与自动播放 | 通过 | `clips_audio/s001.m4a?access_token=...`，`readyState=4`、`duration=6.57s`、自动起播 |
| TC-14 | 逐句精听字幕遮挡/显示切换 | 通过 | `data-state` masked↔shown；显示后英文+中文+重点词可见；点遮挡盒也可显示 |
| TC-15 | 逐句精听语速 0.75×/1.0×/1.25× | 通过 | `audio.playbackRate` 依次 0.75/1/1.25，菜单 active 与 `lingua_sentence_rate` 同步 |
| TC-16 | 逐句精听播放/重播/暂停 | 通过 | 重播将 `currentTime` 归零并按当前速率播放；点音频卡暂停 |
| TC-17 | 逐句精听上一句/下一句 | 通过 | 第 1→2→1 句，`s001.m4a`↔`s002.m4a`；首句「上一句」`disabled` |
| TC-18 | 跳过逐句进入英文复述阶段 | 通过 | 显示「STEP 03 · 英文复述」、录音/键盘输入/跳过入口 |
| TC-19 | 跳过复述至完成页与返回路径 | 通过 | 奖章完成页；返回视频库/打开单词本/挑战其他等级链接齐备 |
| TC-20 | 今日复习首页空态与有任务态 | 通过 | 空态（`due=0,new=0`）按钮禁用「今日暂无待复习」；有任务态「开始复习（10 个词）」 |
| TC-21 | 今日复习开始/显示答案/评分/退出 | **失败** | 开始、显示答案、评分（1/10）均正常；**「退出复习」点击无响应** → DEF-01 |
| TC-22 | 单词本状态切换（新加入/学习中/已掌握） | 通过 | 三种状态切换后按钮 active 与后端 `status` 一致；测后恢复「新加入」 |
| TC-23 | 单词本查词卡与关键词搜索 | 通过 | 点击词打开 `/words/quick` 词卡（释义/音标/例句/发音），Esc 可关闭；搜 `humanity` 命中 1 条 |
| TC-24 | 单词本空筛选态与清空筛选 | **失败** | 搜索无结果误显示「单词本还是空的」，无「清空筛选」→ DEF-02 |
| TC-25 | 阅读器 `#/read` 列表与文章渲染 | 通过 | 2 篇内置文章；「开始阅读」进入正文，辅助程度/语言优先级切换可见，无溢出 |
| TC-26 | 设置/个人中心 `#/account` | 通过 | 昵称「阅读器QA」、邮箱、修改密码区、退出登录按钮均渲染 |
| TC-27 | 退出登录 | 通过 | token 清空、`#/login`、侧栏「未登录」 |
| TC-28 | 登录态失效处理 | 通过 | 写入无效 token 硬刷新 → `GET /auth/me` 401 → 清 token 并显示登录页 |
| TC-29 | 浏览器后退返回路径 | 通过 | 阅读器文章→后退正确回到 `#/read` 列表与标题 |
| TC-30 | 无效精听会话错误页 | 通过 | 「无法进入精听之旅 / 学习记录不存在或已失效」+ 返回视频库 + 重试 |

### 3.2 视口矩阵与双浏览器关键路径

| 编号 | 浏览器 / 视口 | 结果 | 覆盖 |
| --- | --- | --- | --- |
| TC-31 | Chrome 159 · 1920×1080 | 通过 | 全 6 路由 + 筛选/搜索 + 全旅程 |
| TC-32 | Chrome 159 · 1440×900 | 通过 | 全 6 路由 + 筛选/搜索，无横向溢出 |
| TC-33 | Chrome 159 · 1280×720 | 通过 | 全 6 路由 + 筛选/搜索，无横向溢出 |
| TC-34 | Chrome 159 · 1024×768 | 通过 | 全 6 路由 + 筛选/搜索，无横向溢出 |
| TC-35 | Edge 159 · 1920×1080 | 通过 | 登录→首页→筛选/搜索→详情媒体/倍速→复习/词本/阅读/账号→退出 |
| TC-36 | Edge 159 · 1440×900 | 通过 | 全 6 路由 + 筛选/搜索，无横向溢出 |
| TC-37 | Edge 159 · 1280×720 | 通过 | 全 6 路由 + 筛选/搜索，无横向溢出 |
| TC-38 | Edge 159 · 1024×768 | 通过 | 全 6 路由 + 筛选/搜索，无横向溢出，视频 `readyState=4` |

### 3.3 专项巡检

| 编号 | 专项 | 结果 | 实测 |
| --- | --- | --- | --- |
| TC-39 | DOM 结构与弹窗状态一致性 | **失败** | 打开任意词卡后 `#modalRoot` 出现 2 个（一空一实）→ DEF-03；Chrome/Edge 均复现 |
| TC-40 | 线上同源静态与关键路径 | 通过 | 登录→首页 3 卡→视频详情 `readyState=4`，无 JS 错误；期间 `/api/v1/journey/prefs` 偶发 502 一次，重试 200（P3 观察） |
| TC-41 | 控制台 JS 错误 / 404/500 / 媒体加载 | 通过 | 0 未处理 JS 异常、0 个 404、0 个常驻 500；主视频与音频切片均 `readyState=4`；媒体 `net::ERR_ABORTED` 均为切页中止 Range 请求 |

---

## 4. 缺陷清单

### DEF-01｜P1 功能异常｜今日复习「退出复习」点击无响应

- **复现步骤**：① 登录 QA 账号 → `#/review`；② 点「开始复习（10 个词）」进入背单词会话；③ 点会话头部 `<a href="#/review">退出复习</a>`。
- **浏览器与视口**：Chrome 159（1920×1080）、Edge 159（1920×1080）；代码路径与数据无关，全视口可复现。
- **实际 vs 预期**：实际 `location.hash` 仍为 `#/review`、无 `hashchange`、页面继续停留在背单词会话且标题仍为「背单词 · LINGUA 精听工坊」，用户被"卡"在复习中；预期应返回「今日复习」首页（`h1=今日复习`、标题「今日复习 · LINGUA 精听工坊」）。
- **控制台 / API**：无 JS 错误、无异常状态码。
- **代码位置**：`web/assets/js/pages-review.js:189`（`startReview` 直接调用 `renderReviewSession(view, ctx, session.session_id)`，未改 `location.hash`）；`web/assets/js/pages-review.js:224`（退出链接 `href="#/review"` 与当前 hash 相同，点击不触发 `hashchange`）；参 `web/assets/js/pages-review.js:196` 同样问题。
- **修复建议**：开始/继续复习时改为 `ctx.navigate("#/review/" + session_id)`，由路由统一渲染会话；或给「退出复习」绑定点击事件，当 `location.hash === "#/review"` 时直接调用 `renderReview(view, ctx)` 并重置 `document.title`。

### DEF-02｜P2 瑕疵｜单词本搜索/筛选无结果时误显示「单词本还是空的」

- **复现步骤**：① `#/wordbook`（单词本已有 10 条）；② 在 `#wbSearch` 输入不存在关键词（如 `zzzz-无此词-qa`）；③ 等待服务端筛选返回。
- **浏览器与视口**：Chrome 159（1440×900，1920×1080）、Edge 159（1440×900）。
- **实际 vs 预期**：实际显示「单词本还是空的 / 去挑一节精听课」，且无「清空筛选」按钮，用户误以为词本被清空且无法一键还原；预期显示「没有符合条件的词」+「清空筛选」按钮。
- **控制台 / API**：`GET /api/v1/wordbook?q=...` 200，无控制台错误。
- **代码位置**：`web/assets/js/pages-wordbook.js:122`（`loadFilteredFromServer` 将 `data.items` 覆盖为服务端筛选结果空数组）；`web/assets/js/pages-wordbook.js:131`（`renderGrid` 先判断 `!data.items.length` 走「空词本」分支）；`web/assets/js/pages-wordbook.js:140`（「没有符合条件的词」分支对服务端筛选结果不可达）。
- **修复建议**：区分「词本本身为空」与「筛选无结果」——保留初始 `data.counts?.total` 或在 `loadFilteredFromServer` 中带 `filtered=true` 标记，`renderGrid` 优先按 `filtered && !items.length` 渲染无结果态与「清空筛选」；清空筛选时重新 `loadFilteredFromServer()`。

### DEF-03｜P2 瑕疵｜重复 `#modalRoot` DOM ID 导致弹窗状态残留

- **复现步骤**：① 任意已登录页面；② 打开单词本词卡/等级选择/确认弹窗任一 modal；③ 检查 `#modalRoot` 节点数并关闭弹窗后重开课程页。
- **浏览器与视口**：Chrome 159、Edge 159（全视口一致）。
- **实际 vs 预期**：实际页面出现 2 个 `id="modalRoot"`（静态空节点 + 动态实节点，`innerHTML` 长度分别 0 / 6243）；`document.getElementById("modalRoot")` / `document.querySelector("#modalRoot #confirmLevelBtn")` 命中空节点；预期全局唯一 `#modalRoot`。后果：`ui.js:361-365` 与 `pages-video.js:1179-1181` 的 `MutationObserver` 监听空节点，导致 `confirmDialog` 经 Esc/遮罩取消时 Promise 不 resolve、`state.modalOpen` 关闭后不复位（`pages-video.js:136` 跳过恢复已保存词量偏好）、等级弹窗提交按钮加载态不显示。
- **控制台 / API**：无 JS 错误、无异常状态码。
- **代码位置**：`web/index.html:104`（静态 `<div id="modalRoot"></div>`）；`web/assets/js/ui.js:291-294`（未复用已有节点，直接 `createElement` + `appendChild`）；受影响调用点 `web/assets/js/ui.js:361`、`web/assets/js/pages-video.js:1179`、`web/assets/js/pages-video.js:1188`、`web/assets/js/pages-tutor.js:366`、`web/assets/js/pages-tutor.js:604`。
- **修复建议**：`ui.js:291` 改为 `modalRoot = document.getElementById("modalRoot") || document.createElement("div")`，仅在不存在时 append；或删除 `index.html:104` 静态节点统一由 `ui.js` 创建。

### P3 观察项（不计入 P0/P1/P2）

- 线上 `https://lingua.meiwenjuan.cn/api/v1/journey/prefs` 在详情页加载时出现 1 次 **502**（`text/html` 网关页，伴随 `log.error`），立即 curl 重试与页面重进均为 200，未复现；疑似网关瞬断，建议观察线上 nginx/反代日志。

---

## 5. Go / No-Go 与回归清单

**建议：有条件 GO。** 41 例通过 38 例（92.7%），P0=0，P1=1，P2=2。登录→首页→详情→精听四关→复习→单词本→阅读器→账号→退出的主链路在 Chrome/Edge × 4 视口均可走通，媒体与音频切片正常加载，无横向溢出、无 404/500 常驻错误、无未处理 JS 异常。唯一 P1 为复习会话「退出复习」无响应（用户可通过侧栏手动切走，但有明显卡滞感），建议修复 DEF-01 后转正式 GO；DEF-02、DEF-03 可排入下一批前端清理。

**修复后回归清单（按优先级）**：

1. **DEF-01**：`#/review` 开始复习 → 点「退出复习」→ 应回到今日复习首页且标题正确；再测 `resumeReview` 与评分后退出；Chrome/Edge 各 1 遍。
2. **DEF-02**：单词本有词时搜索命中/无匹配/状态筛选无匹配 → 无匹配显示「没有符合条件的词」+「清空筛选」且点击后恢复列表；真正 0 词时才显示「单词本还是空的」。
3. **DEF-03**：打开词卡、等级弹窗、确认弹窗后 `document.querySelectorAll("#modalRoot").length === 1`；Esc/遮罩取消确认弹窗后再次触发不再残留状态；课程页重进时 `state.modalOpen` 正确复位、已保存词量偏好生效。
4. **常规冒烟**：4 视口 × 2 浏览器首页筛选/搜索、详情媒体 `readyState=4`、逐句 0.75×/1.0×/1.25× 与字幕遮挡/显示、无效 token 401 回登录、线上 `/api/v1/journey/prefs` 200。

---

*报告完毕 · 测试开发-03（a-15）→ 老大猫头鹰（lead）｜未重建索引、未 git 提交，由老大统一处理。*

---

## 回归验证（#53/#54 修复后）

> 执行角色：**测试开发-03**（档案 `a-15` 复用）｜汇报对象：**老大猫头鹰**（`report_to=lead`）｜日期：**2026-12-31**
> 被测构建：工作树未提交的 #53（`styles.css`）/ #54（`app.js`、`pages-journey.js`、`pages-review.js`、`pages-wordbook.js`、`ui.js`）修复；本地 `http://localhost:8010` + 线上 `https://lingua.meiwenjuan.cn` 同源复核
> 环境：**Chrome 159.0.8154.113**、**Edge 159.0.4402.78** × **1920×1080 / 1440×900 / 1280×720 / 1024×768**；CDP 端口固定 **9352**，独立 profile `qa03/reg-chrome-profile`、`qa03/reg-edge-profile`；证据目录 `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\qa03\`（`reg-focused-*.json`、`reg-smoke-*.json`、`reg-edge-def01.json`、`reg-shots/`）

### 汇总与通过率

| 指标 | 结果 |
| --- | --- |
| 原有 41 例主路径冒烟 | **41 / 41 通过（100%）**；Chrome 159 与 Edge 159 均各自跑完 37 项（TC-31~TC-34 / TC-35~TC-38 按浏览器分摊 4 视口），双引擎合并覆盖全部 41 编号 + 8 组浏览器×视口 |
| 专项回归（DEF-01/02/03 + P0-01 + P1-01/02/03/04 + 4 视口矩阵） | **24 / 24 通过（100%）**（12 项 × 双浏览器；Edge 的 DEF-01 在补充构造复习任务后单独复验通过） |
| 合计回归用例 | **65 例，65 通过，0 失败，0 阻塞，通过率 100%** |
| 原 P0 / P1 / P2 缺陷 | **全部关闭**：P0-01、DEF-01（P1）、DEF-02（P2）、DEF-03（P2） |
| 新发现 P0/P1/P2 缺陷 | **0**；P3 观察项 2 项（见下） |
| 控制台 / 网络 | 0 未处理 JS exception、0 个 404、0 个常驻 500；主动触发 401 ×1；线上 `/api/v1/journey/prefs` 200（首轮 502 未复现）；媒体 `ERR_ABORTED` 为切页中止 Range 请求（`readyState=4`） |
| Go / No-Go | **正式 GO（Full GO）**，由首轮「有条件 GO」升级 |

### 原缺陷关闭情况

| 缺陷 | 状态 | 实测证据 |
| --- | --- | --- |
| **DEF-01（P1）** 今日复习「退出复习」无响应 | **已关闭** | Chrome / Edge 均验证两条路径：① `#resumeReview` 继续复习（进度 `1/3`、`1/10` 等）→ 点 `[data-exit-review]` → 返回 `h1=今日复习`、标题「今日复习 · LINGUA 精听工坊」；② `#startReview` → `#revealBtn` 显示答案 → `#rvRatings [data-rating="good"]` 评分 → 点「退出复习」→ 同样回到今日复习首页，无卡滞。修复点 `pages-review.js:298` 直接重渲染并重置标题 |
| **DEF-02（P2）** 单词本搜索无结果误显示空词本 | **已关闭** | Chrome / Edge 均有词（10 / 14 条）下搜索 `zzzz-无此词-qa` 与状态筛选 `mastered` 无匹配，均显示「没有匹配的单词 / 没有符合条件的词」+「清空筛选」，不再误报「单词本还是空的」；点「清空筛选」重拉全量恢复 10 / 14 条。修复点 `pages-wordbook.js:122,131,143` |
| **DEF-03（P2）** 重复 `#modalRoot` 与弹窗状态残留 | **已关闭** | Chrome / Edge 全视口 `document.querySelectorAll("#modalRoot").length === 1`；词卡、等级弹窗、确认弹窗均复用唯一根节点；词卡与确认弹窗经真实 CDP Esc 键及点遮罩取消后均关闭且不残留状态（仍停留在逐句阶段，可再次打开并正常确认进入英文复述）。修复点 `ui.js:287,302,345,365` |

### 基线 P0 / P1 修复回归

| 基线项 | 状态 | 实测证据 |
| --- | --- | --- |
| **P0-01** 窄桌面侧栏底部不可达 + 全站无效滚动 | **已关闭** | `1280×720`：`.side-user` bottom=702、`#sideLogoutBtn` bottom=697 ≤ 720；`1024×768`：bottom=750 / 745 ≤ 768；Chrome / Edge × 4 视口 × 6 路由全部常驻可见，侧栏自身 `scrollHeight == clientHeight`，短页（`#/account`、`#/read`）`scrollHeight == innerHeight`，无全站无效滚动 |
| **P1-01** 视频详情工具按钮 29px | **已关闭** | `.video-tools` / `.sentence-head-tools` 12 个按钮高度全部 **36px**；`.video-tools` 相邻按钮间距 4px，无重叠、无裁切，播放器下沿仍在首屏内 |
| **P1-02** `.cf-chip-main` 释义裁切 | **已关闭** | 视频详情 76 个 `.cf-chip-main` 在 4 视口 × 双浏览器全部 `scrollWidth == clientWidth`（如 165/165），易混词释义完整换行可读，页面无横向溢出 |
| **P1-03** 对比度未达 WCAG AA | **已关闭** | 实测计算：`.sstep-sub-toggle button:not(.active)` on `#f1f4ef` = **4.81:1**；`.nav-group-label` on 侧栏 `#fcfcf9` = **5.20:1**；`--muted-2 (#5f6f68)` on `--canvas (#f5f6f1)` = **4.88:1**，均 ≥4.5:1 |
| **P1-04** journey 阶段切换 `smooth` 冲突 | **已关闭** | `web/assets/js/pages-journey.js` 已无 `behavior:"smooth"`；全站仅余阅读器锚点 2 处与视频字幕跟随 1 处显式需求；`scrollY=224.8` 时跳过复述，完成页首帧 `scrollY=0`、后续帧保持 0（瞬时归零） |

### 新发现缺陷与观察项

- **新缺陷（P0/P1/P2）：0 项。** 主链路「登录→首页→详情→精听四关→复习→单词本→阅读器→账号→退出」在 Chrome/Edge × 4 视口无回归；2 浏览器 × 4 视口 × 6 路由零横向溢出；主视频与逐句音频切片均 `readyState=4`；线上同源静态与关键路径正常。
- **P3 观察项 1**：`.sentence-head-tools .tool-group` 因更高优先级规则 `styles.css:1125`（`gap:3px`）覆盖 `styles.css:2102`（`gap:4px`），「跟随字幕 / 跟随视频」相邻间距实测 3px，比基线建议的 4px 少 1px；无重叠、无裁切、高度达标，不构成缺陷，可择机统一。
- **P3 观察项 2**：切页/线上媒体 Range 请求偶发 `net::ERR_ABORTED`（本轮线上 1 次、Chrome 本地 1 次），均伴随媒体 `readyState=4`，与首轮结论一致，属良性中止；首轮线上 `/api/v1/journey/prefs` 502 本轮未复现（200）。

### Go / No-Go 建议

**正式 GO。** 首轮 1 个 P1 + 2 个 P2 全部关闭，基线 P0-01 与 P1-01~P1-04 全部达标，65 项回归用例 100% 通过，双引擎四视口无功能、布局、对比度或控制台异常，可直接发版。建议将两项 P3 观察项（工具组 1px 间距、媒体 Range 中止日志）纳入后续常规清理与线上日志观察，不阻塞发布。

**只读边界复核**：未修改任何代码/CSS/HTML、未 git 提交、未改 `agents.json` / `ratings.json` / Vikunja、未直接写生产库、未触碰其他用户数据。仅使用专用 QA 账号经正常 UI 完成登录、精听会话、单词本状态、复习评分，以及为在 Edge 复验 DEF-01 临时将每日新词目标 10→25→10（已恢复为 10）与新增 3 个词到该账号自身词本。测试结束已关闭 9352 浏览器进程。

---

*回归完毕 · 测试开发-03（a-15）→ 老大猫头鹰（lead）｜仅追加本报告结论，未重建索引、未 git 提交。*
