# LINGUA 手机端用户旅程与审美 / 丝滑度评审（复评基线）

> 日期：**2026-12-31** ｜ 任务号：Vikunja **#50**「手机端用户旅程走查与审美/丝滑度评审」
> 负责人：**用户体验设计-03**（已有档案 `a-29`，复用，不新建员工） ｜ 汇报对象：**老大猫头鹰**（`report_to=lead`，由老大统一转呈，不直接向老板大虎虎汇报）
> 项目根目录：`C:\lingua-video` ｜ 本地：`http://localhost:8010` ｜ 线上：`https://lingua.meiwenjuan.cn`（静态文件同源）
> 范围：**仅手机端**（桌面端由用户体验设计-04 负责；不含桌面视口结论）
> 性质：**只读调研 + 单一文档产出**。未修改任何代码 / CSS / HTML、未 git 提交、未改 `agents.json` / `ratings.json` / Vikunja、未重建索引；精听之旅采用**页面内只读 fetch 桩**构造会话态，不调用任何写接口、不写生产数据。

---

## 0. 一页结论

1. **手机端基准体验可用，但存在 2 个 P0 阻断、5 个 P1、4 个 P2**。核心「逐句精听」在 390×844 / 430×932 竖屏已实现一屏闭环（字幕切换零布局位移、语速菜单 132×138 完整可见、路由切换 17ms 瞬时归零），**已修问题（路由上滑、逐句一屏化、速度菜单裁切、全局 AA 对比度、空态禁用按钮）本次均未复现，不重复报**。
2. **真正的手机端断点在「听词认词」与「横屏」**：390×844 下 `#btnShowWord`「查看单词」位于 `799–844px`，而固定底栏从 `778px` 起，**主按钮被完全盖住**；360×780 下更在 `822–867px`（折线下）；横屏 844×390 下逐句精听三个控制按钮（`bottom=363`）与字幕开关（`bottom=421`）全部被 `324px` 起的底栏遮挡。
3. **四维基线评分（1–10）**：**审美 8 / 易用性 6 / 交互性 7 / 丝滑度 8**。后续每次修改后按 §4 同一口径复评。
4. **Chrome 159 vs Edge 159 移动渲染无实质差异**：同一 Chromium 159 内核，关键几何（逐句精听 / 听词认词 / 语速菜单）逐项完全一致，控制台报错均为 0；两轮之间账号数据（0→9 新词）变化来自并行员工共用测试账号，非浏览器差异。

---

## 1. 核验方法与设备矩阵

