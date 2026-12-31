# LINGUA 全界面 UX 核验与逐句精听一屏化改造方案

> 日期：2026-12-31 ｜ 任务号：Vikunja **#48**「用户体验设计｜全界面UX核验与逐句精听一屏化改造方案」
> 负责人：**用户体验设计-04** ｜ 汇报对象：**老大猫头鹰**（不直接向老板大虎虎汇报）
> 项目根目录：`C:\lingua-video` ｜ 线上：`https://lingua.meiwenjuan.cn` ｜ 本地：`http://localhost:8010`（v0.1 已上线）
> 核验性质：**只读调研**。未修改任何代码 / CSS / HTML、未提交 git、未改 `agents.json` / `ratings.json` / Vikunja、未写入任何生产数据（逐句精听页面采用页面内 `fetch` 桩返回只读构造的会话态，不调用任何写接口）。

---

## 0. 一页结论

1. **真正的用户体验一句话定义**：**UX 不是堆功能或加动画，而是以最小的认知与操作代价，让用户可预见、可容错、带即时反馈地完成一个闭环任务。**
2. **主页点视频卡「向上滑」的确切根因**：`web/assets/styles.css:17` 全局 `html{scroll-behavior:smooth}` + `web/assets/js/app.js:323` 路由切换 `window.scrollTo({ top: 0, behavior: "auto" })`。按 CSSOM View 规范，`behavior:"auto"` **并非强制瞬时**，而是沿用元素计算后的 `scroll-behavior`，因此继承为 `smooth`，产生约 200ms 的缓动上滑；`.page-enter`（`styles.css:730-731`，8px / 0.3s 上浮淡入）只是叠加的轻微上浮，不是主因。实测轨迹见 §2.1。
3. **逐句精听一屏化核心**：删底部 `.sentence-dots` → 顶部仅保留一条整体进度条；把 160px 纯音频卡压成 64px 横向音频条（并取消中心大播放键与文案重叠）；「上一句 / 重播本句 / 下一句」紧邻字幕卡且按钮 ≥44px；压缩页头与说明文字，固定 `.sstep` 宽度消除 450px→880px 跳变。
4. **全界面 P0 问题数：3 项**（P1 7 项、P2 4 项），详表见 §5。

---

## 1. 先学清楚：真正的用户体验是什么

### 1.1 定义与判据

按 Nielsen Norman Group 的 10 条可用性启发式（Nielsen, 1994；2024 复核）与认知负荷理论（Sweller, CLT），**用户体验是用户为达成目标所付出的全部交互成本（Interaction Cost = 身体动作 + 心智努力）的函数**：

- **内在负荷（intrinsic）**是学习材料本身（听英语、辨音、复述） unavoidable 的难度，产品不该再叠加**外在负荷（extraneous）**——无意义的滚动、位置跳变、重复进度条、说明文案、无关动画；省下的工作记忆应留给**相关负荷（germane）**——真正听懂一句英语。
- **核心任务必须在首屏（above the fold）闭环**：NN/g 眼动研究（57,453 次注视）显示折线以上 100px 的注视量比折线以下 100px 高 102%，折线是注意力的断崖；「用户不为了滚动而滚动，他们为完成任务而滚动」。
- **可预见性 > 炫技**：Jakob's Law 指出用户大部分时间在用别的产品，期望切换页面时「瞬间到顶、控件不漂移」；任何非用户主动触发的平滑滚动都会打断自动导航（autopilot）并制造「页面在动、我失控了」的错觉。
- **即时反馈与容错**：每个动作要有即时、就地反馈（Visibility of System Status），错误要能预防/撤回（Error Prevention、User Control and Freedom），控件要看得见而不需要回忆（Recognition rather than Recall）。

> 因此，本轮核验的统一标尺是：**「听一句 → 核对字幕 → 下一句」能否在 1280×720 与 800×900 视口内不滚动完成，且所有关键控件位置稳定、尺寸可点、状态可见。** 任何为了视觉丰富而增加滚动、位移、动画的设计，在本标尺下都判为负收益。

### 1.2 参考资料链接表（真实来源，均已检索/抓取核对）

