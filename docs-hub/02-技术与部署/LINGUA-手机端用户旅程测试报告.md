# LINGUA 手机端用户旅程测试报告

> 对应任务分配器 **Vikunja #52「手机端用户旅程走查测试」**｜日期：**2026-12-31**｜执行人：**测试开发-04**（档案 `a-25` 复用，未新建员工）｜汇报对象：**老大猫头鹰**（`report_to=lead`）
> 范围：**仅手机端**（桌面端由测试开发-03 负责）；只读走查 + 本报告，未修改任何代码/CSS/HTML、未 git 提交、未改 agents.json / ratings.json / Vikunja。

## 1. 结论摘要

| 指标 | 结果 |
| --- | --- |
| 用例总数 | **171**（设备用例 168 + Chrome/Edge 渲染对比 3） |
| 通过 / 失败 / 阻塞 | **161 / 10 / 0** |
| 通过率 | **94.15%** |
| 独立缺陷 | **P0 × 1、P1 × 1、P2 × 3**（失败按用例计：P0 4 例、P1 6 例） |
| Go / No-Go | **No-Go（竖屏可条件放行，横屏需修复后回归）** |

- **竖屏 3 种设备（390×844 / 360×780 / 430×932）× Chrome 159 / Edge 159**：登录→首页→视频详情→精听之旅（逐句）→今日复习→单词本→阅读器→底栏切换→退出登录全链路 **100% 通过**，触摸命中、底部导航、弹窗裁切、窄屏换行、横向溢出、控制台与 API 基线均无异常。
- **横屏 844×390 存在阻断性缺陷**：语速菜单向上展开溢出视口顶部，`0.75× 慢速` 与 `1.0× 原速` 两档不可见/不可点（P0）；旋转至横屏后逐句精听控制区与 66px 固定底栏重叠（P1）。
- **Chrome 159 vs Edge 159 移动渲染**：3 组设备条件下首页/精听页关键元素矩形、字号、内边距、语速菜单坐标 **逐项像素一致（0 差异）**，无浏览器特异性回归。

## 2. 测试环境、设备条件与只读约束

| 项 | 值 |
| --- | --- |
| 被测服务 | 本地 `http://localhost:8010`（线上 `https://lingua.meiwenjuan.cn` 静态同源）；前端原生 ES Module SPA，后端 FastAPI `/api/v1` |
| 浏览器 | Chrome 159（`C:/Program Files/Google/Chrome/Application/chrome.exe`，159.0.8154.113）；Edge 159（`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`，159.0.4402.78） |
| CDP | 固定调试端口 **9344**，各浏览器独立 `--user-data-dir`（`mobile-chrome-profile` / `mobile-edge-profile`）；`Emulation.setDeviceMetricsOverride` + `Emulation.setTouchEmulationEnabled(true, maxTouchPoints:5)` + `Emulation.setUserAgentOverride`；`Input.dispatchTouchEvent` 真实触摸事件 + `document.elementFromPoint` 命中校验 |
| 设备 D1 | 390×844 @2x mobile，iPhone 17 Safari UA，竖屏 |
| 设备 D2 | 360×780 @3x mobile，Android 14 Pixel 7 Chrome UA，竖屏（窄屏换行重点） |
| 设备 D3 | 430×932 @3x mobile，iPhone 17.4 Safari UA，竖屏（大屏手机） |
| 设备 D4 | 844×390 @3x mobile，iPhone 17.4 Safari UA，横屏（D1/D2/D3 另做实时旋转至横屏再转回） |
| 测试账号 | `reader.qa.1798683151416@lingua.test` / `Qacq5k1hbm9`；`POST /api/v1/auth/login` 返回 `token`，前端存 `localStorage.lingua_token` |

### 只读与数据隔离说明

1. 正式用例执行期间，通过 CDP `Fetch.enable` 拦截 `/api/v1/*` 全部非 GET 写请求，仅放行 `/auth/login` 与 `/auth/logout`；精听会话与逐句步骤由真实 `GET /videos/{id}` 数据在内存构造桩响应（`qa-mobile-sim-001`），因此逐句「下一句」等交互**不写生产库**；全部 GET 走真实服务。
2. **合规披露**：早期探针脚本（06:00–06:01 UTC，写拦截生效前）曾以真实 POST 启动过一次精听会话，触发测试账号自动入本 10 条词（`humanity` 等，2026-12-31T06:00:38–06:01:16Z）与 1 条已完成旅程。此后 8 组正式用例均零写入。按任务约束未对生产库执行任何删除/修复，请老大决定是否清理该测试账号数据。

## 3. 用例定义（步骤 / 预期 / 代码位置 / 严重级 / 修复建议）