| 项 | 实测配置 |
| --- | --- |
| 浏览器 | Google Chrome **159.0.8154.113**、Microsoft Edge **159.0.4402.78**（`--headless=new` + CDP，调试端口固定 **9342**，各自独立 `user-data-dir`） |
| 模拟方式 | `Emulation.setDeviceMetricsOverride`（`mobile=true`, `deviceScaleFactor=3`, `screenWidth/Height` 同步）+ `Emulation.setTouchEmulationEnabled(enabled=true, maxTouchPoints=5)` + `Emulation.setUserAgentOverride` + `Emulation.setEmitTouchEventsForMouse(mobile)` |
| 设备 1 | **iPhone 14 Pro 390×844 @3x**，移动 Chrome iOS UA（`CriOS/120… Mobile/15E148 Safari/604.1`） |
| 设备 2 | **Android 中端 360×780 @3x**，Pixel/Android 13 移动 Chrome UA（`Chrome/120… Mobile Safari/537.36`） |
| 设备 3 | **大屏手机 430×932 @3x**，iPhone Safari 移动 UA（`Version/17.0 Mobile/15E148 Safari/604.1`） |
| 设备 4 | **大屏手机横屏 844×390 @3x**（`screenOrientation=landscapePrimary, angle=90`），touch + 移动 UA |
| 账号 | `reader.qa.1798683151416@lingua.test`（只读浏览；`POST /api/v1/auth/login` → `token` → `localStorage.lingua_token`） |
| 线上一致性 | `index.html`、`styles.css`、`app.js`、`pages-journey.js`、`pages-review.js`、`pages-wordbook.js`、`pages-reader.js` 线上与本地 MD5 全部一致，结论适用于线上 v0.1 |
| 截图 / 数据 | `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\ux50m-shots\`（`chrome_*` / `edge_*` 共 80+ 张逐屏 PNG，`report_chrome.json`、`report_edge.json`、`deep_*.json`、`quiz_*.json`） |

---

## 2. 手机端完整用户旅程逐屏核验

| 步骤 | 路由 / 交互 | 390×844 | 360×780 | 430×932 | 844×390 横屏 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 首页 | `#/home` | Hero 480px（57% 视口）、统计卡 4 张；首张课程卡在折线下 | Hero 480px、统计卡可见，课程卡折线下 | 同左，底部统计卡被底栏浅切 | Hero CTA「开始这一节精听」`bottom=351 > navTop=324`，被底栏挡 | P1-M04 / P0-M02 |
| 1b 更多抽屉 | `#mobileMoreBtn` | 3-3-1 网格，7 入口全见，焦点陷阱与遮罩正常 | 同左 | 同左 | 82dvh=320px，7 入口全见 | 通过 |
| 2 视频详情 | `#/video/v_demo_ai_risks` | 播放器与「继续精听」首屏可见；`.speed-btn` `bottom=794 > navTop=778` | `.sub-btn`「沉浸/逐词」`bottom=776 > navTop=714` | 首屏控件完整 | 顶栏误显桌面按钮；字幕/语速密集 | P1-M01 |
| 3 精听·听词认词 | `#/journey/:id` stage=listening | 圆形发音按钮 112px、39 个圆点、听整句/查看原句 28px；**`#btnShowWord` `799–844` 被底栏完全盖住** | `#btnShowWord` `822–867` 在折线下，需滚动 153px | `#btnShowWord` `741–786 < navTop=866` 可见 | 同断点 | **P0-M01** / P2-M01 |
| 3 精听·逐句一屏 | stage=video, sentence | `docH=844` 零溢出；字幕遮挡→显示时 `.sstep-controls` 恒为 `t=401`（零位移）；`.sstep-controls .btn` 高 **44px** | `docH=799`，溢出 19px；字幕卡底接近底栏 | `docH=932` 零溢出 | `docH=640`，溢出 250px；三按钮 `bottom=363`、字幕开关 `bottom=421` 均被底栏遮挡 | **P0-M02**（横屏）；竖屏通过 |
| 3 语速菜单 | `#sstepSpeedBtn` | 菜单 `132×138`，范围 `203–341`，完整在视口内（已修项不复发） | 同左 | 同左 | 菜单可见，但底层按钮被底栏挡 | 已修项通过 |
| 3 字幕切换 / 重播 / 下一句 | `[data-submask]`, `#sstepReplayBtn`, `#sstepNextBtn` | 点击后 `scrollY=0`、控件位置不变、`docH=844`；「下一句」无滚动跳变 | 同左（19px 内） | 同左 | 按钮不可达 | 竖屏通过 |
| 4 今日复习 | `#/review` | 4 统计卡 + 3 模式卡竖排；「开始复习（9 个词）」`top=1144–1191`（需滚动 ~955px）；空态主按钮已正确 `disabled` | 同左，`docH=1845` | 同左 | 模式卡被底栏截断，CTA 更远 | P1-M03 |
| 5 单词本 | `#/wordbook` | 7 个零值/计数 chip 占 3 行；卡片信息清晰，发音 US/UK 按钮可点 | 同左，更拥挤 | 同左，另 60 个小目标（含近似词联想 chips） | `docH=3811`，chip/筛选行被底栏挡 | P2-M04 |
| 6 阅读器 | `#/read` → `#/read/:id` | 文章列表双卡清晰；正文排版优雅、行内中文释义与音标层次好；`.rd-word` 高 32px、`.rd-readbtn` 35px | 同左 | 同左 | `.rd-seg-btn` 32px、设置行 `bottom=331 > navTop=324` | P1-M05 |
| 7 底部导航 | `.mobile-bottom` | 5 项各 `76×54`，均 ≥44px；`height=66px + env(safe-area-inset-bottom)`，`.content` 底部留白 `74px + env(...)`，系统手势区已通过 `viewport-fit=cover` 预留 | 同左（66/780=8.5%） | 同左（66/932=7.1%） | 66/390=**16.9%**，比例过高 | P0-M02 / P1 |

---

## 3. 审美与丝滑度判断

### 3.1 配色 / 排版 / 留白 / 拥挤度
- **优点**：深松绿 `#1f6b5c` + 浅青柠 `#d8ee8b` + 米白 `#f5f6f1` 的统一设计语言在手机上辨识度高；全局 `--muted:#5c6f69` 对白 **5.34:1**、对 canvas **4.92:1**，`--muted-2:#6b7a74` 对白 **4.51:1**，均已达 AA；正文 15px/1.6、卡片圆角 16–22px 与阴影层级克制，阅读器正文衬线体 + 行内注释放松感好。
- **扣分点**：单词本 7 个 chip（全部/单词/短语 + 全部状态/新加入/学习中/已掌握 + 3 个统计 pill）在 360px 宽下占 3 行，视觉噪音大；首页 Hero 在 390px 下把「Listen closer.」挤成独立第二行且英雄区高达 480px；底栏未激活色 `#7b8b85` 对白仅 **3.58:1**、字幕切换未激活 `#73827c` 对 `#f1f4ef` 仅 **3.63:1**，两处遗漏 AA（全局 token 已修，非重复报）。