| # | 资料 | 关键原则 / 用于本报告的判据 | 链接 |
| --- | --- | --- | --- |
| R1 | NN/G《10 Usability Heuristics for User Interface Design》 | #1 系统状态可见、#3 用户控制与自由、#4 一致性与标准、#5 防错、#6 识别优于回忆、#8 极简美学（每条多余信息都削弱相关信息） | https://www.nngroup.com/articles/ten-usability-heuristics/ |
| R2 | NN/G《Minimize Cognitive Load to Maximize Usability》 | 消除外在认知负荷：避免视觉杂乱、沿用既有心智模型、把任务外包给界面 | https://www.nngroup.com/articles/minimize-cognitive-load |
| R3 | Sweller《Cognitive Load Theory》（Psychology of Learning and Motivation 综述） | 内在 / 外在 / 相关三类负荷；工作记忆有限，教学设计须先降外在负荷 | https://www.sciencedirect.com/topics/page/Cognitive_load |
| R4 | NN/G《Interaction Cost》 | 交互成本 = 阅读 + 滚动 + 寻找 + 点击 + 等待 + 注意切换 + 记忆负担；滚动是明确成本项 | https://www.nngroup.com/articles/interaction-cost-definition/ |
| R5 | NN/G《Progressive Disclosure》 | 首屏只放高频必需项，低频/高级项按需展开；主次切分要正确且路径可发现 | https://www.nngroup.com/articles/progressive-disclosure/ |
| R6 | NN/G《Fitts's Law and Its Applications in UX》 | 目标越大、距离越近越快；**顺序执行的控件必须彼此靠近**（「提交按钮紧邻最后一个字段」） | https://www.nngroup.com/articles/fitts-law/ |
| R7 | NN/G《Hick's Law: Designing Long Menu Lists》 | 选项越多决策越慢；减少每屏决策点、按使用频率排序 | https://www.nngroup.com/videos/hicks-law-long-menus/ |
| R8 | NN/G《Jakob's Law of Internet User Experience》 | 用户带着其他产品的习惯而来；遵循通用模式可降低学习成本 | https://www.nngroup.com/videos/jakobs-law-internet-ux/ |
| R9 | NN/G《The Fold Manifesto》 | 折线上下的注意力差 66%–102%（均值约 84%）；关键 CTA 必须在折线上 | https://www.nngroup.com/articles/page-fold-manifesto/ |
| R10 | NN/G《Scrolling and Attention (Original Research)》 | 80% 注视时间在折线上；滚动越少任务越容易完成 | https://www.nngroup.com/articles/scrolling-and-attention-original-research/ |
| R11 | NN/G《HealthCare.gov's Account Setup: 10 Broken Usability Guidelines》 | 明确批评「把小圆点放底部当进度计」：进度计应置于顶部、用数字步骤或百分比条 | https://www.nngroup.com/articles/affordable_care_act_usability_issues/ |
| R12 | W3C WCAG 2.2 SC 2.5.8 Target Size (Minimum) AA | 指针目标至少 24×24 CSS px（或等效间距） | https://w3c.github.io/wcag/understanding/target-size-minimum.html |
| R13 | W3C WCAG 2.2 SC 2.5.5 Target Size (Enhanced) AAA | 触控目标建议 44×44 CSS px，尤其顺序任务、频繁点击控件 | https://w3c.github.io/wcag/understanding/target-size-enhanced.html |
| R14 | W3C《What's New in WCAG 2.2》 | SC 2.4.11 Focus Not Obscured：焦点不得被固定底栏完全遮挡 | https://w3.org/WAI/standards-guidelines/wcag/new-in-22 |
| R15 | Apple HIG《Scroll views》 | 支持系统默认滚动；**自动滚动只应在必要范围内进行，以保留上下文**；避免同向嵌套滚动 | https://developer.apple.com/design/human-interface-guidelines/scroll-views |
| R16 | Material Design 3《Navigation bar》 | 导航切换行为（保留/重置滚动位置）需一致；固定底栏不得永久挡住内容 | https://m3.material.io/components/navigation-bar/guidelines |
| R17 | Material Design《Navigation transitions》 | 动效用于表达层级与空间关系，而非无目的位移 | https://material.io/design/navigation/navigation-transitions.html |
| R18 | Laws of UX / NN/G《Psychology for UX: Study Guide》 | 接近律（Law of Proximity）、选择过载、空间记忆、心智模型 | https://lawsofux.com/ ｜ https://www.nngroup.com/articles/psychology-study-guide/ |
| R19 | NN/G《4 Principles to Reduce Cognitive Load in Forms》 | 结构 / 透明 / 清晰 / 支持；单列、逻辑分组、渐进披露 | https://www.nngroup.com/articles/4-principles-reduce-cognitive-load |

---

## 2. 真实浏览器核验方法与原始数据

