# LINGUA 精听工坊 · v0.1 内测版 发布测试计划与报告

> 对应任务：Vikunja #27「测试开发｜v0.1 内测版发布测试（全工程回归 + bug 清单）」｜负责板块：测试开发
> 编制：2026-12-31 ｜ 被测快照：`C:\lingua-video` 提交 `d5ed1f1`（= `09b4843` + 43 个改动文件，测试时工作区状态，测试后由代码管理进程提交，树内容一致）
> 证据目录：`C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\qa\`（日志 / JSON / 11 张截图 / 3 个冒烟脚本）
> 状态：**已执行，结论=有条件 Go（见第 1、7 节）**
>
> **#39 复测更新（2026-12-31，被测快照 `aaba4fc`）**：BUG-03、BUG-04 已修复并复测通过 → 回归状态改为「**已修复·已关闭**」；BUG-05 已由 #36 修复，页面冒烟 S-P-read 实测标题=「自适应阅读 · LINGUA 精听工坊」→ 可标关闭。**Go 结论仍为「有条件 Go」**，剩余阻断项仅 #10（复习闭环端到端）、#13（内测发版前检查单签字），均未结列。复测数据与证据见第 9 节。

---

## 1. 结论摘要（TL;DR）

| 门禁 | 目标 | 实测 | 结果 |
| --- | --- | --- | --- |
| 全量 pytest（含 ffmpeg/ffprobe） | 全部通过 | 收集 177 / 通过 177（首次全量 176 通过 + 1 例沙箱临时目录清理钩子报环境错误，单独复跑通过） | ✅ |
| 前端 JS 语法（ES Module） | 全部通过 | 17 / 17 | ✅ |
| API 关键路径冒烟 | 全部通过 | 48 / 48 | ✅ |
| 业务闭环冒烟（上传→就绪→详情→私有守卫→公开分享→撤回） | 全部通过 | 13 / 13 | ✅ |
| 页面冒烟（桌面 12 路由 + 详情 + 分享页 + 登录拦截；移动 390 七页 + 详情 + 底栏/抽屉） | 全部通过 | 28 / 28 | ✅ |
| P0 / P1 级 bug | 清零 | 0 个未关闭 | ✅ |
| 遗留缺陷 | — | P2 ×2（新发现，分享页匿名场景）+ P3 ×1（新发现） | ⚠️ |

**Go / No-Go**

- **质量门禁视角：GO。** P0/P1 bug 清零（BUG-01、BUG-02 已修复并回归通过），全量测试、JS 语法、API / 闭环 / 页面冒烟全部通过，无阻断级缺陷。
- **发版视角：有条件 Go（Conditional GO）。** 核心学习闭环（注册登录 → 视频库/课程详情 → 精听 → 今日复习 → 单词本 → 管理端）可进入内测；但 **D1 首发形态「H5 + 二维码分享页」** 存在 2 个 P2 缺陷（BUG-03 匿名访客分享页封面 401 裂图；BUG-04 匿名访客 `share/track` 401 导致 `share_opened` 埋点全部丢失），且 #10（复习闭环端到端）、#13（发版前检查单签字）尚未结列。
- **建议**：先派 1 个后端修复任务处理 BUG-03 + BUG-04（改动小、都在后端），复测通过 + #10/#13 收尾后转 **正式 GO**；若老大决定带风险内测，需书面豁免并记录风险（种子用户第一触点封面裂图、拉新漏斗匿名埋点缺失）。BUG-05（P3）可并入下一批前端小改动。

---

## 2. 测试范围（Scope）

### 2.1 在范围内

1. **全量后端回归**：`tests/` 20 个文件 / 177 个用例（含 v0.1 新增 `test_subscriptions.py` 7、`test_content_engine.py` 28、`test_review_loop_backend.py` 3，以及 BUG-01 回归守卫 `test_qa_regression.py` 4）。
2. **前端静态检查**：`web/assets/js/*.js` 17 个文件按 ES Module 做语法检查。
3. **关键路径 API 冒烟**（隔离实例 `127.0.0.1:8011`，临时 `DATA_DIR`）：基础可用性 / 鉴权与隔离 / 核心学习链路 / v0.1 新模块（订阅中心、内容引擎）/ 安全边界。
4. **业务闭环冒烟**：真实 ffmpeg 流水线上传双语字幕课程 → `ready` → 句子级详情 → 他人不可见与私有媒体守卫（BUG-01 回归）→ 管理员公开 → 匿名分享落地 → 撤回 → 清理。
5. **页面冒烟**（独立无头 Chrome :9333，桌面 1440×900 + 移动 390×844）：未登录拦截、UI 登录、12 个桌面路由、课程详情、公开分享页 `/s/{id}`、移动端 7 个路由 + 详情、移动底栏 5 项与「更多」抽屉、横向溢出检查。
6. **缺陷清单**：编号 / 级别 / 复现步骤 / 影响文件 / 建议板块 / 回归状态。

### 2.2 不在本次范围（由其他任务/角色覆盖）

- 真实手机 + 公网链路的 TTFB / 音频起播时延（#28 性能基线）、体验走查与视觉打分（#30 UX）、优化清单验收（#29）。
- 5 名种子用户按路径走完与结构反馈、定价/对外文案一致性、真实手机浏览器复验（#13 检查单「用户侧动作」）。
- 在线 AI 模型 / 韦氏 / 神经语音等外网依赖：本次全量 pytest 与隔离实例均在离线兜底模式（`AI_MODEL=""`、`WORD_AUDIO_SOURCE=none`、`TRANSLATE_PROVIDER=none`）执行；在线链路由既有 `test_merriam.py`、`test_tem_ai.py` 等 Mock 用例覆盖。
- 生产实例 `:8010`（Docker 容器为旧代码）只做健康参考，不做写操作；生产库 `data/lingua_video.db` 全程未触碰。

---

## 3. 测试环境与数据隔离

| 项 | 值 |
| --- | --- |
| 被测工程 | `C:\lingua-video`，快照 `d5ed1f1`（2026-12-31 10:34 提交；测试运行于 10:25–10:34，工作区 43 个改动文件与该提交一致） |
| Python / 依赖 | Python 3.13.14；FastAPI 0.168.4；uvicorn 0.58.0；httpx 0.29.0；pytest 9.2.0 |
| 媒体工具链（**关键**） | `ffmpeg` = 工作区 `.tools/ffmpeg.exe`（ffmpeg 9.0.2 essentials，含 libx264）；`ffprobe` = `.tools/ffprobe.exe`（ffprobe 22.9.0，**需剪映目录同时在 PATH 才能加载**）。正确 PATH：`/c/Users/mwjma/WorkBuddy/2026-12-30-18-01-23/.tools:/c/Users/mwjma/AppData/Local/JianyingPro/Apps/12.2.0.15103:$PATH` |
| pytest 数据隔离 | `tests/conftest.py` 自动建临时 `DATA_DIR` + `SYNC_JOBS=true`，不触碰生产库 |
| 冒烟实例 | 本地 `uvicorn app.main:app --port 8011`，`DATA_DIR=qa/instance-data`（复制自旧 QA 数据快照，仅含 admin + 1 条旧失败记录）；`AI_MODEL=""` 等离线变量；运行 10:27–10:36 后回收 |
| 冒烟浏览器 | 独立无头 Chrome 159（`--headless=new --remote-debugging-port=9333`，专用 profile `qa/.chrome-v01`），不占用其他会话的 9222 实例 |
| 生产实例 | 容器 `lingua-video` `:8010` 未重启、未写入；Vikunja / Agent Hub 仅读取任务状态 |

> **环境坑（已规避，写入测试命令）**：只把 `.tools` 加进 PATH 时 `ffprobe.exe` 因缺少同目录 DLL 直接失败（rc=127），表现为 27 个媒体相关用例 setup 报「上传的文件不包含视频画面」。**必须同时把剪映目录加入 PATH**。建议后续把可用的 ffprobe 放到 `.tools` 同目录自包含，或在 README 测试命令里固定该 PATH。

---

## 4. 准入 / 准出标准

### 4.1 准入（Entry Criteria）

| # | 准入条件 | 本次情况 |
| --- | --- | --- |
| E1 | 候选版本代码冻结（明确提交/快照），可复现 | ✅ `d5ed1f1`（测试时工作区=该提交内容） |
| E2 | 依赖就绪：ffmpeg + ffprobe 可用，Python 环境能收集全部用例 | ✅ 修正 PATH 后 177 用例全部收集 |
| E3 | 数据隔离：pytest 临时 `DATA_DIR`、冒烟用隔离实例与独立 Chrome | ✅ 生产库/生产实例零写入 |
| E4 | 上一轮已知缺陷有修复状态说明 | ✅ #14 BUG-01、#15 BUG-02 已结列 |

### 4.2 准出（Exit Criteria，对应《版本规划》v0.1 准出）

| # | 准出条件 | 本次判定 |
| --- | --- | --- |
| X1 | P0 级 bug 清零 | ✅ 无 P0（也未发现 P1） |
| X2 | P1 级 bug 清零 | ✅ BUG-01 已修复并回归通过 |
| X3 | 全量 pytest 通过（带 ffmpeg/ffprobe PATH） | ✅ 177/177 |
| X4 | 前端 JS 语法全部通过 | ✅ 17/17 |
| X5 | 关键路径 API / 闭环 / 页面冒烟通过 | ✅ 48/48、13/13、28/28 |
| X6 | 新增 P2 级缺陷全部关闭或经老大书面豁免 | ❌ **未满足：BUG-03、BUG-04 待修** |
| X7 | #10 复习闭环端到端回归完成、#13 检查单签字 | ❌ 看板均为「进行中」（非测试开发负责） |

**判定：X1–X5 满足，X6、X7 未满足 → 有条件 Go。**

---

## 5. 用例映射（验收要求 → 用例 → 结果）

| 任务/验收要求 | 对应用例 | 结果 |
| --- | --- | --- |
| 发布测试计划（范围/环境/用例映射/准入准出） | 本文件第 1–4 节 | ✅ 已落盘 |
| 执行全量 pytest | `tests/` 20 文件 177 用例（见 6.1） | ✅ 177/177 |
| 前端 JS 语法检查 | `web/assets/js/*.js` 17 个 `node --input-type=module --check`（见 6.2） | ✅ 17/17 |
| 关键路径 API 冒烟 | `v01_smoke_api.py` S-A01…S-D07（见 6.3） | ✅ 48/48 |
| 关键路径业务闭环 | `v01_smoke_flow.py` S-F01…S-F13（见 6.4） | ✅ 13/13 |
| 关键路径页面冒烟 | `v01_smoke_pages.py` S-P01…S-M04（见 6.5） | ✅ 28/28 |
| bug 清单（编号/级别/复现/影响文件/建议板块/回归状态） | 第 6 节 | ✅ 5 条（2 关闭 / 3 新发现） |
| Go / No-Go 结论 | 第 1、7 节 | ✅ 有条件 Go |

**P0 六项与本次实测的对应（测试视角）**

| 项 | 本次可验证部分 | 结果 / 说明 |
| --- | --- | --- |
| PM-P0-1 移动底栏 5 项 +「更多」抽屉 | S-M01 底栏 5 项（各 76×54px，`position: fixed`）；S-M02 高度 ≥44；S-M03 抽屉含 7 个次级入口；S-M04 抽屉内跳转 `#/read` 并自动关闭 | ✅ 通过（截图 `mobile-more-drawer.png`） |
| PM-P0-2 沉浸精听 / 逐词双模式 | S-P03、S-M-video 课程详情页渲染正常、无异常、无横向溢出 | ✅ 渲染冒烟通过；交互切换由 #9 自测与 #30 走查覆盖 |
| PM-P0-3 复习闭环默认生效 | pytest `test_review_loop_backend.py`(3)、`test_srs_review.py`(6)；冒烟 S-C01/C02（`/home/summary` 含 `today_review.due_total/today_total/plan_date`）、S-C03–C06；S-P-review「今日复习」页正常渲染 | ✅ API/页面层通过；**次日回访真实链路待 #10 端到端回归** |
| PM-P0-4 开始精听一键开始 | 详情页渲染冒烟（S-P03）；弹窗交互不在本次脚本范围 | ⏸ 由 #11 自测与 #30 走查覆盖 |
| PM-P0-5 首页降噪与侧栏分组 | S-P-home：首页渲染、无异常/无 4xx；S-M-home 390 无溢出；截图 `desktop-home.png`、`mobile-home.png`（侧栏「学/记/工具」分组可见） | ✅ 通过 |
| PM-P0-6 检查单 | 非测试开发负责（#13 进行中） | ⏸ 待签字 |

---

## 6. 执行结果与 Bug 清单

### 6.1 全量 pytest

- 命令（在 `C:\lingua-video`）：
  ```bash
  export PATH="/c/Users/mwjma/WorkBuddy/2026-12-30-18-01-23/.tools:/c/Users/mwjma/AppData/Local/JianyingPro/Apps/12.2.0.15103:$PATH"
  python -m pytest -q -rfEX --tb=line -p no:cacheprovider
  ```
- 结果：`176 passed, 1 error in 114.71s`（快照 10:29:19，`dirty=43`）；唯一 error 为 `test_ai_admin_and_word_detail.py::test_ai_settings_save_masks_key_and_persists_override`，原因是本机沙箱临时目录清理钩子在 setup 阶段对 `--basetemp` 报 `OSError: [Errno 53] 找不到网络路径`（`[safe-delete][SAFE_DELETE_FAIL_CLOSED]`），与产品代码无关；**单独复跑 `1 passed in 0.23s`**。合计 **177/177 通过**。
- 与上轮（#17 回归，137 通过 + 1 失败(BUG-01) + 1 xfail）相比：用例 +38（`test_subscriptions.py` 7、`test_content_engine.py` 28、`test_review_loop_backend.py` 3），且 BUG-01 的 xfail 已移除并 **PASS**（修复生效）。
- 日志：`qa/v01-pytest-full.log`

**分文件用例数（collect-only 实测，共 177）**

| 测试文件 | 用例 | 测试文件 | 用例 |
| --- | ---: | --- | ---: |
| `test_content_engine.py`（#20 新增） | 28 | `test_subscriptions.py`（#19 新增） | 7 |
| `test_merriam.py` | 22 | `test_ai_tutor_memos.py` | 7 |
| `test_tem_ai.py` | 13 | `test_srs_review.py` | 6 |
| `test_listening_and_sentence_step.py` | 11 | `test_rounds_and_audio.py` | 6 |
| `test_learning_upgrades.py` | 11 | `test_exclusive_levels_and_coverage.py` | 6 |
| `test_ai_admin_and_word_detail.py` | 11 | `test_recovery.py` / `test_collocations_and_details.py` / `test_analytics_search_week.py` | 各 5 |
| `test_subtitles_vocab.py` / `test_api.py` | 各 8 | `test_qa_regression.py` / `test_auth_and_isolation.py` | 各 4 |
| `test_translate_gloss.py` | 7 | `test_review_loop_backend.py`（#10 新增） | 3 |

### 6.2 前端 JS 语法（ES Module）

- 命令：`for f in web/assets/js/*.js; do node --input-type=module --check < "$f"; done`（Node v22.23.4）
- 结果：**17/17 通过**：`api.js` `app.js` `pages-admin.js` `pages-auth.js` `pages-journey.js` `pages-library.js` `pages-reader.js`（新） `pages-review.js` `pages-series.js` `pages-share.js` `pages-tutor.js` `pages-video.js` `pages-wordbook.js` `sentence-view.js` `ui.js` `word-card.js` `word-detail.js`。

### 6.3 API 冒烟（48/48，隔离实例 8011，1.3s）

脚本 `qa/v01_smoke_api.py` → `qa/v01-smoke-api.log` / `.json`

| 分组 | 用例 | 结果 | 关键实测 |
| --- | --- | --- | --- |
| A 基础可用性 | S-A01…S-A07 | 7/7 | `/health` ok；`/meta` 7 档等级；首页资源指纹 `cdb67489932b`；14 个版本化静态资源全 200；`/s/{id}` 命中 SPA；favicon 200 |
| B 鉴权/隔离/安全 | S-B01…S-B18 | 18/18 | 匿名访问 15 个受保护接口全部 401；`POST /contents/import` 匿名 401；管理员登录/`/auth/me`/管理端 200；新用户注册 200、重复邮箱 409、弱密码 422；普通用户访问 `/admin/overview`、`/admin/users` 403；访问他人私有课程 404；错误密码 401；非法参数 422；不存在接口 JSON 404；`/media/../../app/config.py` 不泄露源码 |
| C 核心学习链路 | S-C01…S-C16 | 16/16 | `/home/summary` 含 `continue_learning`/`today_review`（`due_total/today_total/plan_date`）；`/review/daily-plan`、`/review/settings`、`/review/schedule`、`/review/stats`、`/wordbook`、`/stats`、`/reports/weekly`、`/events/summary`、`/audio/coverage`、`/series`、`/journey/prefs`、`/memos`、`/batch/jobs`、`/words/quick?term=hello` 均 200 |
| D v0.1 新模块 | S-D01…S-D07 | 7/7 | 订阅列表/元数据 200；`POST /subscriptions` 201（`sub_xxx`）；暂停/恢复/删除闭环 200；`/contents`、`/contents/meta` 200，分页 `page_size=5` 生效 |

### 6.4 业务闭环冒烟（13/13，隔离实例 8011）

脚本 `qa/v01_smoke_flow.py` → `qa/v01-smoke-flow.log` / `.json`

| 用例 | 检查点 | 结果 |
| --- | --- | --- |
| S-F01 | 双语字幕课程上传受理 202 | ✅ |
| S-F02 | 真实流水线就绪 `ready`（3 句 / 18 词，热缓存 1.1s，首次 12.7s） | ✅ |
| S-F03 | 详情返回句子级数据（`text_en/text_zh/start_ms/end_ms/terms/clip_url`） | ✅ |
| S-F04 | 其他用户访问私有课程 404 | ✅ |
| S-F05 | 其他用户直连私有媒体 404 | ✅ |
| S-F06 | 未公开课程 `/share/lesson/{id}` 404 | ✅ |
| S-F07 | **课程所有者可播放自己的私有媒体（BUG-01 回归）**：`/media/videos/{id}/video.mp4` 200 `video/mp4`，Range 206 | ✅ |
| S-F08 | 管理员公开（`PATCH /admin/videos/{id}/visibility`）200 | ✅ |
| S-F09 | 匿名可读公开分享落地（标题/时长/句数） | ✅ |
| S-F10 | 分享落地仅公开元数据（不含 `video_url`、句子原文） | ✅ |
| S-F11 | 公开后其他登录用户可见该课程 200 | ✅ |
| S-F12 | 撤回公开后分享接口重新 404 | ✅ |
| S-F13 | 删除冒烟课程清理数据 200 | ✅ |

### 6.5 页面冒烟（28/28，独立无头 Chrome 9333）

脚本 `qa/v01_smoke_pages.py` → `qa/v01-smoke-pages.log` / `.json`；截图 `qa/v01-shots/`（11 张）

| 分组 | 用例 | 结果 | 实测 |
| --- | --- | --- | --- |
| 登录拦截 / 登录 | S-P01、S-P02 | 2/2 | 未登录访问 `#/review` → 进入 `auth-mode` 并展示 `#loginForm`；UI 登录 admin 成功进入 `#/home` |
| 桌面 12 路由 | S-P-home…S-P-admin | 12/12 | 首页 960 字 / 今日复习 399 / 单词本 240 / 系列课程 91 / 自适应阅读 339 / AI 助手 783 / 备忘录 155 / 批量生成 522 / 词库与来源 6348 / 上传 1109 / 账号 126 / 管理端 3225；**无 JS 异常、无 4xx/5xx API 请求** |
| 课程详情 | S-P03 | 1/1 | `#/video/{id}` 渲染 8515 字，字幕句子与操作入口可见，标题 `QA v0.1 页面冒烟课 · LINGUA 精听工坊` |
| 公开分享页 | S-P04 | 1/1 | `/s/{id}` 匿名渲染课程标题/时长/句数/「开始精听」入口（见 BUG-03/04：该场景下封面与埋点各有一条 4xx） |
| 移动 390 七页 + 详情 | S-M-home…S-M-video | 8/8 | 首页 882 / 复习 399 / 单词本 240 / 阅读 339 / 系列 91 / 管理端 3227 / 账号 126 / 详情 8515 字；**横向溢出均为 0px**，无 JS 异常 |
| 移动底栏 / 抽屉 | S-M01…S-M04 | 4/4 | 底栏 5 项（视频库/复习/上传/单词本/更多）各 76×54px、`position: fixed`；「更多」抽屉含 `#/series #/read #/tutor #/memos #/batch #/sources #/account` 7 项；点击 `#/read` 后抽屉自动关闭 |

> 说明：页面冒烟 S-P04 的分享页是在「浏览器本地仍留有 admin token」的状态下截的图（封面经 `withMediaToken()` 正常显示）；**真正匿名（清空 localStorage）复现见 BUG-03 探针脚本 `qa/probe_share2.py`**。

---

### 6.6 Bug 清单

| 编号 | 级别 | 标题 | 影响文件 | 建议板块 | 回归状态 |
| --- | --- | --- | --- | --- | --- |
| BUG-01 | P1 | Windows 原生运行普通用户无法播放自己的私有视频/切片（反斜杠路径所有权判定失败 404） | `app/services/media_access.py`（`_normalize_media_path`） | 后端开发工程师 | **已修复·已关闭**：`tests/test_qa_regression.py::test_windows_backslash_media_path_ownership` 已移除 xfail 并在全量中 PASS；冒烟 S-F07 实测所有者媒体 200 + Range 206 |
| BUG-02 | P3 | 管理端页面标题未同步更新 | `web/assets/js/app.js:270`、`web/assets/js/pages-admin.js:26` | 前端工程师 | **已修复·已关闭**：S-P-admin 实测 `document.title = 管理端 · LINGUA 精听工坊` |
| BUG-03 | **P2** | 公开分享页 `/s/{id}` 匿名访客的课程封面 401 裂图 | `app/main.py:81-95`（媒体守卫：非 `seed/`、`audio/` 一律要求 token）；`app/services/media_access.py::is_public_media/can_access_media`；前端 `web/assets/js/pages-share.js:28` 已用 `withMediaToken()` | 后端开发工程师 | **已修复·已关闭（#38/#35 修复，#39 复测通过）**：`retest_share_public.py` C-10 匿名 `cover.jpg` 200（image/jpeg，`Cache-Control: public, max-age=600`）；C-12/C-13 匿名 `video.mp4`/切片仍 401；C-19 撤回公开后恢复 401；匿名浏览器探针封面 naturalWidth=960、0 条失败请求（见第 9 节） |
| BUG-04 | **P2** | 公开分享页匿名访客 `POST /api/v1/share/track` 返回 401，`share_opened` 埋点全部丢失 | `app/routers/analytics.py:394-406`（标注 `User or None`，但实际依赖 `Depends(get_current_user)`，`get_current_user` 无 token 即 401；`app/deps.py` 无可选鉴权依赖）；前端 `web/assets/js/pages-share.js:24` 以 `{auth:false}` 调用并静默 `.catch()` | 后端开发工程师 | **已修复·已关闭（#38/#35 修复，#39 复测通过）**：`retest_share_public.py` C-15/C-16 匿名 `POST /share/track` 200 且 `share_opened` 入库（user_id=NULL）；C-17 无效 token 按匿名记录；C-18 登录用户归属本人；匿名浏览器探针 0 条失败请求且事件入库（见第 9 节） |
| BUG-05 | **P3** | 自适应阅读页 `#/read` 未设置 `document.title`，沿用上一页标题 | `web/assets/js/pages-reader.js`（`renderRead` 入口未设标题；其余 13 个页面均在各自入口设置） | 前端工程师 | **已修复·已关闭（#36 修复）**：#39 页面冒烟 S-P-read 实测 `document.title=自适应阅读 · LINGUA 精听工坊`（`retest-smoke-pages.log`） |

#### BUG-03（P2）公开分享页匿名访客封面 401 裂图

- **复现步骤**
  1. admin 登录，上传一节双语字幕课程并等待 `status=ready`（本次用 `.fixtures/sample.mp4` + `sample.srt`，缩略图 `thumbnail_url=/media/videos/{id}/cover.jpg` 已生成）；
  2. `PATCH /api/v1/admin/videos/{id}/visibility`，body `{"visible": true}`；
  3. 用**真正匿名**的浏览器（无痕窗口 / 清空 `localStorage`）打开 `/s/{id}`（或在 DevTools 直接请求 `GET /media/videos/{id}/cover.jpg`，不带 token）；
  4. **实际**：`cover.jpg` 返回 `401 {"detail":"请先登录"}`（`probe_share2.py` 实测：`401 /media/videos/v_e40a15f354c9/cover.jpg`），分享页封面位置空白/裂图；已登录的管理员浏览器因 `withMediaToken()` 拼 `?access_token=` 才正常。
  5. **期望**：已公开/演示课程的封面（至少 `cover.jpg`）对匿名访客可读，与 `/share/lesson/{id}` 的公开口径一致。
- **根因**：`app/main.py` 的 `_ProtectedMediaStaticFiles` 只对 `is_public_media(path)` 放行（仅 `seed/`、`audio/` 前缀），其余无 token 直接 401；分享页的封面位于 `videos/{id}/cover.jpg`，属于视频目录而非 `seed/`。
- **影响**：D1 首发形态「H5 + 二维码分享页」——种子用户第一次扫码打开的落地页封面不显示；不阻断学习（页面其余内容与「开始精听」入口正常）。
- **建议修法（供后端参考）**：在媒体守卫/`is_public_media` 中识别 `videos/{id}/cover.jpg`，查库确认该课程 `status=ready` 且 `is_demo or is_shared or shared_approved` 时放行（仅封面，不放行 `video.mp4` / 切片）；或由分享页改用 `seed/` 下的默认封面兜底（前端协同）。修后回归：匿名 `GET /media/videos/{id}/cover.jpg` 200，且匿名 `video.mp4` 仍 401/404。

#### BUG-04（P2）匿名访客分享埋点 401，`share_opened` 丢失

- **复现步骤**
  1. 课程已公开（同 BUG-03 步骤 1–2）；
  2. 匿名浏览器打开 `/s/{id}`，看 Network：`POST /api/v1/share/track` → `401 Unauthorized`（`probe_share2.py` 实测 `401 /api/v1/share/track`）；
  3. **实际**：前端 `pages-share.js:24` 的 `.catch(() => {})` 吞掉错误，页面无感知；后端 `events` 表没有任何匿名访客的 `share_opened` 记录（只有已登录用户能记上）。
  4. **期望**：匿名访客也能记录 `share_opened`（`user_id=NULL`），内测拉新漏斗（扫码打开 → 注册）才能统计。
- **根因**：`app/routers/analytics.py:398` 的类型标注是 `User | None`，但依赖用的是严格的 `get_current_user`（无 token 抛 401）；`app/deps.py` 目前没有「可选鉴权」依赖。
- **建议修法**：`app/deps.py` 增加 `get_optional_user`（读 `Authorization`/cookie，无 token 或无效 token 返回 `None`，不抛 401），`track_share` 改依赖它；补一条测试：匿名 `POST /api/v1/share/track` 200 且 `share_opened` 事件入库。复测：匿名分享页 Network 无 401，`/api/v1/events/summary` 或事件表可见 `share_opened` 增量。

#### BUG-05（P3）自适应阅读页标题沿用上一页

- **复现步骤**：登录 → 打开 `#/series`（标题变为「系列课程 · LINGUA 精听工坊」）→ 点侧栏「自适应阅读」→ 页面内容已是 Adaptive Reader，但 `document.title` 仍是「系列课程 · LINGUA 精听工坊」（冒烟 S-P-read 实测；从首页进入则残留「LINGUA 精听工坊 · 看视频，练听力」）。
- **根因**：`web/assets/js/pages-reader.js` 渲染入口未设置 `document.title`（其余页面均在各自 render 入口设置）。
- **建议修法**：`renderRead` 入口加 `document.title = "自适应阅读 · LINGUA 精听工坊";`（与 `pages-series.js`、`pages-review.js` 写法一致）。

---

## 7. 风险评估与建议（给规划方/老大）

| 风险/事项 | 级别 | 建议动作 |
| --- | --- | --- |
| BUG-03 分享页匿名封面 401 | P2 | 后端修复任务（与 BUG-04 合并为一个子任务），修后测试复测；D1 首发形态第一触点，**不建议豁免** |
| BUG-04 匿名 `share_opened` 丢失 | P2 | 同上；内测漏斗「扫码打开 → 注册」依赖此埋点，**不建议豁免** |
| BUG-05 阅读页标题 | P3 | 前端小改动，可与 EXP Wave 1 合并或下一批修 |
| #10 复习闭环端到端（重启容器后与 #18 联调） | 阻断正式 Go 的收尾项 | 非测试开发职责；完成后测试可补一轮「次日回访」端到端用例 |
| #13 检查单签字 | 阻断正式 Go 的收尾项 | 产品经理在 BUG-03/04 修复后逐项打勾 |
| 环境：`.tools/ffprobe.exe` 依赖剪映目录 DLL | 工具链风险 | 建议把自包含 ffprobe 放入 `.tools` 或在 README 固定两段 PATH，避免媒体用例被误判为失败 |
| 离线模式执行 | 范围说明 | 本次全部在离线兜底模式；在线 AI/韦氏/神经语音链路由既有 Mock 用例覆盖，未做真实外网调用验证 |

**建议老大拆的修复任务**

1. **后端｜修复 BUG-03 + BUG-04（分享页匿名封面 401、share/track 401）**：影响 `app/main.py`、`app/services/media_access.py`、`app/deps.py`、`app/routers/analytics.py` + 对应测试；验收：本报告 `qa/probe_share2.py` 复现结果为 0 条 4xx、匿名 `cover.jpg` 200、`video.mp4` 仍拒绝；`pytest tests/test_analytics_search_week.py tests/test_qa_regression.py tests/test_auth_and_isolation.py` 通过。建议优先级高。
2. **前端｜修复 BUG-05（自适应阅读页 document.title）**：影响 `web/assets/js/pages-reader.js`；验收：任意页进入 `#/read` 标题为「自适应阅读 · LINGUA 精听工坊」。
3. 修复完成后由测试开发复测（复测范围：`v01_smoke_api.py` + `v01_smoke_flow.py` + `v01_smoke_pages.py` + 全量 pytest，约 3 分钟），通过后给出正式 Go。

**条件转正式 Go 的清单**：BUG-03、BUG-04 关闭 → #10 端到端通过 → #13 检查单签字 → 测试复测通过 → 正式 GO。

---

## 8. 证据文件清单

| 类型 | 路径（相对 `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\qa\`） | 说明 |
| --- | --- | --- |
| 本报告 | `C:\lingua-video\docs-hub\02-技术与部署\LINGUA-v0.1-发布测试计划与报告.md` | 交付物 |
| pytest 日志 | `v01-pytest-full.log` | 快照信息 + 全量结果（176 passed, 1 env error；单跑 1 passed） |
| API 冒烟 | `v01_smoke_api.py`、`v01-smoke-api.log`、`v01-smoke-api.json` | 48 项 |
| 闭环冒烟 | `v01_smoke_flow.py`、`v01-smoke-flow.log`、`v01-smoke-flow.json` | 13 项，含 BUG-01 回归 |
| 页面冒烟 | `v01_smoke_pages.py`、`cdp.py`、`v01-smoke-pages.log`、`v01-smoke-pages.json` | 28 项 |
| 截图 | `v01-shots/`：`p01-login-guard-desktop.png`、`desktop-home.png`、`desktop-review.png`、`desktop-read.png`、`desktop-admin.png`、`desktop-video-detail.png`、`share-page-desktop.png`、`mobile-home.png`、`mobile-read.png`、`mobile-video-detail.png`、`mobile-more-drawer.png` | 11 张 |
| 缺陷探针 | `probe_share.py`、`probe_share2.py` | BUG-03/04 匿名复现（`/s/{id}` 匿名请求 401 证据） |
| 隔离实例 | `instance-8011.log`、`instance-data/`（复制自旧 QA 数据快照） | 隔离实例运行日志 |
| 历史基线 | `C:\Users\mwjma\WorkBuddy\2026-12-30-18-01-23\`（`pytest-qa-regression.log`、`LINGUA-测试报告.html`、`api_functional_test.py` 等） | #5/#17 测试资产，本轮未改动 |

### 复现全部测试的命令（Git Bash）

```bash
# 1) 全量 pytest（PATH 必须同时含 .tools 与剪映目录）
export PATH="/c/Users/mwjma/WorkBuddy/2026-12-30-18-01-23/.tools:/c/Users/mwjma/AppData/Local/JianyingPro/Apps/12.2.0.15103:$PATH"
cd /c/lingua-video && python -m pytest -q -rfEX --tb=line -p no:cacheprovider

# 2) 前端 JS 语法
cd /c/lingua-video/web/assets/js && for f in *.js; do node --input-type=module --check < "$f" || echo "FAIL $f"; done

# 3) 隔离实例（另开终端，临时 DATA_DIR，不碰生产库）
cd /c/lingua-video && unset PYTHONPATH && export PATH="$PATH" \
  DATA_DIR="C:/Users/mwjma/WorkBuddy/2026-12-30-17-16-50/qa/instance-data" \
  DICTIONARY_PATH="C:/lingua-video/data/dict/ecdict.sqlite" SYNC_JOBS=true \
  AI_MODEL= AI_API_KEY= AI_BASE_URL= WORD_AUDIO_SOURCE=none ENABLE_ONLINE_AUDIO=false \
  ENABLE_DICTIONARYAPI_AUDIO=false YOUDO_LOOKUP_FALLBACK=false TRANSLATE_PROVIDER=none \
  && python -m uvicorn app.main:app --host 127.0.0.1 --port 8011

# 4) 三个冒烟脚本（再开终端；页面冒烟需先起独立无头 Chrome :9333）
cd "/c/Users/mwjma/WorkBuddy/2026-12-30-17-16-50/qa"
python v01_smoke_api.py && python v01_smoke_flow.py && python v01_smoke_pages.py
```

---

## 9. 复测记录（#39 · 快照 `aaba4fc` · 2026-12-31）

> 范围：BUG-03/04 修复复测 + 全量回归。被测快照 `aaba4fc`（含 #38/#35 BUG-03/04 修复、#40 性能 Phase 0、#37 体验 P1、#36 BUG-05）。隔离实例 `127.0.0.1:8012` + 临时 `DATA_DIR`（`qa/instance-data-8012`），生产 8010 未参与测试。

### 9.1 门禁结果

| 门禁 | 结果 |
| --- | --- |
| 全量 pytest（`-q -rfEX --tb=line`，PATH 含 `.tools` + 剪映目录） | **186 passed, 0 failed, 0 skipped, 0 xfail**，96.86s（用例数 177 → 186，+9：`test_share_public_access.py` 3、`test_perf_phase0.py` 6） |
| 新增/关联用例单跑 | 47 passed：`test_share_public_access.py` 3、`test_perf_phase0.py` 6、`test_subscriptions.py` 7、`test_content_engine.py` 28、`test_review_loop_backend.py` 3 |
| 前端 JS 语法（17 个 `*.js`，`node --input-type=module --check`） | 17 / 17 通过（node v22.23.4） |
| API 冒烟（`retest_smoke_api.py`） | 48 / 48 |
| 闭环冒烟（`retest_smoke_flow.py`，含 S-F07 BUG-01 回归 200 + Range 206） | 13 / 13 |
| 页面冒烟（`retest_smoke_pages.py`，桌面 12 路由 + 详情 + 分享页 + 移动 390 七页/详情/底栏/抽屉） | 28 / 28（S-P-read 标题=自适应阅读、S-P-admin 标题=管理端、S-P04 分享页） |
| BUG-03/04 接口探针（`retest_share_public.py`） | **22 / 22** |
| 匿名浏览器探针（`retest_probe_share2.py`，等价原 `probe_share2.py`） | **PASS**：0 条失败请求、0 条 console error、封面 naturalWidth=960、匿名 `share_opened` 入库 |
| 隔离实例日志 | 0 条 5xx |

### 9.2 BUG-03 / BUG-04 复测明细

| 用例 | 断言 | 结果 |
| --- | --- | --- |
| C-01 / C-02 / C-03 | 未公开课程：匿名 `cover.jpg` / `video.mp4` / 句子切片 → 均 401 | ✅ |
| C-05 / C-06 | 未公开课程：其他登录用户读封面 / 视频 → 404（所有权守卫未放宽） | ✅ |
| C-09 | 公开后匿名 `GET /api/v1/share/lesson/{id}` 200 且 `thumbnail_url=/media/videos/{id}/cover.jpg` | ✅ |
| C-10 | **BUG-03**：公开后匿名 `GET /media/videos/{id}/cover.jpg` → 200 `image/jpeg`、JPEG magic、`Cache-Control: public, max-age=600`（Range 请求 206） | ✅ |
| C-12 / C-13 / C-14 | 公开课程匿名 `video.mp4` 401、切片 401、不存在课程封面 401 | ✅ |
| C-15 / C-16 | **BUG-04**：匿名 `POST /api/v1/share/track` → 200 `{"ok": true}`；`app_events` 落库 `share_opened`（`user_id=NULL`、`screen=share`、`channel=qr`、`target={id}`） | ✅ |
| C-17 / C-18 | 无效 token 按匿名记录（200）；已登录用户上报归属本人 `user_id` | ✅ |
| C-19 / C-20 | 撤回公开后 `/share/lesson/{id}` 恢复 404、匿名封面恢复 401、`video.mp4` 401 | ✅ |
| 匿名浏览器（`/s/{id}`） | 清空 localStorage + 清 Cookie 后打开：网络 0 条 4xx、无 console error、`.share-cover img` `naturalWidth=960`、页面显示「登录后免费学 / 注册账号」；原 `probe_share2.py` 实测的 `401 cover.jpg` 与 `401 share/track` 均已消失 | ✅ |

截图：`qa/retest-shots/share-anon-desktop.png`（匿名访客视角，封面正常显示）。

### 9.3 Go / No-Go 判定

- **BUG-03：已修复·已关闭**；**BUG-04：已修复·已关闭**；BUG-05：#36 修复，S-P-read 复测通过，可一并标关闭。
- **结论：有条件 Go（Conditional GO）**。质量门禁视角 GO（P0/P1 清零、P2 分享链缺陷清零、全量测试与三套冒烟全通过）；发版视角剩余阻断项 **#10（复习闭环端到端，后端，看板未完成）**、**#13（内测发版前检查单签字，产品经理，看板未完成）**，均为非测试开发职责。
- **转正式 GO 清单**：BUG-03/04 关闭 ✅ → #10 端到端通过 ⏳ → #13 检查单签字 ⏳ → 测试复测 ✅ → 正式 GO。

### 9.4 复测证据（`qa/` 下）

`retest-pytest-full.log`、`retest-pytest-new-tests.log`、`retest_share_public.py` / `retest-share-probe.log` / `.json`、`retest_probe_share2.py` / `retest-probe-share2.log` / `.json`、`retest_share_anon_shot.py` / `retest-share-anon-shot.json`、`retest_smoke_api.py` / `retest-smoke-api.log` / `.json`、`retest_smoke_flow.py` / `retest-smoke-flow.log` / `.json`、`retest_smoke_pages.py` / `retest-smoke-pages.log` / `.json`、`retest-instance-8012.log`、`retest-chrome.log`。

> 环境说明：本轮复测脚本由 `v01_smoke_*.py` 派生（BASE 指向 8012、输出加 `retest-` 前缀），未改动原脚本与既有证据；隔离实例数据目录为临时副本，测试课程与 `qa_share_*` 测试账号已通过 API 删除。生产 8010 仅做只读探测；执行中误向生产 `POST /api/v1/share/track`（空 body）一次，已定位并精确删除该条新增 `app_events`（id=391），核对后生产最新事件行恢复为 id=390。