### 3.2 底部导航与系统手势区
- 5 项常驻（视频库/复习/上传/单词本/更多）+ 抽屉收敛 7 个低频入口，符合 Jakob's Law；每项 `76×54px` 满足 ≥44px，激活态顶部 3px 绿色指示条 + 角标清晰。
- 已用 `viewport-fit=cover` + `env(safe-area-inset-bottom)` 处理真实 iPhone 手势区（底栏 `66px+safe`、内容 `74px+safe`）。**但固定 66px 在横屏 390px 高时占 16.9%**，且尚无 `@media (orientation:landscape)` 收缩策略。

### 3.3 触控目标 ≥44px 与单手可达性
- **达标**：底栏 5 项（`76×54`）、逐句精听三按钮（`≥44px`，实测 44px）、精听圆形发音 orb（112px）。
- **未达标（高频）**：顶栏图标按钮 `40×40`（`#mobileMenu`、`.icon-btn.hide-mobile`）、`.btn.sm` 31–35px、`.sub-btn`/`.speed-btn` 34px、`.s-action` 28px、`.chip.soft` 35px、`.sstep-speed-btn` 36px、字幕切换按钮 36px、`.accent-toggle button` 34px、`.sentence-audio-btn` 28px、`.rd-word` 32px、`.rd-seg-btn` 32px、语速菜单项 40px。满足 WCAG 2.2 AA 24px 底线，但不满足高频顺序任务建议的 44px。
- **单手可达性**：底栏右侧「更多」与「单词本」拇指可达；但首页主 CTA `y=351–398`、视频详情「继续精听」`y≈260–310` 在 390×844 尚可，横屏与复习 CTA（`y=1144`）明显偏离拇指区。

### 3.4 滚动与弹窗丝滑度（实测 rAF）
| 指标 | Chrome 159 | Edge 159 | 判定 |
| --- | --- | --- | --- |
| 路由切换（首页 `scrollY=600` → 点视频卡） | 600 → **0（17ms）**，后续 12 帧恒 0 | 首帧即 **0（2ms）** | 已修项稳定，瞬时归零 |
| 「更多」抽屉开关 rAF 帧间隔 | 50 帧，avg **16ms**，max **21ms**，>32ms 慢帧 **0** | 50 帧，avg **16ms**，max **18ms**，慢帧 **0** | 60fps 稳定，无卡顿 |
| 字幕遮挡→显示布局位移 | `.sstep-controls` top `401→401`，`left/width` 全不变；`docH=844` 恒定 | 完全一致 | 零布局跳变（已修项稳定） |
| 语速菜单 | `132×138`，`t=203..341`，无裁切、无 overflow | 完全一致 | 已修项稳定 |
| 控制台错误 | **0** | **0** | 通过 |

### 3.5 横屏与 Chrome vs Edge 差异
- **横屏异常**：844×390 下 `@media(max-width:980px)` 仍生效（移动底栏 + 66px 高），而 `@media(max-width:720px)` 不生效，导致「半移动半桌面」混搭——顶栏露出「批量生成」「上传视频」「管理端」图标，底栏 66px 占 17%，逐句精听/首页 CTA 被盖、单词本 `docH=3811`。
- **Chrome vs Edge**：两个 159 版本的关键几何测量（home、journeyMasked、journeyShown、speedMenu、afterNext、listening、review、quiz）**逐项完全一致**；仅 Edge 在关闭「更多」抽屉后会给 `moreBtn` 留下焦点环（`app.js:238` 焦点恢复，属正常 a11y 行为），以及两轮之间共享测试账号数据由 0 变为 9 词造成的计数差异，**非渲染差异**。

---

## 4. 四维复评基线（1–10）

| 维度 | 分数 | 评分依据（仅手机端） |
| --- | --- | --- |
| **审美** | **8 / 10** | 加分：绿/青柠/米白配色统一、卡片圆角与阴影克制、阅读器排版精致、全局文字对比度达 AA；扣分：单词本 7 chip 拥挤（-1）、Hero 标题 390px 折行与 480px 过高（-0.5）、桌面「管理端」图标漏到手机顶栏与两处未达 AA 的小标签（-0.5）。 |
| **易用性** | **6 / 10** | 加分：底栏 5 项 + 更多抽屉信息架构清晰、逐句精听竖屏一屏闭环、空态禁用按钮正确、单词本空态引导明确；扣分：听词认词主按钮在 390/360 被盖或折线下（-2）、横屏核心按钮不可达（-1）、复习 CTA 需滚动 ~955px（-0.5）、首页首屏无课程卡与多处 <44px 目标（-0.5）。 |
| **交互性** | **7 / 10** | 加分：字幕切换/语速菜单/重播/下一句反馈即时且位置稳定、听词认词渐进披露（听→词→义→判断）、抽屉焦点陷阱与 Esc 关闭完整；扣分：视频详情字幕/语速控件首屏落入底栏下（-1）、判断区跨折线且 39 圆点冗余（-1）、Toast 覆盖精听页标题（-1）。 |
| **丝滑度** | **8 / 10** | 加分：路由瞬时归零 17ms、抽屉 60fps 零慢帧、字幕切换零布局位移、菜单无裁切、0 控制台错误；扣分：横屏 250px 溢出与首页/复习长滚动（-1）、听词认词主流程需额外滚动 187px（-1）。 |