- 工具：Chrome headless（`--headless=new --no-sandbox --disable-gpu`）+ CDP（`ux-cdp.mjs` 模式），连接 `127.0.0.1:9344`；测试账号 `reader.qa.1798683151416@lingua.test`（只读浏览）。
- 视口：**1440×900（桌面）、1280×720（笔记本）、800×900（窄面板/平板）、390×844（手机）**。
- 页面：`#/home`、`#/video/v_demo_ai_risks`、`#/journey/j_ux48_probe`（逐句精听，页面内只读 fetch 桩）、`#/review`、`#/wordbook`。
- 截图存档：`c:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\ux48-shots\`（各视口 × 各页面 + 字幕遮挡/显示两态），测量数据：`report.json`、`measure2.json`。控制台错误 0 条。

### 2.1 问题 1：点击主页视频卡「向上滑」——证据与根因

| 项 | 内容 |
| --- | --- |
| **现象** | 在首页向下浏览后点击任一视频卡，页面不是瞬间切到新页顶部，而是出现一段约 200ms 的「向上滑 / 回弹到顶」动效，用户感到失控与等待。 |
| **视口与复现路径** | 1440×900（亦适用于全部视口）：`http://localhost:8010/#/home` → 滚动至 `scrollY=800` → 点击首张视频卡 `a[href^="#/video/"]`（实测 `#/video/v_demo_language?start=1`）。 |
| **代码位置** | `web/assets/styles.css:17` `html{scroll-behavior:smooth}`；`web/assets/js/app.js:323` `window.scrollTo({ top: 0, behavior: "auto" })`；辅助：`web/assets/styles.css:730-731` `.page-enter{animation:pageIn .3s ease}` + `@keyframes pageIn{from{opacity:0;transform:translateY(8px)}…}`。 |
| **确证实验（真实 rAF 采样）** | ① 计算样式：`getComputedStyle(document.documentElement).scrollBehavior === "smooth"`。② 直接调用 `window.scrollTo({top:0,behavior:"auto"})`（从 800 起）：`800 → 798(23ms) → 790(40ms) → 773(56ms) → 743(73ms) → 691(88ms) → 601(106ms) → 482(122ms) → 380(139ms) → 304(155ms) → 248(172ms) → 203(190ms)`，**确实是平滑缓动**。③ 真实点击视频卡轨迹：`800 → 101(20ms) → 98(35ms) → 81(48ms) → 43(64ms) → 24(80ms) → 14(98ms) → 8(113ms) → 4(131ms) → 2(147ms) → 0(226ms)`——hash 导航先完成瞬时大跳，随后 `app.js:323` 对剩余 ~100px 做缓动上滑。④ 对照实验：临时设 `document.documentElement.style.scrollBehavior='auto'` 后同样点击，首帧即 `0`，上滑消失。 |
| **根因判定** | CSSOM View 规范中 `ScrollBehavior: "auto"` 的语义是「由元素计算样式 `scroll-behavior` 决定」，**不是 `instant`**。因此 `app.js:323` 本意是「切页瞬时归零」，实际继承了 `styles.css:17` 的 `smooth`，与 hash 导航叠加出二次缓动。`.page-enter` 的 8px 上浮只在内容淡入时贡献 ≤8px / 300ms，不是「整页向上滑」的主因；但会强化「向上动」的感知。 |
| **违反的 UX 原则** | Jakob's Law / 一致性（R8、R1#4）：SPA 路由切换按行业惯例应瞬时归零；Apple HIG Scroll views（R15）：自动滚动只应在必要时进行且保留上下文；交互成本（R4）：非任务性动效增加等待与注意切换；动效应表达层级而非无目的位移（R17）。 |
| **用户成本** | 每次切页多约 200ms 无效等待；从「点卡片」到「看见新页」之间画面二次移动，破坏空间记忆（Spatial Memory），易误以为页面还在加载或误触；对前庭敏感用户更不友好。 |

### 2.2 问题 2：逐句精听无法一屏闭环——实测尺寸表

`renderSentenceStep()` 位于 `web/assets/js/pages-journey.js:1188-1450`；样式位于 `web/assets/styles.css:1411-1462`，叠加外壳 `styles.css:430-451,515-517,555-557`。

| 元素 | 1440×900 遮挡 / 显示 | 1280×720 遮挡 / 显示 | 800×900 遮挡 / 显示 | 390×844 遮挡 / 显示 |
| --- | --- | --- | --- | --- |
| 文档总高 `scrollHeight` | 900 / 900 | **857 / 872** | 900 / **939** | **987 / 1091** |
| 相对视口溢出 | 0 / 0 | **+137 / +152** | 0 / **+39** | **+143 / +247** |
| `.topbar` 高 | 68 | 68 | 60 | 60 |
| `.journey-top` + `.stepper` 底部 | 207 | 207 | 189 | 228 |
| `.journey-stage` 顶部 | 229 | 229 | 211 | 250 |
| `.video-stage-head` 高 | 60 | 60 | **109**（换行） | **130**（换行） |
| `.stage-progress` 底部 | 327 | 327 | 358 | 417 |
| `.sstep-player` 高 | **160** | **160** | **160** | **160** |
| `.sstep-controls` 底部 | 548 | 548 | 579 | 638 |
| `.sstep-sub` 底部 | 751 / **766** | 751 / **766**（>720） | 782 / 827 | **866 / 970**（>844） |
| `.sentence-dots` 底部 | 770 / **785** | 770 / **785**（>720） | 801 / 846（被 66px 底栏盖住） | **894 / 998**（>844） |
| `.sstep` / `.sstep-player` 宽 | **450 → 880** | **450 → 880** | **450 → 716** | **316 → 316** |

关键实测细节：