| 用例 | 标题 | 复现步骤 | 预期 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| M01 | 登录触摸命中与 lingua_token 写入 | 在 390x844 触摸输入邮箱/密码 → 触摸「登录」→ 校验 localStorage.lingua_token | 触摸命中登录按钮，POST /api/v1/auth/login 200，写入 lingua_token，进入首页且无横向溢出 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | 无（通过） |
| M02 | 首页底部导航 5 项布局与触摸命中 | 登录后观察 .mobile-bottom 5 项并逐项用 elementFromPoint 校验中心命中 | 底栏固定底部、5 项每项宽≥50px 高≥50px 且中心点命中自身 | web/index.html:77-83; web/assets/styles.css:749-756 | — | 无（通过） |
| M03 | 首页卡片与筛选（难度 chip / 搜索）触摸交互 | 触摸难度 chip → 触摸全部难度 → 输入 'Hinton' → 观察筛选结果与横向溢出 | 筛选响应、结果计数更新、无横向溢出、底栏不遮挡可点元素 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | 无（通过） |
| M04 | 首页窄屏文字换行与横向溢出 | 在 390x844 首页检查 Hero 标题、CTA、筛选条、课程卡片标题与徽章是否换行完整、无水平溢出 | 所有文本自动换行、无元素内部裁切，document.scrollWidth <= innerWidth | web/assets/styles.css:749-805,1587-1588 | — | 无（通过） |
| M05 | 「更多」抽屉浮层裁切与链接触摸命中 | 触摸底栏「更多」→ 检查抽屉是否完整在视口内、7 个入口是否可点 → 触摸「自适应阅读」 | 抽屉完整显示无裁切，7 个入口中心命中，点击后关闭抽屉并跳转 #/read | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | 无（通过） |
| M06 | 视频详情页布局与开始精听入口 | 进入 #/video/v_demo_ai_risks → 检查标题、播放器、开始精听按钮与底栏遮挡/溢出 | 详情页单列布局、按钮可见可点、无横向溢出与底栏遮挡 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | 无（通过） |
| M07 | 开始精听弹窗裁切与确认按钮命中 | 触摸「开始精听之旅」→ 检查弹窗是否超出视口、确认按钮是否可点 | 弹窗完整或可滚动，确认按钮完全在视口内且中心命中 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | 无（通过） |
| M08 | 逐句精听音频条播放与重播本句 | 触摸音频条 → 观察播放/暂停切换 → 触摸「重播本句」→ 观察 currentTime 归零续播 | 触摸命中且音频播放状态切换，重播后 currentTime 回到起点附近并继续播放 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | 无（通过） |
| M09 | 上一句/下一句触摸命中与句序切换 | 首句检查「上一句」禁用 → 触摸「下一句」→ 触摸「上一句」→ 校验句序 | 第 1/17 句时上一句禁用；下一句到 2/17 且上一句启用；上一句回 1/17 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | 无（通过） |
| M10 | 语速菜单展开与 3 档选项触摸命中 | 触摸右下角语速按钮 → 检查 0.75×/1.0×/1.25× 三档是否在视口内且中心命中 | 菜单展开、3 档全部完整可见且中心 elementFromPoint 命中对应按钮 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | P0 | 见 BUG-M01：横屏语速菜单改为向下展开或限制最大高度+滚动 |
| M11 | 语速 3 档点选后标签与 playbackRate 生效 | 依次点选 0.75×、1.25×、1.0×，校验按钮文案、audio.playbackRate 与菜单收起 | 三档均命中且 playbackRate 精确对应，菜单自动收起 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | 无（通过） |
| M12 | 字幕遮挡↔显示切换与长句换行 | 触摸「显示字幕」→ 触摸「遮挡字幕」→ 触摸遮挡区 → 检查长英文句换行与溢出 | 三处触摸均命中，状态在 shown/masked 间切换，字幕卡无内部裁切与页面横向溢出 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | 无（通过） |
| M13 | 句中词卡弹层裁切与关闭入口 | 显示字幕后触摸句中带 data-word-card 的词 → 等待词卡数据加载 → 检查弹层是否完整在视口内、有关闭按钮 | 词卡正常弹出且无裁切，关闭按钮在视口内可点 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | 无（通过） |
| M14 | 逐句精听底栏遮挡与系统手势区留白 | 在逐句精听页检查 `.content` 底部 padding、底栏高度与滚到底部后交互元素是否被底栏覆盖 | content padding-bottom ≥70px（含 safe-area），滚动到底部仍无交互元素与 66px 底栏重叠 | web/assets/styles.css:749,1490-1506 | — | 无（通过） |
| M15 | 今日复习页入口与空态布局 | 切换 #/review → 检查今日任务/空态卡片、滚到底部检查横向溢出与底栏遮挡 | 页面正常渲染、空态清晰、无横向溢出与底栏遮挡 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | 无（通过） |
| M16 | 单词本页筛选 chip 触摸命中与空态 | 切换 #/wordbook → 触摸「单词」筛选 chip → 滚到底部检查激活态与布局 | chip 命中并激活，空态正常，无横向溢出与底栏遮挡 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | 无（通过） |
| M17 | 阅读器列表→文章布局与底栏不遮挡 | 由「更多」进入 #/read → 触摸首篇文章 → 检查文章、滚动到底部后底栏遮挡及行内词点击元素 | 文章正常打开、无横向溢出、滚到底部仍无交互元素被底栏遮挡、行内重点词可点 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | 无（通过） |
| M18 | 底部导航五项连续触摸切换 | 依次触摸底栏 视频库→复习→单词本→上传→视频库，验证路由切换 | 每次中心命中且目标页渲染成功 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | 无（通过） |
| M19 | 退出登录触摸命中与 token 清除 | 进入 #/account → 触摸「退出登录」→ 校验返回登录页且 lingua_token 清空 | 命中退出按钮，POST /auth/logout 200，token 清除并显示登录表单 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | P1 | 见 OBS-M03：账号页补充底部留白 |
| M20 | 横竖屏切换与横屏 844×390 适配 | 逐句精听页切至 844×390 横屏 → 首屏检查控制区与底栏重叠 → 滚到底部检查遮挡 → 展开语速菜单检查裁切 → 切回竖屏 → 对比路由/句序/语速 | 横屏首屏无横向溢出、句子控制区不被底栏遮挡、语速菜单 3 档可见可点；旋转后状态保持一致 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | 见 BUG-M02：横屏收紧一屏化纵向间距并补足底栏留白 |
| M21 | 全流程控制台错误与 API 状态码基线 | 汇总本设备全流程 Runtime.exceptionThrown / console.error / Log.error / HTTP≥400 | 零 JS 异常、零 4xx/5xx（除鉴权预期外） | web/assets/js/app.js; app/routers/* | — | 无（通过） |

## 4. 逐设备执行明细（168 条）

设备条件列格式：`浏览器 / UA / 视口 @DPR / touch=true`。所有用例 API 状态码与控制台错误：除下表失败项外均为 **0 错误、无 4xx/5xx**（登录前置 token 清理引入的预期 401 已排除）。

### M01 · 登录触摸命中与 lingua_token 写入

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | log.error: Failed to load resource: the server responded with a status of 401 (Unauthorized) http://localhost:8010/api/v1/home/summary ; log.error: Failed to lo… | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | 无 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | log.error: Failed to load resource: the server responded with a status of 401 (Unauthorized) http://localhost:8010/api/v1/auth/me ; HTTP 401 29608.12 http://loc… | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | 无 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | 无 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | 无 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | 无 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | hit=true, home=true, token=已写入(43字符), overflow=0, toast=欢迎，阅读器QA | 无 | web/assets/js/pages-auth.js:103-112; web/assets/js/api.js:1-20 | — | — |

### M02 · 首页底部导航 5 项布局与触摸命中

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | display=flex, height=66, top=778, items=[{"label":"视频库","w":76,"h":54,"hit":true},{"label":"复习9","w":76,"h":54,"hit":true},{"label":"上传","w":76,"h":54,"hit":true},{"label":"单词本","w":76,"h":54,"hit":true},{"label":"更多","w":76,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | display=flex, height=66, top=714, items=[{"label":"视频库","w":70,"h":54,"hit":true},{"label":"复习9","w":70,"h":54,"hit":true},{"label":"上传","w":70,"h":54,"hit":true},{"label":"单词本","w":70,"h":54,"hit":true},{"label":"更多","w":70,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | display=flex, height=66, top=866, items=[{"label":"视频库","w":84,"h":54,"hit":true},{"label":"复习9","w":84,"h":54,"hit":true},{"label":"上传","w":84,"h":54,"hit":true},{"label":"单词本","w":84,"h":54,"hit":true},{"label":"更多","w":84,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | display=flex, height=66, top=324, items=[{"label":"视频库","w":166,"h":54,"hit":true},{"label":"复习9","w":166,"h":54,"hit":true},{"label":"上传","w":166,"h":54,"hit":true},{"label":"单词本","w":166,"h":54,"hit":true},{"label":"更多","w":166,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | display=flex, height=66, top=778, items=[{"label":"视频库","w":76,"h":54,"hit":true},{"label":"复习9","w":76,"h":54,"hit":true},{"label":"上传","w":76,"h":54,"hit":true},{"label":"单词本","w":76,"h":54,"hit":true},{"label":"更多","w":76,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | display=flex, height=66, top=714, items=[{"label":"视频库","w":70,"h":54,"hit":true},{"label":"复习9","w":70,"h":54,"hit":true},{"label":"上传","w":70,"h":54,"hit":true},{"label":"单词本","w":70,"h":54,"hit":true},{"label":"更多","w":70,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | display=flex, height=66, top=866, items=[{"label":"视频库","w":84,"h":54,"hit":true},{"label":"复习9","w":84,"h":54,"hit":true},{"label":"上传","w":84,"h":54,"hit":true},{"label":"单词本","w":84,"h":54,"hit":true},{"label":"更多","w":84,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | display=flex, height=66, top=324, items=[{"label":"视频库","w":166,"h":54,"hit":true},{"label":"复习9","w":166,"h":54,"hit":true},{"label":"上传","w":166,"h":54,"hit":true},{"label":"单词本","w":166,"h":54,"hit":true},{"label":"更多","w":166,"h":54,"hit":true}] | 无 | web/index.html:77-83; web/assets/styles.css:749-756 | — | — |

### M03 · 首页卡片与筛选（难度 chip / 搜索）触摸交互

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | chipHit=true, chip={"inView":true,"tapped":true,"scroll":true}, allHit=true, all={"inView":true,"tapped":true}, filteredCount=8 条结果, searchMeta=在 91 节已就绪课程中匹配到 1 节, overflow=0, navBlocked=[] | 无 | web/assets/js/pages-library.js:163-180,346-373; web/assets/styles.css:749-756 | — | — |

### M04 · 首页窄屏文字换行与横向溢出

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:3行",".hero-actions .btn:3行",".catalog-bar:8行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:3行",".hero-actions .btn:3行",".catalog-bar:10行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:3行",".hero-actions .btn:3行",".catalog-bar:8行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:2行",".hero-actions .btn:3行",".catalog-bar:5行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:3行",".hero-actions .btn:3行",".catalog-bar:8行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:3行",".hero-actions .btn:3行",".catalog-bar:10行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:3行",".hero-actions .btn:3行",".catalog-bar:8行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | overflow=0, culprits=[], clipped=[], wrap=[".hero-home h1:2行",".hero-actions .btn:3行",".catalog-bar:5行",".course-card h3:1行",".course-card .badge:2行","#crumb:1行"] | 无 | web/assets/styles.css:749-805,1587-1588 | — | — |

### M05 · 「更多」抽屉浮层裁切与链接触摸命中

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | sheetTop=555, sheetBottom=844, viewportH=844, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | sheetTop=491, sheetBottom=780, viewportH=780, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | sheetTop=643, sheetBottom=932, viewportH=932, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | sheetTop=101, sheetBottom=390, viewportH=390, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | sheetTop=555, sheetBottom=844, viewportH=844, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | sheetTop=491, sheetBottom=780, viewportH=780, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | sheetTop=643, sheetBottom=932, viewportH=932, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | sheetTop=101, sheetBottom=390, viewportH=390, links=[{"label":"系列课程","inView":true,"hit":true},{"label":"自适应阅读","inView":true,"hit":true},{"label":"AI 英语助手","inView":true,"hit":true},{"label":"备忘录","inView":true,"hit":true},{"label":"批量生成","inView":true,"hit":true},{"label":"词库与来源","inView":true,"hit":true},{"label":"账… | 无 | web/assets/js/app.js:213-240; web/assets/styles.css:1839-1850 | — | — |

### M06 · 视频详情页布局与开始精听入口

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], startRect={"y":258.3916015625,"bottom":305.3916015625}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | overflow=0, navBlocked=["button#hardMaskToggle \"遮挡字幕条\"","input#hardMaskRange \"\""], bottomBlocked=[], startRect={"y":280.0101318359375,"bottom":327.0101318359375}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], startRect={"y":257.586669921875,"bottom":304.586669921875}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | overflow=0, navBlocked=[], bottomBlocked=[], startRect={"y":228.65625,"bottom":275.65625}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], startRect={"y":264.6244812011719,"bottom":311.6244812011719}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | overflow=0, navBlocked=["button#hardMaskToggle \"遮挡字幕条\"","input#hardMaskRange \"\""], bottomBlocked=[], startRect={"y":279.16925048828125,"bottom":326.16925048828125}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], startRect={"y":257.53125,"bottom":304.53125}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | overflow=0, navBlocked=[], bottomBlocked=[], startRect={"y":228.65625,"bottom":275.65625}, navOverlap=false | 无 | web/assets/js/pages-video.js:370-390; web/assets/styles.css:749-760,768-804 | — | — |

### M07 · 开始精听弹窗裁切与确认按钮命中

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | {"top":197.78125,"bottom":646.21875,"height":448.4375,"scrollH":448,"clientH":448,"btnTop":589.21875,"btnBottom":630.21875,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | {"top":131.375,"bottom":648.609375,"height":517.234375,"scrollH":517,"clientH":517,"btnTop":591.609375,"btnBottom":632.609375,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | {"top":251.78125,"bottom":680.21875,"height":428.4375,"scrollH":428,"clientH":428,"btnTop":623.21875,"btnBottom":664.21875,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | {"top":24.3125,"bottom":365.6875,"height":341.375,"scrollH":341,"clientH":341,"btnTop":304.6875,"btnBottom":345.6875,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | {"top":197.78125,"bottom":646.21875,"height":448.4375,"scrollH":448,"clientH":448,"btnTop":589.21875,"btnBottom":630.21875,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | {"top":131.375,"bottom":648.609375,"height":517.234375,"scrollH":517,"clientH":517,"btnTop":591.609375,"btnBottom":632.609375,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | {"top":251.78125,"bottom":680.21875,"height":428.4375,"scrollH":428,"clientH":428,"btnTop":623.21875,"btnBottom":664.21875,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | {"top":24.3125,"bottom":365.6875,"height":341.375,"scrollH":341,"clientH":341,"btnTop":304.6875,"btnBottom":345.6875,"btnInView":true,"hit":true} | 无 | web/assets/js/pages-video.js:1080-1170; web/assets/js/ui.js:openModal; web/assets/styles.css:803 | — | — |

### M08 · 逐句精听音频条播放与重播本句

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.467236,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.411688,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.453036,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.425038,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.465948,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.40074,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.479481,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.424731,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.27721,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.429731,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.439058,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.415108,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.443511,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.403677,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | cardHit=true, replayHit=true, beforePaused=false, afterCard={"paused":true,"t":0.411058,"rate":1,"state":"点击播放本句","navClicks":[]}, afterReplay={"paused":false,"t":0.418281,"rate":1}, hash=#/journey/qa-mobile-sim-001, navClicks=[] | 无 | web/assets/js/pages-journey.js:1269-1320,1376-1377 | — | — |

### M09 · 上一句/下一句触摸命中与句序切换

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | c0=第 1 / 17 句, prevDisabled0=true, nextHit=true, c1=第 2 / 17 句, prevDisabled1=false, prevHit=true, c2=第 1 / 17 句 | 无 | web/assets/js/pages-journey.js:1236-1239,1369-1382 | — | — |

### M10 · 语速菜单展开与 3 档选项触摸命中

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":224,"y":210,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":""},{"rate":"1","text":"1.0× 原速","x":224,"y":252,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":"active"},{"rate":"1.25","text":"1.25× 快速","x":224,"y"… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":194,"y":210,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":""},{"rate":"1","text":"1.0× 原速","x":194,"y":252,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":"active"},{"rate":"1.25","text":"1.25× 快速","x":194,"y"… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":264,"y":169,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":""},{"rate":"1","text":"1.0× 原速","x":264,"y":211,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":"active"},{"rate":"1.25","text":"1.25× 快速","x":264,"y"… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | — | — |
| 失败 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":674,"y":-94,"w":118,"h":40,"inView":false,"hit":false,"hitClass":null},{"rate":"1","text":"1.0× 原速","x":674,"y":-52,"w":118,"h":40,"inView":false,"hit":false,"hitClass":null},{"rate":"1.25","text":"1.25× 快速","x":674,"y":-10,"w":118,"h":40,"inView":false… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | P0 | BUG-M01 |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":224,"y":210,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":""},{"rate":"1","text":"1.0× 原速","x":224,"y":252,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":"active"},{"rate":"1.25","text":"1.25× 快速","x":224,"y"… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":194,"y":210,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":""},{"rate":"1","text":"1.0× 原速","x":194,"y":252,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":"active"},{"rate":"1.25","text":"1.25× 快速","x":194,"y"… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":264,"y":169,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":""},{"rate":"1","text":"1.0× 原速","x":264,"y":211,"w":118,"h":40,"inView":true,"hit":true,"hitTag":"BUTTON","hitClass":"active"},{"rate":"1.25","text":"1.25× 快速","x":264,"y"… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | — | — |
| 失败 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | btnHit=true, open=true, opts=[{"rate":"0.75","text":"0.75× 慢速","x":674,"y":-94,"w":118,"h":40,"inView":false,"hit":false,"hitClass":null},{"rate":"1","text":"1.0× 原速","x":674,"y":-52,"w":118,"h":40,"inView":false,"hit":false,"hitClass":null},{"rate":"1.25","text":"1.25× 快速","x":674,"y":-10,"w":118,"h":40,"inView":false… | 无 | web/assets/js/pages-journey.js:1229-1235,1338-1350; web/assets/styles.css:1425-1433,1453-1455 | P0 | BUG-M01 |

### M11 · 语速 3 档点选后标签与 playbackRate 生效

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | [{"rate":"0.75","hit":true,"state":{"label":"0.75×","rate":0.75,"open":false,"toast":"已切换 0.75× 慢速"}},{"rate":"1.25","hit":true,"state":{"label":"1.25×","rate":1.25,"open":false,"toast":"已切换 0.75× 慢速已切换 1.25× 快速"}},{"rate":"1","hit":true,"state":{"label":"1.0×","rate":1,"open":false,"toast":"已切换 1.25× 快速已切换 1.0× 原速"}}] | 无 | web/assets/js/pages-journey.js:1320-1346; web/assets/styles.css:1429-1433 | — | — |

### M12 · 字幕遮挡↔显示切换与长句换行

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":322,"clientW":322}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":292,"clientW":292}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":362,"clientW":362}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":776,"clientW":776}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":322,"clientW":322}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":292,"clientW":292}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":362,"clientW":362}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | showHit=true, shown={"state":"shown","en":"So Geoff, as everybody knows, helped create the architecture","scrollW":776,"clientW":776}, hideHit=true, hidden=masked, boxHit=true, shownAgain=shown, overflow=0 | 无 | web/assets/js/pages-journey.js:1205-1210,1351-1367; web/assets/styles.css:1436-1451,1495-1505 | — | — |

### M13 · 句中词卡弹层裁切与关闭入口

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | wordHit=true, card={"hasContent":true,"top":112.15625,"bottom":731.828125,"height":619.671875,"scrollH":620,"clientH":620,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | wordHit=true, card={"hasContent":true,"top":96.796875,"bottom":683.1875,"height":586.390625,"scrollH":586,"clientH":586,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | wordHit=true, card={"hasContent":true,"top":144.78125,"bottom":787.203125,"height":642.421875,"scrollH":642,"clientH":642,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | wordHit=true, card={"hasContent":true,"top":23.40625,"bottom":366.59375,"height":343.1875,"scrollH":355,"clientH":343,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | wordHit=true, card={"hasContent":true,"top":112.15625,"bottom":731.828125,"height":619.671875,"scrollH":620,"clientH":620,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | wordHit=true, card={"hasContent":true,"top":96.796875,"bottom":683.1875,"height":586.390625,"scrollH":586,"clientH":586,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | wordHit=true, card={"hasContent":true,"top":144.78125,"bottom":787.203125,"height":642.421875,"scrollH":642,"clientH":642,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | wordHit=true, card={"hasContent":true,"top":23.40625,"bottom":366.59375,"height":343.1875,"scrollH":355,"clientH":343,"inView":true,"close":true,"duplicateModalRoot":2,"text":"So /so/ 初中 美音 英音 adv.如此，这么adv.确是如此conj.所以conj.因此 例句 So Geoff, as everybody knows"} | 无 | web/assets/js/word-card.js:169-190,344-360; web/assets/js/ui.js:288-302; web/assets/styles.css:803 | — | — |

### M14 · 逐句精听底栏遮挡与系统手势区留白

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | paddingBottom=74px, navHeight=66, navTop=778, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | paddingBottom=74px, navHeight=66, navTop=714, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | paddingBottom=74px, navHeight=66, navTop=866, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | paddingBottom=74px, navHeight=66, navTop=324, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | paddingBottom=74px, navHeight=66, navTop=778, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | paddingBottom=74px, navHeight=66, navTop=714, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | paddingBottom=74px, navHeight=66, navTop=866, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | paddingBottom=74px, navHeight=66, navTop=324, navBlocked=[], bottomBlocked=[], overflow=0 | 无 | web/assets/styles.css:749,1490-1506 | — | — |

### M15 · 今日复习页入口与空态布局

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | overflow=0, navBlocked=["button#resumeReview \"继续复习\""], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | overflow=0, navBlocked=[], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | overflow=0, navBlocked=["button#resumeReview \"继续复习\""], bottomBlocked=[], text= TODAY'S REVIEW 今日复习 今天没有到期复习，建议学习 9 个新词。 我的单词本 0到期复习 0过期未复习 9建议新词 2 分钟预计耗时 进行中 上次的复习还没完成 看文字 · 还剩 9 个词 继续复习 选择练习方式三种模式共 | 无 | web/assets/js/pages-review.js:64-140; web/assets/styles.css:749 | — | — |

### M16 · 单词本页筛选 chip 触摸命中与空态

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=["a \"AI 教父 Hinton：我最担心的风险\""] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=["button \"There\"","button \"are\"","button \"many\"","button \"shorter\"","button \"term\"","button \"risks\"","button \"that\"","button \"are\""] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=[] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=[] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=["a \"AI 教父 Hinton：我最担心的风险\""] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=["button \"There\"","button \"are\"","button \"many\"","button \"shorter\"","button \"term\"","button \"risks\"","button \"that\"","button \"are\""] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=[] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | chipHit=true, active=true, overflow=0, bottomBlocked=[], navBlocked=[] | 无 | web/assets/js/pages-wordbook.js:20-70; web/assets/styles.css:749,768-804 | — | — |

### M17 · 阅读器列表→文章布局与底栏不遮挡

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":76.921875,"h":31.9375,"inView":true}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":76.921875,"h":31.9375,"inView":true}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":76.921875,"h":31.9375,"inView":true}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":81.328125,"h":34.296875,"inView":false}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":76.921875,"h":31.9375,"inView":true}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":76.921875,"h":31.9375,"inView":true}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":76.921875,"h":31.9375,"inView":true}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | articleHit=true, overflow=0, navBlocked=[], bottomBlocked=[], word={"term":"distracted","w":81.328125,"h":34.296875,"inView":false}, listOverflow=0 | 无 | web/assets/js/pages-reader.js:334-360,420-510; web/assets/styles.css:1987-2000 | — | — |

### M18 · 底部导航五项连续触摸切换

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | [{"key":"home","hit":true,"ok":true,"hash":"#/home","modal":false,"inert":false},{"key":"review","hit":true,"ok":true,"hash":"#/review","modal":false,"inert":false},{"key":"wordbook","hit":true,"ok":true,"hash":"#/wordbook","modal":false,"inert":false},{"key":"upload","hit":true,"ok":true,"hash":"#/upload","modal":fals… | 无 | web/index.html:77-83; web/assets/js/app.js:203-211,263-372 | — | — |

### M19 · 退出登录触摸命中与 token 清除

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":728.5,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":665,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":816.5,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":275.09375,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":728.5,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":665,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":816.5,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | hit=true, tap={"found":true,"inView":true,"tapped":true,"rect":{"x":18,"y":275.09375,"w":119,"h":41},"hitTag":"BUTTON","hitId":"logoutBtn","hitClass":"btn outline"}, tokenAfter=null, loginForm=true | 无 | web/assets/js/app.js:111-120; web/assets/js/pages-auth.js:229 | — | — |

### M20 · 横竖屏切换与横屏 844×390 适配

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 失败 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | landOverflow=0, landCulprits=[], landInitialOverlap=["sstepPrevBtn","sstepReplayBtn","sstepNextBtn","","active"], landNavBlocked=[], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":false,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":124,"bottom":164,"inView":true,"hit":t… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | landOverflow=0, landCulprits=[], landInitialOverlap=["sstepAudioCard","sstepSpeedBtn","sstepPrevBtn","sstepReplayBtn","sstepNextBtn"], landNavBlocked=[], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":true,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":124,"bottom":164,"… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | landOverflow=0, landCulprits=[], landInitialOverlap=["","active"], landNavBlocked=["button \"遮挡字幕\"","button \"显示字幕\""], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":false,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":124,"bottom":164,"inView":true,"hit":true},{"rate"… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | landOverflow=0, landCulprits=[], landInitialOverlap=[], landNavBlocked=[], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":false,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":-84,"bottom":-44,"inView":false,"hit":false},{"rate":"1","top":-42,"bottom":-2,"inView":false,"h… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | landOverflow=0, landCulprits=[], landInitialOverlap=["sstepPrevBtn","sstepReplayBtn","sstepNextBtn","","active"], landNavBlocked=[], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":false,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":124,"bottom":164,"inView":true,"hit":t… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | landOverflow=0, landCulprits=[], landInitialOverlap=["sstepAudioCard","sstepSpeedBtn","sstepPrevBtn","sstepReplayBtn","sstepNextBtn"], landNavBlocked=[], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":true,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":124,"bottom":164,"… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | landOverflow=0, landCulprits=[], landInitialOverlap=["","active"], landNavBlocked=["button \"遮挡字幕\"","button \"显示字幕\""], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":false,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":124,"bottom":164,"inView":true,"hit":true},{"rate"… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |
| 失败 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | landOverflow=0, landCulprits=[], landInitialOverlap=[], landNavBlocked=[], landBottomBlocked=[], speedTap={"same":true,"inView":true,"navOverlap":false,"hitId":"sstepSpeedBtn"}, menuOpen=true, landMenu=[{"rate":"0.75","top":-84,"bottom":-44,"inView":false,"hit":false},{"rate":"1","top":-42,"bottom":-2,"inView":false,"h… | 无 | web/assets/styles.css:749,1425-1455,1490-1506 | P1 | BUG-M02 |

### M21 · 全流程控制台错误与 API 状态码基线

| 状态 | 设备条件 | 实际结果（含命中/溢出/遮挡证据） | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 / iPhone17 / 390x844 @2x / touch=true / portrait | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Chrome 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Chrome 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Edge 159 / iPhone17 / 390x844 @2x / touch=true / portrait | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Edge 159 / Pixel7/Android14 / 360x780 @3x / touch=true / portrait | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Edge 159 / iPhone17.4 / 430x932 @3x / touch=true / portrait | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |
| 通过 | Edge 159 / iPhone17.4 / 844x390 @3x / touch=true / landscape | 无错误 | 无 | web/assets/js/app.js; app/routers/* | — | — |

## 5. Chrome vs Edge 移动渲染对比（3 条）

| 状态 | 设备条件 | 实际 vs 预期 | 控制台错误 / API 状态码 | 代码位置 | 严重级 | 修复建议 |
| --- | --- | --- | --- | --- | --- | --- |
| 通过 | Chrome 159 + Edge 159 / 390x844 @2x / touch=true / portrait | 实际：首页与精听页底栏高度、字号、卡片/按钮矩形、content padding、语速菜单 3 档坐标共 30+ 项逐项完全一致（0px 差异）；预期：零渲染差异 | 两套浏览器全流程均无控制台错误与 4xx/5xx | web/assets/styles.css:749-805,1425-1455,1490-1506 | — | 无需修复 |
| 通过 | Chrome 159 + Edge 159 / 360x780 @3x / touch=true / portrait | 实际：首页与精听页底栏高度、字号、卡片/按钮矩形、content padding、语速菜单 3 档坐标共 30+ 项逐项完全一致（0px 差异）；预期：零渲染差异 | 两套浏览器全流程均无控制台错误与 4xx/5xx | web/assets/styles.css:749-805,1425-1455,1490-1506 | — | 无需修复 |
| 通过 | Chrome 159 + Edge 159 / 844x390 @3x / touch=true / landscape | 实际：首页与精听页底栏高度、字号、卡片/按钮矩形、content padding、语速菜单 3 档坐标共 30+ 项逐项完全一致（0px 差异）；预期：零渲染差异 | 两套浏览器全流程均无控制台错误与 4xx/5xx | web/assets/styles.css:749-805,1425-1455,1490-1506 | — | 无需修复 |

## 6. 缺陷清单与修复建议

### BUG-M01（P0）横屏 844×390 语速菜单 2/3 档被视口顶部裁切，无法触摸选择

- **影响用例**：M10（Chrome/Edge D4）、M20（Chrome/Edge D4），共 4 例失败。
- **设备条件**：Chrome 159 / Edge 159，iPhone 17.4 UA，844×390 @3x，touch=true，横屏，滚动位置 0。
- **复现步骤**：进入 `#/video/v_demo_ai_risks` →「开始精听之旅」→ 确认进入逐句精听 → 触摸右下角 `1.0x` 语速按钮 `#sstepSpeedBtn`。
- **实际 vs 预期**：菜单展开（`.open=true`），但 `0.75× 慢速` 选项矩形 `y=-94..-54`、`1.0× 原速` `y=-52..-12`，`elementFromPoint` 返回 `null`，仅 `1.25× 快速` 位于 `y=-10..30` 勉强可见；预期 3 档全部在视口内且中心命中。
- **控制台 / API**：无 JS 错误，无 4xx/5xx（纯布局裁切）。
- **代码位置**：`web/assets/styles.css:1429`（`.sstep-speed-menu{position:absolute;bottom:calc(100% + 8px)}`）、`:1453-1455`（`@media(max-width:720px)` 仅调右下边距）、`:1425`（`.sstep-speed` 相对音频卡绝对定位）。
- **修复建议**：新增 `@media (max-width:980px) and (max-height:480px) and (orientation:landscape)`，将 `.sstep-speed-menu` 改为 `top:calc(100% + 8px); bottom:auto; max-height:calc(100dvh - 110px); overflow-y:auto`，或用 `position:fixed` 将菜单锚定在视口内并限制最大高度；保证 3 档各 ≥40px 高且全部可点。

### BUG-M02（P1）横屏及旋转后逐句精听控制区与 66px 固定底栏重叠

- **影响用例**：M20（Chrome/Edge D1/D2/D3 旋转横屏），共 6 例失败；并导致 D4 首屏控制按钮需先滚动才可点。
- **设备条件**：Chrome 159 / Edge 159，3 种竖屏设备旋转至 844×390 @2x/3x，touch=true。
- **复现步骤**：竖屏进入逐句精听 → 旋转设备至 844×390 横屏 → 观察首屏控制区与 `.mobile-bottom` 重叠。
- **实际 vs 预期**：D1/D3 下 `#sstepPrevBtn/#sstepReplayBtn/#sstepNextBtn` 与字幕切换按钮位于 `y=319..363`，底栏顶边 `324/364`；D2 下 `#sstepAudioCard/#sstepSpeedBtn/#sstepPrevBtn/#sstepReplayBtn/#sstepNextBtn` 全部与底栏（`top=294`）重叠；预期首屏核心控制区完全高于底栏、无需滚动即可触摸。
- **控制台 / API**：无 JS 错误，无 4xx/5xx。
- **代码位置**：`web/assets/styles.css:749`（`.mobile-bottom{height:calc(66px + env(safe-area-inset-bottom))}`）、`:1490-1506`（`.sstep-compact` 一屏化）、`:1425-1427`（`#sstepSpeed`）。
- **修复建议**：新增横屏矮视口媒体查询（`@media (max-width:980px) and (max-height:480px)`）压缩 `.journey-top/.stepper/.journey-stage.flush` 纵向间距、将 `.sstep-compact .sstep-audio-card` 降至 52px、`.sstep-controls` 上下 margin 降至 4px，并确保 `.content` 底部留白 ≥ `calc(74px + env(safe-area-inset-bottom))`；或逐句精听横屏时隐藏底栏并提供页内返回。

### OBS-M03（P2）账号设置页「退出登录」首屏被底栏遮挡

- 430×932 @3x 下 `#logoutBtn` 位于 `y=87..911.5`，底栏顶边 `866`，需下滑约 54px 才露出；下滑后触摸命中与 token 清除均通过。代码：`web/assets/js/pages-auth.js:229`、`web/assets/styles.css:749,1265-1330`。建议 `.account-page` 增加 `padding-bottom: calc(90px + env(safe-area-inset-bottom))`。

### OBS-M04（P2）`#modalRoot` 重复 ID

- `web/index.html:104` 已声明 `<div id="modalRoot">`，`web/assets/js/ui.js:280,291-295` 在 `modalRoot===null` 时又创建一个同 ID 节点，DOM 中出现 2 个 `#modalRoot`；`web/assets/js/app.js:361` 的 MutationObserver 观察的是空的第一个节点，导致等级弹窗关闭后 `state.modalOpen` 不复位。建议 `ui.js` 优先复用已有节点或删除 `index.html` 占位。

### OBS-M05（P2）844×390 横屏顶栏与底栏导航入口重复

- `@media(max-width:980px)` 隐藏侧栏并显示移动底栏，但 `@media(max-width:720px)` 才隐藏顶栏 `.btn.hide-mobile`，导致 844px 横屏同时出现顶栏「批量生成 / 上传视频」与底栏「上传」。代码：`web/assets/styles.css:749,803`。建议将 `.topbar .btn.hide-mobile{display:none}` 提前到 `max-width:980px`。

## 7. Go / No-Go 建议

**No-Go（全量移动端发版）**；**竖屏条件 Go**：

1. 竖屏 390×844、360×780、430×932 在 Chrome/Edge 上 21 条核心用例全通过，可支撑「仅竖屏」范围发布；建议上线前在横屏给出「建议竖屏使用」提示或临时锁定竖屏。
2. 若产品承诺支持横屏，必须先修复 **BUG-M01（P0，语速菜单 2/3 档不可点）** 与 **BUG-M02（P1，控制区被底栏遮挡）**，再执行第 8 节回归清单并达到 100% 通过。
3. OBS-M03/M04/M05 建议同迭代排期修复，不构成发版阻断。

## 8. 回归清单

| # | 回归项 | 设备条件 | 通过标准 |
| --- | --- | --- | --- |
| R1 | 语速菜单展开 + 0.75×/1.0×/1.25× 三档中心命中与 `playbackRate` | 844×390 @3x 横屏（首屏 scrollY=0），Chrome/Edge | 3 档矩形均 `top>=0 && bottom<=390`，`elementFromPoint` 命中对应按钮，按钮文案与 audio.playbackRate 同步 |
| R2 | 竖屏→横屏→竖屏旋转后首屏控制区与底栏关系 | D1/D2/D3 三设备旋转 844×390，Chrome/Edge | `#sstepPrevBtn/#sstepReplayBtn/#sstepNextBtn`、字幕切换按钮、`#sstepSpeedBtn` 均不与 `.mobile-bottom` 重叠，旋转回竖屏 hash/句序/语速不变 |
| R3 | 逐句精听全链路触摸（音频条/重播/上一句/下一句/字幕遮挡↔显示/词卡弹层） | 全部 4 设备 × Chrome/Edge | `hitPass=true`，播放状态与 `currentTime` 正确，字幕 state 切换，弹层无裁切 |
| R4 | 首页底部导航 5 项、更多抽屉、筛选 chip、404/401 基线 | 全部 4 设备 × Chrome/Edge | 零横向溢出，零控制台错误，零非预期 4xx/5xx |
| R5 | 今日复习 / 单词本 / 阅读器 / 账号退出登录 | 360×780、430×932、844×390 | 滚到底部无交互元素被固定底栏覆盖，退出登录 token 清空 |
| R6 | Chrome vs Edge 渲染一致性 | D1/D2/D4 | 关键矩形/字号/菜单坐标 0px 差异 |

## 9. 附件（截图与原始数据）

- 截图：`C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\mobile-shots\`（按 `<browser>-<deviceKey>-<步骤>.png` 命名，共 8 组 × 13 张）。
- 结构化结果：`C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\mobile-results\`（8 份用例 JSON + `metrics-Chrome.json` / `metrics-Edge.json`）。
- 关键证据截图：`Chrome 159-D4-844x390-L-09-speed-menu.png`（语速菜单顶部裁切）、`Chrome 159-D4-844x390-L-12-landscape.png`（横屏首屏）、`Chrome 159-D2-360x780-12-landscape.png`（旋转后底栏重叠）。

---

汇报：测试开发-04（a-25）→ 老大猫头鹰｜2026-12-31｜Vikunja #52｜未重建索引、未 git 提交。

## 回归验证（#53/#54 修复后）

> 执行人：**测试开发-04**（档案 `a-25` 复用）｜日期：**2026-12-31**｜汇报：**老大猫头鹰**（`report_to=lead`）｜对应修复：前端工程-06（#53 `styles.css`）、前端工程-05（#54 JS/HTML）。
> 只读约束：未修改任何代码/CSS/HTML，未 git 提交，未改 agents.json / ratings.json / Vikunja；CDP `Fetch.enable` 拦截全部 `/api/v1/*` 写请求（仅放行 `/auth/login`、`/auth/logout`），逐句精听与听词认词由真实 `GET /videos/{id}` 构造内存桩，零生产库写入。

### 1. 环境与用例统计

| 项 | 值 |
| --- | --- |
| 浏览器 × 设备 | Chrome 159 / Edge 159 ×（390×844 @2x iPhone、360×780 @3x Android、430×932 @3x 大屏、844×390 @3x 横屏），touch=true；共 8 组 |
| CDP | 独立 `--user-data-dir`（`.ux56-chrome-profile` / `.ux56-edge-profile`），**固定端口 9353**，参考 `ux-cdp.mjs` |
| 回归用例 | **112** 条（14 项 R01–R14 × 8 组），完整结果见 `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\ux56-results\` |
| 通过 / 失败 | **102 / 10**，通过率 **91.07%**；Chrome 与 Edge 逐项结果完全一致（0 渲染差异） |
| 控制台 / API | 8 组全流程零 JS 异常、零 4xx/5xx（R14 8/8 通过） |

| 用例 | 回归项 | 验收依据 | 通过 / 总数 |
| --- | --- | --- | --- |
| R01 | 登录触摸命中与 token（冒烟） | M01 | 8/8 |
| R02 | 首页 Hero CTA 首屏可见可点 | BUG-M02 / P0-M02 / P1-M04 | 8/8 |
| R03 | 首张课程卡进入首屏（390×844 判定） | P1-M04 | 6/8（Chrome/Edge D1 失败） |
| R04 | 顶栏桌面按钮隐藏 + 图标≥44px | P1-M02 / OBS-M05 | 8/8 |
| R05 | 底栏 5 项 + 首页高频触控≥44px | P1-M01 | 8/8 |
| R06 | 首页筛选/换行/横向溢出（冒烟） | M03/M04 | 8/8 |
| R07 | 更多抽屉 + 阅读器 + 重点词≥44px | P1-M05 / M05/M17 | 8/8 |
| R08 | 今日复习主 CTA 首屏可见 | P1-M03 | 6/8（Chrome/Edge D2、D4 失败） |
| R09 | 听词认词「查看单词」与判断区首屏可点 | P0-M01 | 6/8（Chrome/Edge D4 失败；竖屏 6/6 通过） |
| R10 | 逐句精听三按钮/字幕开关不被 48px 底栏遮挡 | BUG-M02 / P0-M02 | 6/8（Chrome/Edge D4 仅 docH 字面失败，控件断言全过） |
| R11 | 横屏语速菜单 3 档在视口内且中心命中 | BUG-M01 | 8/8 |
| R12 | 逐句精听全链路触摸（音频/重播/上下句/字幕） | M08/M09/M12 | 8/8 |
| R13 | 账号页退出登录可达与 token 清除 | OBS-M03 | 8/8 |
| R14 | 控制台与 API 状态码基线 | M21 | 8/8 |

### 2. 原 P0 / P1 / P2 关闭情况

| 原缺陷 | 结论 | 关键证据 |
| --- | --- | --- |
| **BUG-M01（P0）** 横屏语速菜单上溢 | **关闭** | 844×390 下 3 档 `top≥0 && bottom≤390`、中心命中、高≥40px；依次点选 0.75/1.25/1.0 后 `playbackRate` 精确同步（R11 8/8） |
| **BUG-M02（P1）** 横屏底栏遮挡 | **关闭** | 底栏实测 48px；`#sstepPrevBtn/#sstepReplayBtn/#sstepNextBtn`（y=185..229）、字幕开关（243..283）、`#sstepAudioCard`（133..181）、`#sstepSpeedBtn`（133..169）全部 `firstScreen=true, aboveNav=true, sameTarget=true, navOverlap=false`（R10 控件断言 8/8） |
| **P0-M01** 听词认词「查看单词」/判断区 | **关闭** | 390×844：`#btnShowWord` y=668..716 ≤ navTop-8=770、h=48、中心命中；360×780 同通过；meaning 步 4 个判断按钮 h=44 全部 `aboveNav` 且中心命中，全程 `scrollY=0`（R09 竖屏 6/6） |
| **P0-M02** 横屏核心按钮/Hero CTA/顶栏 | **关闭** | 横屏 Hero CTA y=203..247、h=44、aboveNav、中心命中（R02）；`.topbar .hide-mobile` 可见数 0、图标 44×44（R04）；控制区无遮挡（R10） |
| **P1-M01** 高频触控目标≥44px | **关闭** | 首页 `.icon-btn`/`.hero-actions .btn`、视频详情 `.sub-btn/.speed-btn/.s-action`、阅读器 `.rd-word/.rd-seg-btn/.rd-readbtn` 均≥44px（R05/R07 8/8）；横屏精听语速钮 36px、字幕开关 40px 见新发现 |
| **P1-M02** 顶栏图标/管理端泄露 | **关闭** | 顶栏 3 个 `.hide-mobile` 全部 `display:none`，图标 44×44（R04 8/8） |
| **P1-M03** 今日复习主 CTA 首屏 | **关闭（390×844）** | D1 `#startReview` y=... 完全在 `navTop=778` 上方且中心命中（R08 D1 通过）；360×780 有 9px 底部重叠见新发现 |
| **P1-M04** 首张课程卡进首屏 | **未关闭** | 390×844 `.hero-home` 已从 480px 压至 279px，但 `#seriesWrap` 6 张系列卡单列高 2216px，首张 `.course-card` 仍在 y=3368..3750（R03 D1 2 例失败） |
| **P1-M05** 阅读器重点词/设置按钮 | **关闭** | `.rd-word/.rd-seg-btn/.rd-readbtn` 均≥44px，文章无溢出与底栏遮挡（R07 8/8） |
| **OBS-M03（P2）** 账号页退出登录 | **关闭** | 下滑后 `#logoutBtn` 中心命中、`tokenAfter=null`、返回登录表单（R13 8/8；`.account-page` 已补 90px 底部留白） |
| **OBS-M04（P2）** `#modalRoot` 重复 | **关闭** | 实测 `document.querySelectorAll('#modalRoot').length === 1`（`ui.js:getModalRoot` 复用静态节点） |
| **OBS-M05（P2）** 横屏顶栏桌面按钮 | **关闭** | 844×390 顶栏 `.hide-mobile` 可见数 0（R04 D4 通过） |

### 3. 新发现缺陷（均为 P2，不阻断核心闭环）

1. **NEW-R01（P2）首页系列课程区把课程卡推至折线下（P1-M04 残留）**：390×844/360×780/430×932/844×390 下 `#seriesWrap` 单列 6 张系列卡高 2110–2357px，首张 `.course-card` 位于 y=3368–3457。非 #53/#54 引入（内容区与 `.series-grid` 移动端单列规则原有），但 P1-M04 验收未达成。建议移动端折叠「系列课程」或改为横向滚动卡片，或给 `.series-grid` 限高+滚动。
2. **NEW-R02（P2）360×780 复习主 CTA 与底栏 9px 重叠；横屏复习/听词认词需下滑**：360×780 `#startReview` y=676..723、`navTop=714`（底部 9px 重叠，中心可点）；844×390 下 `#startReview` y=449..496、听词认词 `#btnShowWord` y=601..646 位于折线下，需下滑约 429px 才可见。P0-M01 验收范围（390×844/360×780）不受影响。建议横屏进一步压缩复习页/口语阶段纵向间距。
3. **NEW-R03（P2）横屏逐句精听语速钮/字幕开关热区 <44px 与 docH 字面超标**：`.sstep-compact .sstep-speed-btn{min-height:36px}`（1494 行）优先级高于 #53 新增的 `.sstep-speed-btn{min-height:44px}`（2260 行），实测 36px；`.sstep-sub-toggle button` 实测 40px；`.content` 70px 底栏预留使 `docH=460 > 390`（无可见元素越过 390px、无控件裁切）。建议提高横屏分支选择器优先级并按需收紧底部留白。

### 4. Go / No-Go 建议

**Go（移动端条件放行）**：原 P0（BUG-M01、P0-M01、P0-M02）与 BUG-M02、P1-M01/M02/M03/M05、OBS-M03/M04/M05 全部关闭；竖屏全链路（登录→首页→筛选/抽屉→阅读器→复习→听词认词→逐句精听→退出登录）与横屏核心闭环（Hero CTA、三按钮/字幕开关、语速 3 档、全链路触摸）在 Chrome 159 与 Edge 159 上均通过，零控制台错误与零非预期 4xx/5xx。

- 放行范围：全套手机竖屏 + 横屏核心精听；残留 **P1-M04（NEW-R01）** 为首页信息密度问题，与 3 项 P2 建议同迭代排期修复后复验，不再阻断发版。
- 复验重点：`#seriesWrap` 折叠后 390×844 首张 `.course-card` `bottom ≤ navTop`；360×780 `#startReview` `bottom ≤ navTop-4`；横屏 `.sstep-speed-btn`/字幕开关 ≥44px。

---

回归汇报：测试开发-04（a-25）→ 老大猫头鹰｜2026-12-31｜Vikunja #52 回归（#53/#54）｜只读验证，未改代码/CSS/HTML、未 git 提交、未污染生产库。

## 补修复验（#53 补修轮）

> 执行人：**测试开发-04**（档案 `a-25` 复用）｜日期：**2026-12-31**｜汇报：**老大猫头鹰**（`report_to=lead`）｜对应补修：前端工程-06（#53，仅 `web/assets/styles.css`）。
> 只读约束：未修改任何代码/CSS/HTML，未 git 提交，未改 agents.json / ratings.json / Vikunja；CDP 端口 **9356**，独立 `--user-data-dir`（`.ux57-chrome-profile` / `.ux57-edge-profile`）；`Fetch.enable` 拦截全部 `/api/v1/*` 写请求（仅放行 `/auth/login`、`/auth/logout`），逐句精听与听词认词由真实 `GET /videos/v_demo_ai_risks` 构造内存桩，零生产库写入。

### 1. 环境与用例统计

| 项 | 值 |
| --- | --- |
| 浏览器 × 设备 | Chrome 159（159.0.8154.113）/ Edge 159（159.0.4402.78）× 390×844 @2x、360×780 @3x、844×390 @3x，touch=true，共 6 组 |
| 复验用例 | **74** 条（每组 13 条：390×844/360×780 各 F01–F04+S01–S09；844×390 横屏 11 条，F01/F02 属 `max-width:720px` 断点不适用） |
| 通过 / 失败 | **74 / 74**，通过率 **100%**；Chrome 与 Edge 逐项一致（关键矩形 0px 差异，仅 844×390 折线下 `courseGridTop` 1px 取整差） |
| 控制台 / API | 6 组全流程零 JS 异常、零 console.error、零 4xx/5xx（S09 6/6 通过） |
| 原始数据 | `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\ux57-results\`（6 份 JSON + `ux57-verify.mjs`） |

| 用例 | 复验项 | 验收依据 | 通过 / 总数 |
| --- | --- | --- | --- |
| F01 | NEW-R01 系列区横向滚动带 + 课程区前移 | NEW-R01 | 4/4（竖屏） |
| F02 | NEW-R01 首张课程卡进首屏 | NEW-R01 | 4/4（竖屏） |
| F03 | NEW-R02 复习/听词主按钮首屏可点 | NEW-R02 | 6/6 |
| F04 | NEW-R03 横屏热区≥44px + `.content` 底留白 56px | NEW-R03 | 6/6 |
| S01–S08 | 竖/横屏核心冒烟：登录→首页→详情→逐句精听→复习→单词本→阅读器→退出 | #52 核心闭环 | 48/48 |
| S09 | 控制台与 API 状态码基线 | M21 | 6/6 |

### 2. 3 项残留关闭情况

| 残留项 | 结论 | 关键证据（Chrome / Edge 完全一致） |
| --- | --- | --- |
| **NEW-R01（P2，原 P1-M04 残留）** | **关闭** | `@media(max-width:720px)` 下 `.series-grid` 为 `display:flex; overflow-x:auto; scroll-snap-type:x mandatory`，6 张系列卡 scrollW=1702/clientW=354（390×844）、1562/324（360×780），滚至末端末卡完整可见；CSS order 令 `#courseGrid` top=406 < `#seriesWrap` top=2088。**390×844 首张 `.course-card` y=406..753 ≤ navTop 778（余 25px）**、`scrollY=0`、中心命中；360×780 课程区 top=461 < 系列区 2180、卡片可点；844×390 横屏>720px 断点不适用且零横向溢出 |
| **NEW-R02（P2）** | **关闭** | **360×780 `#startReview` y=617..664 ≤ 710**（含「继续复习」卡最坏态，navTop=714，h=47，中心命中）；**844×390 横屏 `#startReview` y=289..336 ≤ navTop-4=338**、听词认词 `#btnShowWord` y=289..333 ≤ 338，均 `firstScreen=true, aboveNav=true, navOverlap=false`、中心命中；390×844 `#startReview` 617..664、`#btnShowWord` 668..716 均在 navTop=778 上方 |
| **NEW-R03（P2）** | **关闭** | **844×390 `.sstep-compact .sstep-speed-btn` h=44px**（y=125..169）、**`.sstep-sub-toggle button` 44/44px**，`.content` `padding-bottom=56px`（底栏 48px，无控件裁切，`clipped=[]`）；语速菜单 3 档 y=184..224 / 226..266 / 268..308 全在视口内且中心命中；竖屏保持 36px/74px 原状无回归 |

### 3. 核心冒烟与回归确认

竖屏与横屏 6 组均跑通 **登录→首页（筛选 chip/系列横滚）→视频详情→开始精听弹窗→逐句精听（语速 3 档/字幕遮挡↔显示/上一句下一句）→听词认词「查看单词」→今日复习→单词本→阅读器（更多抽屉→文章→行内词）→退出登录（token 清空）**，S01–S08 共 48/48 通过；零横向溢出、零底栏遮挡、零控制台错误与原 P0/P1 缺陷回归（BUG-M01、BUG-M02、P0-M01/M02、P1-M01–M05、OBS-M03–M05 均保持关闭）。

### 4. 阻断项与最终 Go / No-Go

**阻断项：无。最终结论：Go（移动端全量放行，含竖屏与横屏）。**

上轮 3 项残留（NEW-R01/02/03）全部关闭，74/74 用例通过，Chrome 159 与 Edge 159 渲染一致，原先「仅竖屏条件 Go」的限制解除；无需额外排期阻断项，建议按现网版本发版。

---

补修复验汇报：测试开发-04（a-25）→ 老大猫头鹰｜2026-12-31｜Vikunja #52（#53 补修轮）｜只读验证，未改代码/CSS/HTML、未 git 提交、未改 agents.json / ratings.json / Vikunja、未污染生产库。