> **复评口径**：后续每次修改后，在相同 4 组设备 × Chrome/Edge 159 上重跑 §1 矩阵，以「听词认词主按钮是否全设备可见」「横屏逐句三按钮是否在底栏上方」「高频触控目标 ≥44px」「rAF 慢帧数 = 0 / 控制台错误 = 0」作为硬指标，四维分数只升不降才视为有效迭代。

---

## 5. P0 / P1 / P2 问题清单（含改法分组与验收标准）

> 改法按「**仅 CSS**」与「**涉及 JS**」分组；所有定位均为当前线上 v0.1 行号。

### P0 · 必须先修（2 项）

#### P0-M01 · 听词认词「查看单词」主按钮被底栏遮挡 / 判断区跨折线
- **现象**：390×844 下 `#btnShowWord`「查看单词」位于 `799–844px`，固定底栏从 `778px` 起，按钮 **100% 被遮挡**；360×780 下按钮位于 `822–867px`（视口高 780，完全在折线下），需滚动 ≥153px；完整判断区（「听懂了/没听清」「看懂了/没看懂」）在 390×844 下总高 `1031px`，溢出 187px。430×932 下按钮 `741–786 < navTop=866` 正常。
- **设备与浏览器**：iPhone 14 Pro 390×844、Android 360×780；Chrome 159 与 Edge 159 完全一致。
- **复现路径**：`http://localhost:8010/#/home` → 任一视频详情 → 进入精听之旅 `stage=listening` → 听词认词听步（listen）；或直接 `#/journey/:id` 处于听词认词首题。
- **代码位置**：`web/assets/js/pages-journey.js:447-511`（`#btnShowWord` 在 `:507`、39 圆点 `:457`、口音切换 `:474`、判断区 `:491-503`）；`web/assets/styles.css:790-791`（`.quiz-zone{padding-top:0}`、`.audio-orb` 112px）、`:453`（`.dots-row`）、`:1503-1505`（`.accent-toggle`）、`:743-750`（`.mobile-bottom` 66px、`.content` 底部留白）。
- **用户成本**：每答一词需额外 1–2 次滚动才能看到「查看单词」并进入判断；在 390×844 首屏看到圆形按钮后向下点会直接命中底栏「复习/上传」，产生误导航；39 词累计 39–78 次无效滚动，核心学习节奏被打断。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:480px)` 内：`.quiz-zone .dots-row{display:none}`（顶部已有进度条与「已通过 x/39」）；`.audio-orb{width:80px;height:80px;margin-bottom:10px}`；`.quiz-hint{font-size:12.5px;line-height:1.45;margin-bottom:8px}`；`.accent-toggle{margin-bottom:8px}`；`.sentence-audio-btn,.accent-toggle button{min-height:44px}`；`.answer-row .btn{min-height:48px}`；并给 `.quiz-zone` 底部预留 `calc(74px + env(safe-area-inset-bottom))`。预计可省 ≥210px，把「查看单词」与判断区压入 844px 视口。
  - **涉及 JS**：`pages-journey.js:463` 在 `renderQuiz()` 渲染后，若 `#btnShowWord` 或 `.quiz-judge` 的 `getBoundingClientRect().bottom > document.querySelector('.mobile-bottom').getBoundingClientRect().top`，用 `scrollIntoView({block:'nearest'})` 做一次无动画校正；同时把 `.dots-row`（`:457`）在移动端改为纯 CSS 装饰或移除，避免 39 个 8px 伪进度点。
- **验收标准**：390×844 与 360×780 下，听词认词 listen 步的 `#btnShowWord` 底部 ≤ `navTop - 8px`；进入 meaning 步后两组判断按钮全部在 `navTop` 上方，全程 `scrollY=0` 可完成一词闭环；430×932 与横屏无回归；触控目标 ≥44px。