- **1280×720**：显示字幕后 `.sstep-sub` 底部 766px、`.sentence-dots` 底部 785px，均超出 720px；字幕中文行与术语 chip 被裁切，用户必须滚动才能完成「核对字幕」这一半闭环。即使遮挡态，圆点条也在视口外（770px）。
- **800×900**：遮挡态勉强一屏；显示字幕后总高 939px，且 `.sentence-dots` 位于 841–846px，正落在 `styles.css:748` 的固定移动底栏（`height:calc(66px + env(safe-area-inset-bottom))`，即 834–900px）之下，被完全遮挡。
- **390×844**：遮挡态溢出 143px，显示态溢出 247px；字幕正文被固定底栏截断；同时 `.sstep-center .vp-bigplay`（70px 居中）与 `.sstep-audio-card strong`（左上「第 4 句 · 纯音频精听」）在 316px 宽音频卡内**直接重叠**（见 `390x844_journey_shown_v2.png`）。
- **布局跳变**：`.sstep{max-width:880px;margin:0 auto}`（`styles.css:1411`）处于 `.journey-stage{display:flex;flex-direction:column}`（`styles.css:444`）中且未设 `width:100%`，导致宽度由内容撑开：遮挡态 450px，显示字幕后瞬间跳到 880px（1440/1280）或 716px（800）。**点击「显示字幕」会让「上一句 / 重播本句 / 下一句」三个按钮整体水平位移 215px**，违反 Fitts's Law 与空间稳定性。
- **进度信息冗余**：顶部已有 `.stage-progress`（`pages-journey.js:1218`）且 `.video-stage-head` 已有「第 4 / 17 句」，底部又渲染 17 个 `.s-dot`（`pages-journey.js:1253`），既重复又非标准进度指示（R11 明确批评底部圆点作进度计）。
- **触控目标偏小（实测）**：`.sstep-controls .btn` 高 35px、`.sstep-sub-toggle button` 高 29px、`.sstep-speed-btn` 高 33px，均低于 WCAG 2.5.5 建议的 44px（满足 AA 24px 底线但不符合顺序高频任务的最佳实践）。

| 项 | 内容 |
| --- | --- |
| **现象 / 复现路径** | 同上；关键代码 `pages-journey.js:1214-1253`（`shell()` 在 `:278-293`），`styles.css:1411-1462`、`styles.css:430-451,515-517,555-557`。 |
| **违反原则** | 折线内闭环与交互成本（R4、R9、R10）；Fitts's Law（R6，顺序控件应紧邻且足够大）；认知负荷与极简（R1#8、R2、R3）；进度可见性（R1#1、R11）；WCAG 2.5.5 / 2.4.11（R13、R14）；Apple HIG 避免同向嵌套滚动（R15）。 |
| **用户成本** | 每听一句至少 1–2 次滚动（看字幕、点下一句），17 句累计约 20–34 次额外滚动；控制项位置随字幕状态跳变，易误点；移动端底栏遮住进度点；音频卡 160px + 大播放按钮纯粹占用本就稀缺的垂直空间。 |

### 2.3 全界面其他实测证据

| 编号 | 页面 / 视口 | 观测数据 | 代码位置 |
| --- | --- | --- | --- |
| O1 | `#/review` 1280×720 | 空态（0 到期、0 新词）下「开始复习（0 个词）」主按钮仍为可点击绿色主按钮，点击后进入空会话 | `pages-review.js:118` |
| O2 | `#/wordbook` 1280×720 | 空态卡片有明确引导「去挑一节精听课」，体验良好；但顶部同时出现「全部 0 / 单词 0 / 短语 0 / 全部状态 / 新加入 0 / 学习中 0 / 已掌握 0」共 7 个零值标签，密度过高 | `pages-wordbook.js` |
| O3 | `#/video/v_demo_ai_risks` 1280×720 | 文档高 3910px，首屏 720px 内仅露出标题、播放器上半与右侧词表；字幕句区、重点词汇操作需滚动；「开始精听之旅」在首屏可见良好 | `pages-video.js`、`styles.css` |
| O4 | `#/home` 1280×720 | 文档高 2822px；Hero 高约 380–440px，首个课程卡被推到 720px 折线附近，需滚动才能浏览课程列表 | `pages-library.js`、`styles.css` hero-home |
| O5 | 全站配色 | `--muted:#6d7f79` 对白 4.23:1（<AA 4.5）；`--muted-2:#96a39e` 对白 2.62:1（<AA 4.5，且 <大字 3:1）；移动底栏 `#7b8b85` 对白 3.58:1；`--muted` 对 `--canvas` 3.90:1 | `styles.css:2-3,748` |
| O6 | `#/journey` 阶段切换 | 5 处 `window.scrollTo({top:0,behavior:"smooth"})`，而路由切页本意瞬时归零，策略不一致 | `pages-journey.js:114,120,126,939,1639` |
| O7 | `#/journey` 渲染 | `let y = window.scrollY;` 声明后未使用，无滚动位置保持/恢复策略 | `pages-journey.js:307` |
| O8 | 全站动效 | 已有 `@media(prefers-reduced-motion:reduce)` 将 `scroll-behavior` 置 `auto`，可作为改动的回归基线 | `styles.css:805-806` |