#### P0-M02 · 横屏 844×390 逐句精听核心按钮与首页 CTA 被底栏遮挡
- **现象**：横屏 844×390 下逐句精听 `docH=640`（溢出 250px），`.sstep-controls`（上一句/播放本句/下一句）`bottom=363`、`.sstep-sub-toggle`（遮挡/显示字幕）`bottom=421`，均落在 `navTop=324` 之下；首页 Hero CTA「开始这一节精听」`bottom=351 > 324` 同样被盖；顶栏还同时露出桌面端「批量生成」「上传视频」「管理端」按钮，形成半移动半桌面混搭。
- **设备与浏览器**：大屏手机横屏 844×390 @3x（touch + 移动 UA）；Chrome 159 与 Edge 159 完全一致。
- **复现路径**：430×932 竖屏进入 `#/home` 或 `#/journey/:id` → 旋转至 844×390 横屏。
- **代码位置**：`web/assets/styles.css:743-750`（`@media(max-width:980px)` 固定 66px 底栏，无横屏分支）、`:799`（仅 `max-width:720px` 才隐藏 `.topbar .btn.hide-mobile`）、`:1466-1499`（`.sstep-compact` 无 `max-height` 适配）、`:173,763,800`（`.hero-home` 480px 高无横屏收缩）；`web/index.html:77-83`（底栏 DOM）；`web/assets/js/app.js:214-240`（更多抽屉）。
- **用户成本**：横屏下无法完成「听一句 → 核对字幕 → 下一句」核心闭环，且无法点首页主 CTA；底栏占 16.9% 视口高，用户需反复旋转屏幕。
- **具体改法**：
  - **仅 CSS**：新增 `@media (max-height:500px) and (orientation:landscape)`：① `.mobile-bottom{height:48px;padding-bottom:0}`、`.mobile-bottom a,.mobile-bottom button{min-height:48px}`、`.content{padding-bottom:56px}`；② `.topbar{height:48px}`、`.topbar .btn.hide-mobile,.topbar .icon-btn.hide-mobile{display:none}`；③ `.stepper,.journey-top .badge,.sstep-compact .video-stage-head{display:none}`、`.journey-stage.flush{padding:8px 12px}`、`.sstep-compact .sstep-audio-player{min-height:48px}`、`.sstep-compact .sstep-controls{margin:4px 0}`、`.sstep-compact .sstep-sub[data-state="shown"]{min-height:0}`、`.sstep-compact .sub-shown .s-en{font-size:14px}`；④ `.hero-home{padding:16px 20px;min-height:0}`、`.hero-home .btn.lime{min-height:44px}`。
  - **涉及 JS**：`app.js:323` 在 `orientationchange` 时补一次 `window.scrollTo({top:0,behavior:'instant'})`（可选）；若希望横屏精听彻底释放底部空间，可在 `pages-journey.js:278-295` 的 `shell()` 中对 `matchMedia('(orientation:landscape) and (max-height:500px)')` 传 `compact` 并隐藏 `.journey-top` 冗余文案。
- **验收标准**：844×390 横屏下 `.sstep-controls` 三按钮、`.sstep-sub-toggle` 与 `.sstep-speed-btn` 全部 `bottom ≤ navTop - 4px`，`docH ≤ 390`（零垂直溢出），首页 Hero CTA 可见可点；`.hide-mobile` 元素在横屏全部隐藏；`horizOverflow=0`；Chrome/Edge 均通过。

---

### P1 · 应尽快修（5 项）

#### P1-M01 · 视频详情页字幕/语速控件首屏落入底栏下，且全站高频触控目标 <44px
- **现象**：390×844 下 `.speed-btn` 位于 `bottom=794 > navTop=778`；360×780 下 `.sub-btn`「沉浸/逐词」`bottom=776 > navTop=714`；详情页共 637 个小目标（`.s-action` 28px、`.sub-btn`/`.speed-btn` 34px、`.vocab-tabs button` 等）。
- **设备与浏览器**：390×844、360×780、844×390；Chrome 159 / Edge 159。
- **复现路径**：`#/home` → 点课程卡 → `#/video/v_demo_ai_risks`，首屏不滚动观察字幕行与语速行。
- **代码位置**：`web/assets/js/pages-video.js:404-423`（字幕/模式/语速按钮）、`:543-546`（`.s-action`）；`web/assets/styles.css:335,343,383,1375`（`.sub-btn`、`.speed-btn`、`.s-action` 高 34/28px）、`:748-750`（底栏 66px）。
- **用户成本**：进入课程想先调语速/字幕时必须先滚动找控件，且 28–34px 按钮在移动端易误触相邻项。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:980px){.sub-btn,.speed-btn,.s-action,.vocab-tabs button{min-height:44px;min-width:44px;display:inline-flex;align-items:center;justify-content:center}}`；将 `.video-tools` 首行字幕/语速控件上移或加 `padding-bottom:calc(66px + env(safe-area-inset-bottom))` 避免首屏被固定栏压住；全局 `.icon-btn` 在移动端由 40px 提到 44px。
  - **涉及 JS**：`pages-video.js:390-450` 若需保持首屏同时露出播放器与工具条，可把「字幕/语速」折叠进播放器下方一行横向滚动条（仅移动端），无需把 17 句列表挤上来。
- **验收标准**：390×844 与 360×780 首屏无字幕/语速控件被底栏覆盖；上述高频按钮 `getBoundingClientRect().height ≥ 44`；Chrome/Edge 无横向溢出。

#### P1-M02 · 顶栏 40×40 图标目标偏小，且桌面「管理端」入口泄露至手机
- **现象**：所有手机视口顶栏右侧出现 `40×40` 的「管理端」滑杆图标（登录用户为 `role=user`，点进去只会看到「需要管理员权限」）；顶栏左侧首页图标同样 40×40。
- **设备与浏览器**：全部 4 组设备；Chrome 159 / Edge 159。
- **复现路径**：任意已登录手机视口打开 `#/home`。
- **代码位置**：`web/index.html:64,68`；`web/assets/styles.css:799`（`.topbar .btn.hide-mobile{display:none}` 只隐藏 `.btn`，漏掉 `.icon-btn.hide-mobile`）；`web/assets/js/app.js:338-346`（非管理员进入 `#/admin` 显示权限提示）。
- **用户成本**：普通学习者多一个无效入口与一次挫败点击；40px 图标在单手拇指区低于 44px 推荐值。
- **具体改法**：
  - **仅 CSS**：`styles.css:799` 改为 `.topbar .btn.hide-mobile,.topbar .icon-btn.hide-mobile{display:none}`；`@media(max-width:980px){.icon-btn{min-width:44px;min-height:44px}}`。
  - **涉及 JS**：`app.js:203-211` 的 `setActiveNav` 与 `index.html:68` 同步按 `shellUser.role === 'admin'` 控制可见性（可选加固）。
- **验收标准**：普通用户手机端顶栏右侧不出现管理端图标；顶栏图标 ≥44×44；管理员账号仍需可从「更多 → 账号设置」或桌面进入管理端。

#### P1-M03 · 今日复习三张模式卡竖排，主 CTA「开始复习」需滚动 ~955px
- **现象**：390×844 下「开始复习（9 个词）」位于 `top=1144–1191`，用户进入复习页首屏看不到任何开始按钮；360×780 `docH=1845`，横屏模式卡被底栏截断。
- **设备与浏览器**：390×844、360×780、430×932、844×390；Chrome 159 / Edge 159。
- **复现路径**：`#/home` → 底栏「复习」→ `#/review`。
- **代码位置**：`web/assets/js/pages-review.js:107-121`（3 张 `.review-mode-card` + `#startReview`）；`web/assets/styles.css:773`（`.mode-grid{grid-template-columns:minmax(0,1fr)}`）、`:1600-1606`（`.review-mode-card` padding 16px + 36px 图标）、`:195,276`。
- **用户成本**：每次复习要多滚近一屏才能开始，且 4 统计卡 + 3 模式卡 + 目标设置把核心动作推到页面底部，违反折线内闭环。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:720px){.mode-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.review-mode-card{padding:10px 8px;min-height:76px}.review-mode-card .rm-ico{width:28px;height:28px;margin-bottom:2px}.review-mode-card small{display:none}.stat-grid{gap:8px}.stat-card{padding:10px}}`；把 `#startReview` 所在的 `.review-start-row` 提到模式卡之前（需微调 DOM 顺序）。
  - **涉及 JS**：`pages-review.js:107-121` 将 `#startReview` 移到三模式卡之前（或用 `position:sticky;bottom:calc(66px + env(safe-area-inset-bottom))` 固定主 CTA 于底栏上方）。
- **验收标准**：390×844 下 `#startReview` 在首屏可见（`bottom ≤ 778`），模式卡仍可清楚点选；空态禁用文案与状态保持正确；横屏无底栏遮挡。