---

## 3. 逐条问题卡片（证据 / 原则 / 用户成本）

### P0-01 主页点击视频卡非预期上滑
- **现象**：见 §2.1。
- **视口与复现路径**：全视口；1440×900 首页 `scrollY=800` → 点视频卡。
- **代码位置**：`web/assets/styles.css:17`、`web/assets/js/app.js:323`、`web/assets/styles.css:730-731`。
- **违反原则**：R1#4 一致性、R8 Jakob's Law、R15 Apple HIG 自动滚动、R4 交互成本、R17 动效语义。
- **用户成本**：每次切页 +200ms 无效等待 + 画面二次移动打断空间记忆 + 前庭不适风险。

### P0-02 逐句精听无法一屏闭环
- **现象**：见 §2.2 实测表。
- **视口与复现路径**：1280×720 / 800×900 / 390×844；`#/journey/:id` → 逐句精听 → 显示字幕 → 核对 → 下一句。
- **代码位置**：`pages-journey.js:1214-1253`、`styles.css:1411-1462`、`styles.css:430-451,515-517,555-557,748`。
- **违反原则**：R4/R9/R10 折线内完成任务、R6 Fitts's Law、R1#1/#8、R11 进度指示、R13/R14。
- **用户成本**：17 句 × 1–2 次滚动；字幕与按钮跨折线分离，眼睛与手指往返；移动端底栏遮挡进度点。

### P0-03 字幕切换造成容器宽度 450→880px 跳变
- **现象**：遮挡态 450px、显示态 880px（1440/1280）或 716px（800），三个控制按钮随之水平位移约 215px。
- **视口与复现路径**：1440×900 / 1280×720 / 800×900；逐句精听点「显示字幕 / 遮挡字幕」。
- **代码位置**：`styles.css:1411`（`.sstep` 缺 `width:100%`）、`styles.css:444`（`.journey-stage` flex 列）、`pages-journey.js:1315-1326`（`applySubMaskUi` 原地替换 `#sDisplay`）。
- **违反原则**：R6 Fitts's Law（目标位置突变）、R1#1 可预见性、R18 空间记忆、R8 一致性。
- **用户成本**：每次核对字幕都要重新定位按钮，连续精听时反复「找按钮」，易误点上一句/跳过。

---

## 4. 具体修改方案（P0 / P1 / P2）

> 本节为**方案草案**，本次任务未实施任何代码修改。所有改动集中在 `styles.css`、`app.js`、`pages-journey.js`、`pages-review.js` 四个文件，互不阻塞。

### 4.1 【P0-01】消除主页上滑（推荐 A+B 双保险）

**方案 A（主改，推荐）：移除全局平滑，保留局部显式平滑**

```css
/* web/assets/styles.css:17 */
html{scroll-behavior:auto}          /* 或整行删除，浏览器默认即 auto */
```

- 不需要改阅读器：`pages-reader.js:723`（目录跳词汇）与 `pages-reader.js:995`（锚点）已显式传 `behavior:"smooth"`，**不受影响**；`pages-video.js:604` 的 `cur.scrollIntoView({ block:"nearest", behavior:"smooth" })` 亦显式传 smooth，保持不变。
- `pages-journey.js:114,120,126,939,1639` 的 5 处显式 smooth 保留（阶段跃迁需要方向感），但建议评估其中 939/1639 改为 `instant` 以保持与路由切页一致。
- `styles.css:805-806` 的 `prefers-reduced-motion:reduce` 兜底保留。

**方案 B（防御性补强）：路由归零显式瞬时**

```js
/* web/assets/js/app.js:323 */
window.scrollTo({ top: 0, behavior: "instant" });
```

- `behavior:"instant"` 在 CSSOM View 规范中强制忽略 CSS `scroll-behavior`，Chrome 实测有效；即使未来有人重新给 `html` 加平滑，也不会复现本问题。
- 兼容兜底（若需支持极老引擎）：`document.documentElement.style.scrollBehavior="auto"; window.scrollTo(0,0); document.documentElement.style.scrollBehavior="";`，但不推荐优先使用。

**`.page-enter` 处理（辅助）**：`styles.css:730-731` 的 8px `translateY` 不是主因，可保留；若老大要求「完全无上浮感」，改为纯淡入 `@keyframes pageIn{from{opacity:0}to{opacity:1}}`（不写 transform），消除叠加的垂直位移。