#### P1-M04 · 首页 Hero 480px 过高，首张课程卡被推至折线下
- **现象**：390×844 下 `.hero-home` 高 480px（占 57% 视口），Hero 底 562px，随后 4 张统计卡占满到 750px，首张课程卡需滚动约 400px 才能出现；「Listen closer.」被挤成第二行。
- **设备与浏览器**：390×844、360×780、430×932；Chrome 159 / Edge 159。
- **复现路径**：`#/home`（进入即见）。
- **代码位置**：`web/assets/styles.css:173,763,800`（`.hero-home` padding 26px 22px 且两列转单列）、`:195,769`（`.stat-grid` 两列 4 卡）；`web/assets/js/pages-library.js` 首页渲染。
- **用户成本**：首页核心任务「挑一节精听课」被营销文案与统计卡挤到折线下，增加一次无意义滚动与决策延迟。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:720px){.hero-home{padding:18px 18px 16px}.hero-home h1{font-size:28px;line-height:1.2}.hero-home p{font-size:13px;line-height:1.5}.hero-home .check-list{display:none}.stat-grid .stat-card{padding:9px 11px}}`；让 Hero ≤ 300px、统计卡一行 2 张高度 ≤ 110px，首张课程卡进入 844px 视口。
  - **涉及 JS**：`pages-library.js` 若在 Hero 内渲染特性清单，移动端可通过 `matchMedia('(max-width:720px)')` 精简文案（或以 CSS `display:none` 实现，优先仅 CSS）。
- **验收标准**：390×844 首屏可见至少 1 张完整课程卡（`bottom ≤ navTop`）；「开始这一节精听」与「今日复习」按钮均 ≥44px；横屏不回归 P0-M02。

#### P1-M05 · 阅读器重点词与设置按钮触控高度 32px，横屏设置行被底栏压住
- **现象**：阅读文章页 `.rd-word` 高 32px（宽 46–116px）、`.rd-readbtn` 35px、`.rd-seg-btn` 32px；横屏 844×390 下 `.rd-seg-btn`「English First / Chinese First」`bottom=331 > navTop=324`。
- **设备与浏览器**：全 4 组设备（横屏最明显）；Chrome 159 / Edge 159。
- **复现路径**：底栏「更多」→「自适应阅读」→ 点任一文章「开始阅读」。
- **代码位置**：`web/assets/js/pages-reader.js:297`（`.rd-word`）、`:465,471`（`.rd-seg-btn`）；`web/assets/styles.css:1926,1950,2014-2015`（min-height 32/34px）、`:1839-1851`（更多抽屉）。
- **用户成本**：行内重点词是阅读器的核心交互，32px 高在手机上易点错相邻词；横屏设置行被底栏压住难以切换辅助程度。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:980px){.rd-word{min-height:44px;display:inline-flex;align-items:center;padding:0 3px}.rd-seg-btn,.rd-readbtn{min-height:44px}}`；横屏分支（同 P0-M02）把 `.rd-settings` 行整体上移并让 `.content` 底部留白覆盖 48px 底栏。
  - **涉及 JS**：无需改 JS（若 44px 行内按钮破坏行距，可在 `pages-reader.js:297` 用 `padding-block` + `line-height` 扩大热区而不改变视觉字号）。
- **验收标准**：手机端 `.rd-word`/`.rd-seg-btn`/`.rd-readbtn` 热区 ≥44px 且正文行距不散；横屏设置行全部可点，无底栏遮挡。

---

### P2 · 体验打磨（4 项）

#### P2-M01 · 听词认词 39 个圆点进度条冗余且单点约 8px
- **现象**：listen 步标题下渲染 39 个 `.s-dot`（宽 22×5px，圆点直径约 8px），与顶部整体进度条 +「已通过 1 / 39 · 待通过 38」三重重复。
- **设备与浏览器**：390×844、360×780；Chrome 159 / Edge 159。
- **复现路径**：`#/journey/:id` 听词认词 listen 步。
- **代码位置**：`web/assets/js/pages-journey.js:457`（`<div class="dots-row">${dotsHtml("listening", cur.id)}</div>`）；`web/assets/styles.css:453,556-557`（`.dots-row`、`.s-dot`）。
- **用户成本**：占用 ~30px 垂直空间（加剧 P0-M01）、制造「39 个小点」视觉噪音；圆点不可点却看似可交互。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:720px){.quiz-zone .dots-row{display:none}}`。
  - **涉及 JS**：`pages-journey.js:457` 移除移动端 `dotsHtml("listening", ...)` 调用（与 #48 移除 `.sentence-dots` 同口径）。
- **验收标准**：移动端听词认词不再显示圆点行，顶部进度条与计数仍准确；桌面端不受影响。

#### P2-M02 · 底栏未激活标签与字幕切换未激活态两处遗漏 AA 对比度
- **现象**：`.mobile-bottom` 未激活文字 `#7b8b85` 对白 **3.58:1**；`.sstep-sub-toggle button` 未激活 `#73827c` 对 `#f1f4ef` **3.63:1**，均 < WCAG AA 4.5:1（10.5–12px 小字）。全局 `--muted`/`--muted-2` 已修达 4.51–5.34:1，本条仅指遗漏的两处组件私有色。
- **设备与浏览器**：全 4 组设备；Chrome 159 / Edge 159。
- **复现路径**：任意手机页看底栏「复习/上传/单词本/更多」；逐句精听看字幕切换「遮挡字幕/显示字幕」未选中项。
- **代码位置**：`web/assets/styles.css:750`（`color:#7b8b85`）、`:1441`（`color:#73827c`）；对照已修 `:3`（`--muted:#5c6f69`）。
- **用户成本**：户外强光下底栏与字幕开关文字难辨，影响低频但关键的导航与字幕状态识别。
- **具体改法**：
  - **仅 CSS**：`styles.css:750` `color:#7b8b85` → `color:var(--muted)`（`#5c6f69`，对白 5.34:1）；`styles.css:1441` `color:#73827c` → `color:var(--muted)`（对 `#f1f4ef` ≈4.92:1）。
  - **涉及 JS**：无。