**回归点**：
1. 1440×900 首页 `scrollY=800` 点视频卡 → 首帧 `scrollY=0`，轨迹为单帧归零，无 100px 缓动。
2. `#/read` 点击目录/词汇锚点 → 仍平滑滚动（`pages-reader.js:723,995`）。
3. `#/video/:id` 跟随字幕 `scrollIntoView` → 仍平滑（`pages-video.js:604`）。
4. `prefers-reduced-motion:reduce` 下所有动画与滚动瞬时生效。
5. 浏览器后退返回首页时，阅读位置策略与改动前一致（不破坏 `history` 行为）。

---

### 4.2 【P0-02 / P0-03 / P1-01~04】逐句精听一屏化改造

#### 4.2.1 目标 DOM 结构（`pages-journey.js:1214-1253` 替换 `shell(...)` 的 `inner`）

```html
<div class="video-stage-head sstep-title-row">        <!-- 只留标题 + 句数 + 跳过按钮，删说明 <p> -->
  <div><h2>逐句精听 <span class="badge" id="sstepCounter">第 4 / 17 句</span></h2></div>
  <button class="btn ghost sm" id="skipAllSentencesBtn" type="button">跳过逐句，去英文复述</button>
</div>
<div class="stage-progress sstep-progress" role="progressbar"
     aria-valuemin="0" aria-valuemax="17" aria-valuenow="3" aria-label="逐句精听进度">
  <span style="width:18%"></span>
</div>                                               <!-- 顶部唯一整体进度条 -->

<div class="sstep" id="sentenceStep">
  <div class="sstep-player sstep-audio-player">       <!-- 64px 横向音频条，纯音频，无视频 -->
    <audio id="jClipAudio" class="sstep-audio" preload="auto" src="…"></audio>
    <div class="sstep-audio-card" id="sstepAudioCard" role="button" tabindex="0"
         aria-label="播放本句音频">
      <span class="sstep-audio-ico">headphones</span>
      <div class="sstep-audio-meta">
        <strong>第 4 句</strong>
        <small id="sstepAudioState">点击播放本句</small>
      </div>
    </div>
    <div class="sstep-speed" id="sstepSpeed">…0.75× / 1.0× / 1.25×…</div>
    <!-- 删除 .sstep-center / .vp-bigplay 70px 中心大播放键；
         播放/重播统一由音频条 + 「重播本句」按钮承担，消除 390 宽重叠 -->
  </div>

  <div class="sstep-controls" role="group" aria-label="句子控制">  <!-- 紧邻字幕，间距 8px -->
    <button class="btn outline sm" id="sstepPrevBtn" type="button">上一句</button>
    <button class="btn soft sm"   id="sstepReplayBtn" type="button">重播本句</button>
    <button class="btn sm"        id="sstepNextBtn" type="button">下一句</button>
  </div>

  <div class="sstep-sub" id="sstepSub" data-state="masked">        <!-- 与控件间距 8px -->
    <div class="sstep-sub-head">
      <span class="sstep-sub-title">字幕</span>
      <div class="sstep-sub-toggle" role="group" aria-label="字幕遮挡">
        <button type="button" class="active" data-submask="1">遮挡字幕</button>
        <button type="button" data-submask="0">显示字幕</button>
      </div>
      <!-- 删除 .sstep-sub-hint（占 1 行，信息并入按钮 title/aria-label） -->
    </div>
    <div id="sDisplay">…subtitleInner(masked)…</div>
  </div>
</div>
<!-- 删除 <div class="sentence-dots">…</div> 整块（pages-journey.js:1253）及 styles.css:555-557,1452 -->
```

要点：
- **取消底部圆点条**：进度只由顶部 `.stage-progress` + `第 n / total 句` 文本表达；`applySubMaskUi()`（`:1315`）同时更新 `#sstepSub.dataset.state`，CSS 按状态给 `#sstepSub` 固定 `min-height`，避免整卡高度抖动。
- **音频条与字幕紧邻、控制条夹在中间**，符合 Fitts's Law「顺序控件近距离」与接近律（R6、R18）；「重播本句」与「下一句」在同一水平行，手指不离开底部舒适区。
- **DOM 原地更新字幕**机制保留（不中断音频播放），只替换 `#sDisplay` 内容；`shell()` 在 `pages-journey.js:278-293` 可给 `<div class="journey-stage flush">` 增加 `sstep-compact` 类，仅逐句步骤生效，不影响听词认词 / 复述 / 完成页。

#### 4.2.2 CSS 尺寸预算与关键规则（`styles.css`）

仅逐句步骤启用紧凑布局（推荐 `.journey-stage.flush.sstep-compact` 作用域），**不动其他阶段**：

```css
/* 外壳压缩（仅逐句精听步骤） */
.journey-stage.flush.sstep-compact{padding:12px 14px;min-height:0}
.journey-top{margin-bottom:8px}
.stepper{padding:6px 12px;margin-bottom:8px}
.sstep-compact .video-stage-head{margin-bottom:6px}
.sstep-compact .video-stage-head h2{font-size:17px}
.sstep-compact .video-stage-head p{display:none}       /* 删长说明，节省 20–50px */
.sstep-compact .stage-progress{margin-bottom:8px}      /* 顶部唯一整体进度条 */

/* 一屏核心：固定宽度，消除 450→880px 跳变 */
.sstep{width:100%;max-width:880px;margin:0 auto}

/* 音频区：160px → 64px 横向条 */
.sstep-audio-player,.sstep-audio-card,.sstep-noclip{min-height:64px}
.sstep-audio-card{flex-direction:row;align-items:center;gap:12px;padding:10px 16px}
.sstep-audio-ico{width:36px;height:36px;margin:0}
.sstep-audio-card strong{font-size:14px}
.sstep-audio-card small{font-size:11.5px}
.sstep-center{display:none!important}                  /* 移除 70px 中心大播放键 */

/* 控制条与字幕紧邻、触控目标 ≥44px（WCAG 2.5.5） */
.sstep-controls{display:grid;grid-template-columns:1fr 1.3fr 1fr;gap:8px;margin:8px 0}
.sstep-controls .btn{min-width:0;min-height:44px}
.sstep-sub{padding:10px 14px}
.sstep-sub-head{gap:8px;margin-bottom:6px}
.sstep-sub-toggle button{min-height:36px;padding:6px 12px}
.sstep-sub-hint{display:none}
.sstep-sub[data-state="masked"]{min-height:82px}
.sstep-sub[data-state="shown"]{min-height:150px}
.sub-masked{padding:12px;gap:2px}
.sub-shown .s-en{font-size:17px;line-height:1.45}
.sub-shown .s-zh{font-size:12.5px;margin-top:4px}
.sub-shown .s-terms{margin-top:6px;gap:4px}
.sstep-speed-btn{min-height:36px}
```

**1280×720 垂直预算**：topbar 68 + content padding-top 14 + journey-top 36 + stepper 36 + stage padding 24 + 标题行 28 + 进度条 6 + 音频条 64 + 控制条 44 + 字幕卡 150 + 各间距约 70 ≈ **540px**，余量约 180px；即使英文句较长（3 行）也 ≤ 640px，无需滚动。
**800×900 / 390×844**：移动底栏 66px，可用高度 834 / 778px；窄屏下将 `.sub-shown .s-en` 降至 15px、`.sstep-sub-head` 提示隐藏、术语 chip 单行省略，预计 620–700px，仍不滚动。

#### 4.2.3 字幕显示 / 遮挡两态交互草案

| 状态 | 视觉与高度 | 交互 | 即时反馈 |
| --- | --- | --- | --- |
| **遮挡态（默认）** | `.sstep-sub[data-state="masked"]`，约 82px；斜纹占位卡「字幕已遮挡 · 点此核对」 | 点占位卡任意处或「显示字幕」→ 显示态；音频继续播放不中断 | toggle 高亮切换 + 占位文案替换，无位置/宽度跳变 |
| **显示态** | `.sstep-sub[data-state="shown"]`，约 150–180px；英文（可点词查词/加词本）+ 中文 + 术语 chip | 点「遮挡字幕」→ 遮挡态；点词卡不触发音频中断 | `#sstepSub` 高度变化但宽度与上方控件位置不变；`aria-pressed` 同步 |

#### 4.2.4 交互与效率增强（P2）

- 键盘快捷键：`Space` 播放/重播本句、`←` 上一句、`→` 下一句、`H` 切换字幕；在 `renderSentenceStep()` 绑定并在 `cleanupStageMedia()` 注销，避免与页面其他快捷键冲突。
- `render()`（`pages-journey.js:307`）中未使用的 `let y = window.scrollY` 改为在逐句步骤内显式保持 `scrollY=0`（因为已一屏化），避免阶段切换时遗留滚动位置。

#### 4.2.5 逐句精听验收标准

1. 1280×720、800×900、390×844 三视口下，遮挡态与显示态均满足 `document.documentElement.scrollHeight <= innerHeight`（或全部核心控件 `bottom <= innerHeight - 移动底栏高`），「听一句→核对字幕→下一句」**0 次滚动**。
2. 连续点击「下一句」5 次，不出现任何页面滚动或控件水平位移。
3. 遮挡↔显示切换前后 `.sstep` 宽度差 **0px**，`#sstepPrevBtn / #sstepReplayBtn / #sstepNextBtn` 的 `getBoundingClientRect()` 坐标差 **0px**。
4. 页面 DOM 中不存在 `.sentence-dots` / `.s-dot`；顶部 `.stage-progress` 与「第 n / total 句」数值一致。
5. 三个主按钮与字幕切换按钮实测高度 ≥44px（字幕切换 ≥36px 且满足 WCAG 2.5.8 24px 底线），390×844 下无元素重叠、无被固定底栏遮挡。
6. `prefers-reduced-motion:reduce` 下字幕切换与进度条动画关闭，音频播放不中断。

---