- **验收标准**：两处计算对比度 ≥4.5:1，激活态绿色 `#1f6b5c` 对比度不变，视觉层级仍清晰。

#### P2-M03 · Toast 位置 `top:70px` 覆盖精听之旅页标题
- **现象**：听词认词自动播放音频失败时，红色 toast「整句音频暂时播不了，先播单词发音」覆盖 `.journey-top` 的「AI 教父 Hinton… / 第 1/4 关」标题区域（toast `top=70px`，`.journey-top` 位于 `82–166px`）。
- **设备与浏览器**：390×844；Chrome 159 / Edge 159（headless 无音频解码触发，真机网络异常同样会触发）。
- **复现路径**：进入听词认词且整句音频不可用时。
- **代码位置**：`web/assets/styles.css:721,747`（`.toast-wrap{top:84px}`，移动端 `top:70px`）；`web/assets/js/ui.js:266-269`；`web/assets/js/pages-journey.js:804`（`toast(...,"err",2600)`）。
- **用户成本**：提示遮挡课程标题与返回上下文，且 2600ms 内难以辨认所在关卡。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:980px){.toast-wrap{top:calc(60px + 8px);max-width:calc(100vw - 32px)}}` 且给 `.toast` 加 `box-shadow` 与留白；或改置底栏上方 `bottom:calc(74px + env(safe-area-inset-bottom))`（需与 P0-M01 主按钮错开，建议仍置顶并缩窄到不跨两行）。
  - **涉及 JS**：`ui.js:266` 在 `journey` 页面内将短错误 toast 收敛为单行文案，避免双行高度盖住标题。
- **验收标准**：toast 出现时 `.journey-top strong` 标题仍可读或 toast 完全位于标题上方；不影响底栏与主按钮点击。

#### P2-M04 · 单词本 7 个零值/计数 chip 堆叠拥挤（手机端证据补充）
- **现象**：360/430 竖屏下「全部 1 / 单词 1 / 短语 0」+「全部状态 / 新加入 1 / 学习中 0 / 已掌握 0」+「共 1 个词·短语 / 已掌握 0 / 发音录音 0 条 / 新加入 1·学习中 0」共 7–8 个 chip 占 3–4 行；横屏 844×390 下筛选行被底栏截断。此为 #48 O2 在手机端的实测复核，**尚未修复**。
- **设备与浏览器**：360×780、430×932、844×390；Chrome 159 / Edge 159。
- **复现路径**：底栏「单词本」→ `#/wordbook`。
- **代码位置**：`web/assets/js/pages-wordbook.js:44,65-72`；`web/assets/styles.css:629`（`.wb-stat`）、`:781-783`（`.wb-toolbar`/`.wb-stats` 移动端）。
- **用户成本**：首屏约 35–40% 被统计/筛选项占用，词条卡片被推到折线下；chip 高 35px < 44px。
- **具体改法**：
  - **仅 CSS**：`@media(max-width:720px){.wb-stats{display:none}.chip.soft{min-height:44px}.wb-toolbar .chip-row{display:flex;gap:8px;overflow-x:auto}}`，收起 4 个零值统计 pill，仅保留一排类型 + 一排状态筛选。
  - **涉及 JS**：`pages-wordbook.js:44` 在 0 值时跳过渲染 `#wbStats`，或折叠进「统计」展开项。
- **验收标准**：手机端单词本首屏可见首张词条卡；所有筛选 chip ≥44px；横屏无底栏遮挡筛选行。

---

## 6. 给老大猫头鹰的交付与下一步

1. **建议先派发 2 个 P0**（`P0-M01` 听词认词主按钮、`P0-M02` 横屏适配），二者互不阻塞，分别集中在 `styles.css` + `pages-journey.js`；改后按 §4 基线复评，目标易用性 6→8、丝滑度 8→9。
2. **P1 中 `P1-M01`/`P1-M02`/`P2-M02` 可合并为一个「移动端触控目标与对比度」补丁**（纯 CSS 为主，风险低、收益面广）。
3. **不重复报的已修项**：路由瞬时归零（`app.js:323` + `styles.css:17`）、逐句精听一屏化（`pages-journey.js:1213-1251` + `styles.css:1465-1500`）、速度菜单 overflow 去裁切（`styles.css:1429`）、全局 AA 对比度（`styles.css:3`）、复习空态按钮禁用（`pages-review.js:118`）——本轮全部实测通过。
4. **只读合规**：本次未修改 `C:\lingua-video` 内任何受版本控制文件，仅新增本评审文档；截图与测量 JSON 存于工作区 `ux50m-shots/`，未重建索引、未提交 git、未改 `agents.json` / `ratings.json` / Vikunja。