### 4.3 全界面其他 P0 / P1 / P2 问题与验收标准

| 编号 | 级别 | 页面与问题 | 证据（代码 / 实测） | 改法 | 验收标准 |
| --- | --- | --- | --- | --- | --- |
| **P0-01** | P0 | 主页点视频卡上滑 | `styles.css:17` + `app.js:323`；§2.1 轨迹 | §4.1 A+B | 首帧归零，阅读器锚点保留平滑 |
| **P0-02** | P0 | 逐句精听需滚动 | §2.2 表；1280×720 +152px、800×900 底栏遮挡 | §4.2 | 三视口 0 滚动闭环 |
| **P0-03** | P0 | 字幕切换宽度跳变 | 450→880px；`styles.css:1411` | `.sstep{width:100%}` | 切换前后按钮坐标差 0px |
| **P1-01** | P1 | 音频区 160px 过高、390 宽播放键压字、触控目标偏小 | `styles.css:1413-1420,1434-1441`；实测 35/29/33px | 64px 横向条、删中心大播放键、主按钮 ≥44px | 无重叠，目标 ≥44px（WCAG 2.5.5） |
| **P1-02** | P1 | 底部 `.sentence-dots` 冗余且非标准进度计 | `pages-journey.js:1253`、`styles.css:555-557,1452`；R11 | 删除，顶部统一进度条 | DOM 无圆点条 |
| **P1-03** | P1 | 页头/说明占 229px（1280×720 的 32%） | `styles.css:431,437,444,451,515-517` | 压缩 margin/padding、隐藏长说明 | 核心区起点由 y=341 提前至 ≤y=250 |
| **P1-04** | P1 | journey 阶段切换 5 处 smooth 与路由策略冲突 | `pages-journey.js:114,120,126,939,1639` | 939/1639 改 `instant`，或全部统一评估 | 阶段跃迁无多段缓动 |
| **P1-05** | P1 | 今日复习空态「开始复习（0 个词）」可点 | `pages-review.js:118` | `due_total + recommended_new_count === 0` 时 `disabled` 并附「去单词本加词」引导 | 0 任务时按钮不可点，有明确下一步 |
| **P1-06** | P1 | 文本对比度不足 | `styles.css:2-3,748`；4.23 / 2.62 / 3.58:1 | `--muted` 调至 ≤#5c6f69（≥4.7:1）、`--muted-2` 调至 ≤#6b7a74（≥4.5:1）、移动底栏文字改 `--ink-2` | 正文小字 ≥4.5:1（WCAG 1.4.3 AA） |
| **P1-07** | P1 | 视频详情页信息过长（3910px），首屏仅见播放器上半 | `#/video/v_demo_ai_risks` 1280×720 实测 | 精简页头元信息行、把「开始精听」与播放器/字幕控制收进首屏，词表折叠为可展开面板（渐进披露 R5） | 1280×720 首屏可见播放器 + 「开始精听」+ 字幕切换入口 |
| **P2-01** | P2 | 首页 Hero 过高，课程列表被推至折线下 | `#/home` 1280×720 实测；`pages-library.js` | Hero 高度压缩 20–25%，课程卡上移 | 1280×720 首屏至少露出 1 张完整视频卡 |
| **P2-02** | P2 | 侧栏分组标签「学 / 记 / 工具」语义隐晦且对比度低 | `styles.css` `.nav-group-label`、R1#2/#6 | 改为「学习 / 复习与词库 / 工具」，颜色提至 AA | 标签无需解释即可理解 |
| **P2-03** | P2 | 逐句精听无键盘快捷键 | `pages-journey.js:1270-1430` | 加 Space/←/→/H | 全程键盘可完成闭环 |
| **P2-04** | P2 | 单词本空态零值标签过多（7 个 0） | `#/wordbook` 1280×720 实测 | 空态隐藏统计条，仅留空态引导卡 | 空态仅 1 个主 CTA |

---

## 5. 交付与回归清单（给老大猫头鹰）

- [ ] **P0 三项优先落地**：`styles.css:17` + `app.js:323`（主页瞬时归零）；逐句精听 DOM/CSS 一屏化；`.sstep` 固定宽度。
- [ ] 三视口（1440×900 / 1280×720 / 800×900，补 390×844）逐句精听遮挡态与显示态各截一张，验证 0 滚动、0 重叠、0 宽度跳变。
- [ ] 回归阅读器锚点平滑滚动、视频页字幕跟随滚动、`prefers-reduced-motion` 降级。
- [ ] P1 逐项排期：触控目标 ≥44px、空态防错、对比度 AA、视频页首屏收敛、journey 滚动策略统一。
- [ ] 视觉与交互回归完成后，再由老大统一重建 `docs-hub/INDEX.md` 与处理 git/Vikunja；**本任务未执行任何写入操作**。

---

*编制：用户体验设计-04 ｜ 2026-12-31 ｜ 向老大猫头鹰汇报*
