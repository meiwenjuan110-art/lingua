# LINGUA 网页端（桌面）用户旅程与四维体验基线

> 日期：**2026-12-31** ｜ 任务号：Vikunja **#49**「网页端用户旅程走查与四维体验基线」
> 负责人：**用户体验设计-04**（已有档案 `a-30`，复用，不新建员工）｜ 汇报对象：**老大猫头鹰**（`report_to=lead`）
> 项目根目录：`C:\lingua-video` ｜ 本地：`http://localhost:8010` ｜ 线上：`https://lingua.meiwenjuan.cn`（静态文件同源）
> 范围：**仅网页端桌面**（手机端由用户体验设计-03 负责，本报告不测手机端）
> 性质：**只读调研 + 单份文档**。未修改任何代码 / CSS / HTML、未 git 提交、未改 `agents.json` / `ratings.json` / Vikunja、未写入任何生产数据（精听之旅全部阶段通过 CDP `Fetch` 拦截返回内存构造态，不调用任何写接口）。

---

## 0. 一页结论

1. **四维基线（桌面，2026-12-31）**：**审美 8.5 ｜ 易用性 7.5 ｜ 交互性 8.5 ｜ 丝滑度 8.0**（各 1–10；打分口径见 §3，后续每次修改后按同一口径复评）。
2. **#48 已修项确认全部生效**：路由切换瞬时归零（`app.js:323` `behavior:"instant"` + `styles.css:17` `scroll-behavior:auto`，实测 `scrollY=900` 点卡后首帧/22ms 即 `0`）；逐句精听 `.sstep-compact` 一屏闭环（`1280×720`、`1024×768` 遮挡/显示两态 `scrollHeight` 与视口齐平，核心控件 `bottom ≤ 571 < 720`）；速度菜单无裁切；复习 0 任务禁用（`pages-review.js:118`）；AA 主色对比度达标（`--muted #5c6f69` 对白 5.34:1）。**本报告不重复报上述已修问题。**
3. **本轮唯一 P0（仅 CSS）**：`1280×720` 与 `1024×768` 下，`.sidebar` 为 `position:sticky;height:100vh` 且无内部滚动，侧栏内容高 827/866px，导致「今日精听建议」卡片被裁、**用户身份与「退出登录」按钮永久不可见**（滚动整页 2171px / 2517px 后坐标仍 `y=782/818`，不随页面滚入视口），并使所有页面凭空多出 111/98px 无效滚动。
4. **Chrome 159 vs Edge 159：同视口零渲染差异**。4 个视口直出截图 MD5 完全一致，CDP 几何逐元素比对无差异；此前观测到的 8px 位移来自 `.page-enter` 0.3s 动画截帧相位，非浏览器差异。
5. **P0 1 项 ｜ P1 4 项 ｜ P2 5 项**（仅 CSS 5 项、涉及 JS 5 项），详见 §5。

---

## 1. 核验方法与设备矩阵（可复现）

### 1.1 浏览器与视口

| 项 | 配置 |
| --- | --- |
| Chrome | `C:/Program Files/Google/Chrome/Application/chrome.exe`（`159.0.8154.113`） |
| Edge | `C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`（`159.0.4402.78`） |
| 视口（4 种） | `1920×1080`、`1440×900`、`1280×720`、`1024×768` |
| 直出截图参数 | `--headless=new --disable-gpu --no-sandbox --hide-scrollbars --window-size=W,H --virtual-time-budget=4000 --user-data-dir=<独立临时目录> --screenshot=<路径>` |
| 登录态 CDP | `--remote-debugging-port=9341`（固定）+ 独立 `--user-data-dir`，`Emulation.setDeviceMetricsOverride` 切视口；参考 `ux-cdp.mjs` |
| 账号 | `reader.qa.1798683151416@lingua.test`（只读浏览；`POST /api/v1/auth/login` 返回 `token` 写入 `localStorage.lingua_token`） |
| 只读保障 | 精听之旅 `#/journey/j_ux49_probe` 通过 `Fetch.enable` 拦截 `/api/v1/journey/*` 与 `POST /api/v1/wordbook`，返回基于只读 `GET /api/v1/videos/v_demo_ai_risks` 构造的内存态；其余页面仅 GET |

### 1.2 覆盖页面与证据存档

- 旅程页：`#/home` → `#/video/v_demo_ai_risks`（含 `?start=1` 弹窗态与无参详情态）→ `#/journey/j_ux49_probe`（听词认词引导 / 听词认词答题 / 逐句精听遮挡↔显示 / 语速菜单 / 连续下一句 / 英文复述 / 完成奖章）→ `#/review` → `#/wordbook` → `#/read` 与 `#/read/demo` → `#/account`。
- 截图与原始测量：`C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\ux49-shots\<browser>_<W>x<H>\`（每轮 15 张 PNG + `metrics.json`），直出哈希对照：`ux49-cli\`，补充探针：`ux49-diff.mjs` / `ux49-extra.mjs` / `ux49-sidebar.mjs`。
- 控制台错误：**8 轮 × 15 页均为 0 条**。
- **环境说明**：测试账号与并行员工共用，词语/复习数量在走查期间会变化（如单词本从 0 变为 1、今日复习建议变为 9），因此本报告只将**跨浏览器、跨视口稳定复现的几何/交互事实**计入问题清单，不把数据波动判为缺陷。

---

## 2. 桌面端完整用户旅程地图

判读口径：核心闭环以「能否在首屏以最小交互成本完成」为准；`1280×720` 为笔记本基准，`1024×768` 为窄桌面基准。

| 阶段 | 用户目标 | 操作 | 期待 | 实际（实测） | 摩擦点 / 级别 |
| --- | --- | --- | --- | --- | --- |
| **1. 首页 `#/home`** | 找到并进入一堂精听课，掌握今日学习量 | 浏览 Hero → 看 4 个统计卡 → 搜索/筛课程 → 点课程卡 | 首屏见课程、数据可信、点击即达 | `1920×1080` Hero 386px、`1440×900` 386px；`1280×720` Hero 475px、`1024×768` 465px（标题折 3 行），统计卡与「继续学习」卡占去余高，首个课程卡落在折线下；从 `scrollY=900/700` 点卡瞬时归零并打开「开始精听」方案弹窗 | 窄桌面 Hero 过高、课程卡需滚（P2-01）；`1024×768` 侧栏用户/退出不可见（P0-01） |
| **2. 视频详情 `#/video/:id`** | 看懂视频、切字幕、加点词、启动精听之旅 | 看播放器 → 切「中英/仅英文/仅中文/关闭/沉浸/逐词」与语速 → 浏览右侧重点词汇 → 点「开始精听之旅」 | 播放器与「开始精听」首屏可见，字幕/语速控件好点，词表清晰 | `1280×720`「开始精听之旅」`y=220`、`player` `y=287..761`（下沿超 41px）、右侧词表 `y=287..901`，文档 3889px；`1024×768` `player` `y=305..739` 全在屏内、文档 4505px。字幕/语速按钮高 **29px**（`.sub-btn,.speed-btn`），`1024` 下折成 2 行。易混词 chip 文本被压至 50px 宽裁切 | 工具按钮偏小（P1-01）；易混词裁切（P1-02）；词表需滚动属长内容合理成本 |
| **3. 精听之旅·听词认词** | 先听整句/单词再看拼写与释义，逐词通过 | 引导页 → 点播放圆钮/「听整句」→「查看单词」→「查看意思」→ 听/看两组判断 → 可选跳过 | 自动播放、步骤清晰、判断反馈即时、可不滚动完成 | 引导页 `1280×720` 超出 456px（说明性一屏，可接受）；答题页 `1440×900` 900/900 一屏，`1280×720` +175px、`1024×768` +115px（主要来自侧栏溢出 111/98px）；美音/英音切换、原句展开、口音预取均正常；`#listenOrb` 内部 `scrollWidth 160 > clientWidth 132` 无外溢 | 窄桌面无效滚动来自 P0-01；引导文案偏长（可接受） |
| **4. 精听之旅·逐句精听** | 「听一句 → 核对字幕 → 下一句」0 滚动闭环 | 自动播本句 → 遮挡态听 → 点「显示字幕」核对 → 点词查词/加词本 → 切语速 → 下一句 | 控件位置稳定、音频不中断、进度清楚、一屏完成 | **已达成一屏化**：`1280×720` 与 `1024×768` 遮挡态/显示态/连点 3 次下一句均 `scrollHeight` 与视口齐平（仅侧栏溢出量）；`.sstep` 宽 880px（`1280+`）/734px（`1024`），切换前后 **0px 跳变**；主按钮 44px、字幕/语速 36px；音频自动播放不因字幕原地更新中断；语速菜单完整展开无裁切。摩擦：字幕卡 82→150px 高度突变无过渡；语速菜单上弹覆盖 stepper 末两关 | 高度突变/进度条无动画（P2-02）；无键盘快捷键（P2-03） |
| **5. 精听之旅·后续阶段（复述 / 完成）** | 英文复述并提交，获得奖章与下一步 | 看提示 → 录音或手动输入 → 提交 / 跳过 → 看奖章与反馈 → 加词本 / 再练一遍 | 提示明确、可跳过、结果可行动 | 复述页 `1920` 一屏、`1440` +3px、`1280` +183px、`1024` +235px（含侧栏溢出）；完成页 1419–1419+（奖章+统计+反馈+4 个 CTA，长页面合理）。「跳过英文复述」有二次确认 | 阶段切换仍有 3 处 `smooth` 与路由 `instant` 不一致（P1-04） |
| **6. 今日复习 `#/review`** | 看清今日任务量、选模式、开始复习或调目标 | 看 4 张统计卡 → 选练习模式 → 点「开始复习」→ 调每日目标 | 有任务时一键开始，0 任务时禁用且给下一步 | **0 任务时「今日暂无待复习」按钮禁用**并附「去单词本加词 ›」（已修生效）；有建议新词时按钮恢复「开始复习（n 个词）」；7 天量/未来到期/目标设置清晰 | 无新增 P0/P1；`1280` 文档 1124px 需滚动属信息密度合理 |
| **7. 单词本 `#/wordbook`** | 搜词、筛状态、听发音/录发音、去复习 | 搜索 → 类型/状态 chip → 卡片听 US/UK、录音、看例句与易混词 | 筛选一把到位、空态引导明确、卡片信息不拥挤 | 空态有明确「去挑一节精听课」CTA；但顶部同时出现 7 个零值标签（全部 0 / 单词 0 / 短语 0 / 全部状态 / 新加入 0 / 学习中 0 / 已掌握 0）+ 4 行工具栏 + 4 个统计 chip；有词时 `.wb-card .cf-chip-main` 仍存在轻微内部溢出 | 空态零值密度过高（P2-05）；易混词裁切（P1-02） |
| **8. 阅读器 `#/read` → `#/read/demo`** | 选文章、调辅助程度/语言优先级、读文并查词 | 文章列表 → 点文章 → 切 Light/Balanced/Detailed 与 English First/Chinese First → 读正文、点词、看文末词汇 | 排版舒适、辅助态即时生效、目录/词汇可达 | 列表一屏；文章 `1280×720` 1717px、`1024×768` 1777px（长文合理滚动）；文末词汇卡 `y=1350/1418`；目录/词汇锚点显式 `behavior:"smooth"`（保留）；辅助程度按钮 32px（`.rd-seg-btn`） | 无新增 P0/P1；部分辅助按钮 32px 略低于 36px（并入 P1-01 口径） |
| **9. 设置/个人中心 `#/account`** | 改昵称、改密码、退出登录 | 填资料保存 / 填三组密码修改 / 点退出 | 表单清晰、账号可达、随时可退出 | 表单卡片双列，一屏完成；**但 `1280×720` 与 `1024×768` 下侧栏「退出登录」按钮不可见**（见 P0-01），页面内「退出登录」按钮可用 | **P0-01（退出入口在窄桌面侧栏不可达）** |

---

## 3. 四维体验评分（基线口径，可复用）

### 3.1 评分标尺（后续每次修改后沿用此口径）

| 分档 | 通用锚点 |
| --- | --- |
| 9–10 | 全视口无阻塞、无冗余成本、反馈即时且动效语义一致，仅剩审美偏好级优化 |
| 8–8.9 | 核心闭环顺畅，存在明确的局部摩擦（次要点、对比度、非核心页面密度），无 P0 |
| 7–7.9 | 主流程可用，但存在影响导航可达性或跨视口一致性的 P0/P1，需先修再复评 |
| 6–6.9 | 核心任务需频繁滚动/定位或存在多处 P1，交互成本明显偏高 |
| ≤5 | 核心闭环断裂、高频误操作或大面积溢出 |

**计分方式**：每维拆 4 个子项（各 1–10），取算术平均后四舍五入到 0.5；每次复评需先列子项分与变化量，再给总分，避免「单点印象分」。评分针对**桌面 4 视口 × Chrome/Edge**，不混入移动端。

### 3.2 四维打分与依据

| 维度 | 子项分（视觉一致性 / 排版层次 / 色彩可读 / 密度留白） | 得分 | 打分依据 |
| --- | --- | --- | --- |
| **审美** | 9.0 / 8.5 / 8.0 / 8.0 | **8.5** | `styles.css:2-15` 统一设计令牌（墨绿/石灰/米白、圆角 12–28px、双阴影层次、衬线英文标题），Hero 波形与奖章具品牌感；扣分项：`.sstep-sub-toggle` 未激活态 `#73827c` on `#f1f4ef` = **3.63:1**、`.nav-group-label` `#6b7a74` on `#fcfcf9` = **4.38:1**（AA 小字需 ≥4.5:1）；`1024` 下 Hero 标题 3 行、侧栏品牌副标题折 2 行；单词本空态与视频页右侧词表信息密度偏高 |
| **易用性** | 任务闭环 8.5 / 信息架构与导航 6.5 / 防错空态 9.0 / 可控一致 7.5 | **7.5** | 逐句精听 0 滚动闭环、复习 0 任务禁用、弹窗 Esc/焦点陷阱/焦点归还、空态引导均达 8.5–9；**P0-01 使窄桌面侧栏用户身份与退出入口永久不可达**，且全站多 98–111px 无效滚动，信息架构与导航降至 6.5；侧栏「学/记/工具」分组标签语义隐晦、单词本空态 7 个零值标签拉低可控性 |
| **交互性** | 反馈即时 9.0 / 动作可达 8.0 / 交互模型容错 9.0 / 键盘语义 8.0 | **8.5** | 字幕原地 DOM 更新不中断音频、`aria-pressed`/`role="progressbar"`/`aria-modal` 完备、语速切换 toast、409/410 冲突静默重同步、更多抽屉 `inert` + 焦点陷阱；扣分：逐句精听无 Space/←/→/H 快捷键、视频页字幕/语速按钮 29px、易混词 chip 裁切导致「点词看释义」信息缺失 |
| **丝滑度** | 路由切换 9.5 / 滚动 7.5 / 弹窗抽屉 8.5 / 字幕进度加载 7.0 | **8.0** | 见 §3.3 逐项判断 |

### 3.3 桌面端「丝滑度」专项判断

| 观察面 | 实测结论 | 判据与代码 |
| --- | --- | --- |
| **路由切换** | **很顺（9.5）**。`scrollY=900` 点首页视频卡后 rAF 采样首帧或 22ms 即 `scrollY=0`，无二次缓动；260ms 延迟 loading 兜底避免慢链路闪白；6 条路由切换后 `scrollY` 全为 0 | `app.js:323` `behavior:"instant"`、`styles.css:17` `scroll-behavior:auto`、`app.js:316-322`；残留 `.page-enter` 8px/0.3s 上浮淡入（`styles.css:730-731`）属轻微装饰性位移 |
| **滚动** | **有硬伤（7.5）**。`1280×720` 全站多 111px、`1024×768` 全站多 98px 无效滚动来自侧栏 sticky 溢出（P0-01）；阅读器目录/词汇锚点与视频字幕跟随显式 `smooth` 符合预期；journey 阶段切换 3 处 `smooth` 与路由 `instant` 策略冲突（P1-04） | `styles.css:34`、`pages-reader.js:723,995`、`pages-video.js:604`、`pages-journey.js:114,120,126` vs `939,1647` |
| **弹窗 / 抽屉** | **顺（8.5）**。打开 0.2s opacity + `translateY(10px) scale(.99)`；Esc / 点遮罩 / 焦点陷阱 / 焦点归还全部有效；「更多」抽屉带 `inert` + Tab 循环。扣分：关闭时 `innerHTML=""` 瞬时消失，无退场过渡（P2-04） | `ui.js:288-336`、`styles.css:404-407`、`app.js:219-240,398-411` |
| **字幕切换** | **基本顺（7.0）**。遮挡↔显示原地替换 `#sDisplay`，宽度 0px 跳变、音频不中断；但 `.sstep-sub` 高度 82→150px 突变且无 `transition`，下方留白突然变化（P2-02）；语速菜单上弹覆盖 stepper 末两关 | `pages-journey.js:1339-1350`、`styles.css:1488-1489,1429` |
| **进度条反馈** | **准但无动画（7.0）**。`第 n / 17 句`、顶部 `.stage-progress`、toast 三处口径一致，`.sstepNextBtn` 连点 3 次即时更新至第 7 句；进度条宽度直接赋值无过渡动画 | `pages-journey.js:1215-1218,1319-1328`、`styles.css:1472` |
| **加载态** | **顺（9.0）**。懒加载 chunk 期间保留旧页不闪白，>260ms 才显示 spinner；journey 进入与页面失败均有明确 spinner / 重试 | `app.js:6-20,313-322,350-370`、`pages-journey.js:216` |

---

## 4. 浏览器差异与 1024×768 窄桌面专项

### 4.1 Chrome 159 vs Edge 159

- **直出截图字节级一致**：4 个视口下 `chrome_*_home.png` 与 `edge_*_home.png` 的 MD5 完全相同（如 `1920×1080` 均为 `5a4a6092833819f128fc5ba56e7cd3c3`，`1024×768` 均为 `326bc82c45b8fe887f50895a0346e6c1`）。
- **CDP 几何逐元素比对**：`1440×900` 与 `1024×768` 下 `.topbar` / `.sidebar` / `.journey-top` / `.stepper` / `.sstep` / `.sstep-controls` / `.sstep-sub` / `.sidebar-foot` 坐标与尺寸 **0px 差异**；`navigator.userAgent` 仅末尾 `Edg/159.0.0.0` 不同，渲染引擎、字体栈、DPI 处理一致。
- **避免误判**：批量走查中曾出现 Edge 相对 Chrome 整体下移 8px，经复测确认是 `.page-enter` `@keyframes pageIn{from{transform:translateY(8px)}}` 的 0.3s 动画截帧相位差，**不是浏览器渲染差异**。
- **结论**：无需为 Chrome / Edge 写任何浏览器专属 hack；回归测试任选其一即可，但发布前仍建议双引擎各截一轮。

### 4.2 1024×768 窄桌面（是否拥挤 / 溢出 / 错位）

| 检查项 | 结果 |
| --- | --- |
| 水平溢出 | **0 处**。`document.documentElement.scrollWidth === innerWidth`（1024），全站无横向滚动条；所有页面 `overflowElements = 0` |
| 侧栏（宽 212px，`styles.css:735`） | **严重垂直溢出**：`.sidebar-foot` 高 204px、bottom 862px > 768px；`#sideLogoutBtn` `y=827`、`.side-user` `y=818`，滚动整页后仍 `y` 不变 → **永久不可见（P0-01）** |
| 顶部条 | 68px，面包屑 + 3 个按钮完整，无换行错位 |
| 首页 Hero | 高 465px（bottom 561），标题「把字幕关掉，让耳朵先醒过来。Listen closer.」折 3 行；课程卡被推到折线下（P2-01） |
| 视频详情 | `player` 434px（`y=305..739`）完整在首屏；字幕/语速工具条 3 行小按钮，`vocab-panel` `bottom=967` 需滚动；易混词 chip 文本仅 50px 可见（P1-02） |
| 逐句精听 | `.sstep` 734px，音频条/控制条/字幕卡全在屏内（`sub.bottom=567 < 768`），语速菜单完整展开不裁切，但覆盖 stepper 后两关；无重叠 |
| 单词本 / 阅读器 / 账号设置 | 无横向溢出；单词本 4 行工具栏 + 4 统计 chip 偏密；阅读器正文行宽 764px 舒适；账号表单双列无错位 |

> 同口径对照：`1280×720` 侧栏 bottom 827px > 720px（+111px 全站无效滚动），与 `1024×768` 同源；`1440×900` 与 `1920×1080` 侧栏 bottom 880px < 视口高，无此问题。

---

## 5. P0 / P1 / P2 问题清单（按「仅 CSS」与「涉及 JS」分组）

> 全部为 **#48 已修项之外的新发现**；行号基于 2026-12-31 工作树。原则编号沿用 `LINGUA-全界面UX核验与修改方案.md` §1.2 的 R1–R19。

### 5.1 仅 CSS（5 项）

#### P0-01｜窄桌面侧栏底部用户身份与退出登录永久不可达，并制造全站无效滚动

- **现象**：`1280×720` / `1024×768` 下侧栏「今日精听建议」卡片底部被裁，`.side-user` 与 `#sideLogoutBtn` 完全落在视口外；滚动整页（最多 2517px）后侧栏仍钉在 `y=0`，底部内容始终不可见；所有页面 `document.documentElement.scrollHeight` 比视口高 111px / 98px。
- **浏览器与视口**：Chrome 159、Edge 159；`1280×720`、`1024×768`（`1440×900` 及以上正常）。
- **复现路径**：任一视口打开 `http://localhost:8010/#/home`（或 `#/account`），查看侧栏底部并滚动到底。
- **代码位置**：`web/assets/styles.css:34`（`.sidebar{position:sticky;top:0;height:100vh;...}` 未设 `overflow-y`）；`web/assets/styles.css:49`（`.sidebar-foot{margin-top:auto;display:grid;gap:12px}`）；`web/assets/styles.css:734-742`（`@media(max-width:1180px)` 仅缩宽至 212px，无高度断点）；`web/index.html:42-56`（侧栏底部结构）。
- **违反的 UX 原则**：R1#1 系统状态可见 / #3 用户控制与自由；R14 WCAG 2.4.11 Focus Not Obscured；R4 交互成本（无效滚动）；R16 Material 导航不得永久挡住内容。
- **具体改法**：双保险——① `.sidebar{overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin}` 使侧栏自身可滚；② 增加 `@media(max-height:880px){.sidebar{gap:14px;padding:18px 14px}.side-tip{display:none}}`，在矮桌面隐藏低频推荐卡，让 `.side-user` 与 `#sideLogoutBtn` 无需滚动即常驻可见（1024 下 foot 由 204px 降至 44px，总高约 706px < 720px）。
- **验收标准**：`1280×720`、`1024×768` 下 `.side-user` 与 `#sideLogoutBtn` 的 `bottom ≤ innerHeight`；`#/home`、`#/wordbook`、`#/read`、`#/account` 的 `scrollHeight <= innerHeight`（无内容溢出时）；Chrome/Edge 一致。

#### P1-01｜视频详情页字幕/语速工具按钮 29px 高、窄桌面密集换行

- **现象**：`1280×720` 与 `1024×768` 下「中英/仅英文/仅中文/关闭/沉浸/逐词/遮挡字幕条/0.75×/1.0×/1.25×」实测高 **29px**（字号 11.5–12px），`1024` 下折成 2–3 行；阅读器辅助程度按钮 32px。
- **浏览器与视口**：Chrome 159、Edge 159；`1280×720`、`1024×768`（四视口均存在）。
- **复现路径**：`#/video/v_demo_ai_risks`（无 `?start=1`）→ 观察播放器下方 `.video-tools` 与句区工具条。
- **代码位置**：`web/assets/styles.css:332`（`.video-tools`）、`styles.css:335-337`（`.speed-btn,.sub-btn{padding:5px 10px}`）、`styles.css:1127`（`.sentence-head-tools .sub-btn`）、`styles.css:1926`（`.rd-seg-btn`）；对比 `styles.css:1375`（仅 `@media(pointer:coarse)` 下才给 34px，桌面鼠标未覆盖）。
- **违反的 UX 原则**：R12 WCAG 2.5.8（24px 底线勉强达标）、R13 WCAG 2.5.5（高频控件建议 44px）、R6 Fitts's Law、R7 Hick's Law。
- **具体改法**：桌面也提至 `min-height:36px;padding:7px 12px`；主切换组（中英/仅英文/仅中文/关闭）与速度组（0.75×/1.0×/1.25×）用 `gap` + 细分隔线分为两组，避免 9 个等权小钮挤成一行；`1024` 下每组独立换行。
- **验收标准**：`.video-tools` 与 `.sentence-head-tools` 内按钮实测 `height ≥36px`，相邻按钮间距 ≥4px；`1024×768` 下无重叠、无裁切，播放器下沿仍在首屏内。

#### P1-02｜易混词 chip 文本被裁切（窄桌面仅剩约 50px 可见）

- **现象**：视频详情右侧词表与单词本卡片中的 `.cf-chip-main` 内部横向溢出：`scrollWidth 193px` vs `clientWidth 98px`（1920/1440）、**50px（1024×768）**；`rise /rɪz/ 上升；增强；起立…` 的释义被截，用户无法判断易混词差异。
- **浏览器与视口**：Chrome 159、Edge 159；全视口，`1024×768` 最严重。
- **复现路径**：`#/video/v_demo_ai_risks` → 右侧「重点词汇与短语」→ `risk` 卡片下方「近形词」chip；或 `#/wordbook` 有词卡片。
- **代码位置**：`web/assets/styles.css:832-837`（`.cf-chips` / `.cf-chip` / `.cf-chip span` 单行省略）、`styles.css:1049-1050`（`.cf-chip{overflow:hidden}`、`.cf-chip-main{min-width:0}`）、`styles.css:1348-1350`（仅 `@media(max-width:980px)` 才 `flex-wrap:wrap`，桌面断点不触发）；模板 `web/assets/js/ui.js:216-222`。
- **违反的 UX 原则**：R1#1 系统状态可见、R1#8 极简美学（信息缺失而非精简）、R2 外在认知负荷。
- **具体改法**：`.cf-chip{flex:1 1 100%;max-width:100%}` 让每条易混词独占一行；`.cf-chip-main{flex:1;min-width:0;flex-wrap:wrap;overflow:visible}`；`.cf-chip span{white-space:normal;overflow:visible;text-overflow:clip;max-width:none}`；保留 `.cf-speak`/`.cf-add` 25px 固定宽。
- **验收标准**：`1024×768` 与 `1280×720` 下所有 `.cf-chip-main` 的 `scrollWidth <= clientWidth + 2`，易混词释义完整可读，无页面横向溢出。

#### P1-03｜次级文字与字幕切换未激活态对比度未达 WCAG AA

- **现象**：`.sstep-sub-toggle button:not(.active)` 文字 `#73827c` on `#f1f4ef` = **3.63:1**；`.nav-group-label` `--muted-2:#6b7a74` on 侧栏 `#fcfcf9` = **4.38:1**；`--muted-2` on `--canvas:#f5f6f1` = **4.15:1**（均 < AA 小字 4.5:1）。
- **浏览器与视口**：Chrome 159、Edge 159；全视口。
- **复现路径**：`#/journey/j_ux49_probe` 逐句精听看「遮挡字幕 / 显示字幕」未选中项；首页看侧栏「学 / 记 / 工具」。
- **代码位置**：`web/assets/styles.css:1441`、`:40`、`:3`（`--muted-2`）。
- **违反的 UX 原则**：WCAG 1.4.3 Contrast (Minimum) AA；R1#8 可辨识性。
- **具体改法**：`.sstep-sub-toggle button` 改 `#5c6f69`（对 `#f1f4ef` ≥4.9:1）；`--muted-2` 由 `#6b7a74` 调至 `#5f6f68`（对 `#f5f6f1` ≥4.7:1）；`.nav-group-label` 显式用 `--muted`。
- **验收标准**：上述三处计算对比度 ≥4.5:1；`--muted` 对白 ≥4.5:1 不回退。

#### P2-01｜首页 Hero 在 1280×720 / 1024×768 过高，课程卡被推至折线下

- **现象**：Hero 高 475px（`1280×720`）/ 465px（`1024×768`），标题折 3 行，首张课程卡在折线下；`1920×1080`/`1440×900` 为 386px 且首卡已露。
- **浏览器与视口**：Chrome 159、Edge 159；`1280×720`、`1024×768`。
- **复现路径**：`#/home` 首屏。
- **代码位置**：`web/assets/styles.css:173`（`.hero-home` 主规则）、`styles.css:739`（`@media(max-width:1180px){.hero-home{padding:34px 30px}}`）、`web/assets/js/pages-library.js` Hero 模板。
- **违反的 UX 原则**：R9 The Fold Manifesto、R10 Scrolling and Attention、R4 交互成本。
- **具体改法**：`@media(max-height:820px)` 将 `.hero-home` padding 降至 `24px 26px`、主标题 `font-size` 降 2–4px、隐藏 `.hero-art` 装饰波形，控制在 ≤360px，使首屏至少露出 1 张完整课程卡。
- **验收标准**：`1280×720`、`1024×768` 下 Hero `height ≤360px`，首张 `.course-card` 的 `bottom ≤ innerHeight`。

#### P2-02｜字幕遮挡↔显示高度突变、进度条无过渡反馈

- **现象**：`.sstep-sub` 遮挡态 `min-height:82px` → 显示态 `150px`，切换瞬间下沿跳 68px 且无过渡；`.stage-progress span` 宽度直接赋值无动画；语速菜单上弹覆盖 stepper 后两关。
- **浏览器与视口**：Chrome 159、Edge 159；全视口（逐句精听）。
- **复现路径**：`#/journey/j_ux49_probe` 逐句精听 → 点「显示字幕 / 遮挡字幕」、点「下一句」、点语速按钮。
- **代码位置**：`web/assets/styles.css:1488-1489`、`:1472`、`:1429`；`web/assets/js/pages-journey.js:1218,1339-1350`。
- **违反的 UX 原则**：R1#1 系统状态可见、R17 动效语义、R15 避免突兀位移。
- **具体改法**：`.sstep-sub{transition:min-height .18s ease}`；`.stage-progress span{transition:width .18s ease}`（在 `prefers-reduced-motion:reduce` 下关闭）；语速菜单下沿改为不盖 stepper（如向右上偏移或给 stepper 更高 `z-index`）。
- **验收标准**：切换字幕时高度变化有 0.15–0.2s 过渡、宽度差仍为 0px、音频不中断；`reduced-motion` 下瞬时生效；语速菜单不遮挡步骤文字。

### 5.2 涉及 JS（5 项）

#### P1-04｜journey 阶段切换 3 处 `smooth` 与路由 `instant` 策略冲突

- **现象**：路由切页已瞬时归零，但 journey 内 3 处阶段跳转仍 `window.scrollTo({top:0,behavior:"smooth"})`，同一会话内滚动策略不一致；另 2 处已改 `instant`。
- **浏览器与视口**：Chrome 159、Edge 159；全视口。
- **复现路径**：`#/journey/:id` → 跳过听词认词 / 跳过逐句 / 跳过复述（弹确认框确认后观察滚动）。
- **代码位置**：`web/assets/js/pages-journey.js:114,120,126`（`behavior:"smooth"`）vs `pages-journey.js:939,1647`（`behavior:"instant"`）、`app.js:323`。
- **违反的 UX 原则**：R1#4 一致性、R8 Jakob's Law、R17 动效语义。
- **具体改法**：将 `pages-journey.js:114,120,126` 统一改为 `behavior:"instant"`；若需保留阶段跃迁方向感，改为纯内容淡入而非平滑滚动，并同步注释说明策略。
- **验收标准**：全站 `grep -n 'behavior: *"smooth"' web/assets/js/` 仅余阅读器锚点（`pages-reader.js:723,995`）与视频字幕跟随（`pages-video.js:604`）三处显式需求；阶段跳转首帧 `scrollY=0`。

#### P2-03｜逐句精听缺少键盘快捷键

- **现象**：桌面端高频重复动作「播放/重播、上一句、下一句、显示/遮挡字幕」只能鼠标点击，17 句连续精听手离开键盘次数多。
- **浏览器与视口**：Chrome 159、Edge 159；全视口（桌面）。
- **复现路径**：`#/journey/:id` 逐句精听 → 尝试使用 Space / ← / → / H。
- **代码位置**：`web/assets/js/pages-journey.js:1188-1450`（`renderSentenceStep()`），参考 `app.js:398-411` 的 `keydown` 清理模式。
- **违反的 UX 原则**：R1#7 灵活性与快捷方式、R4 交互成本、R6 Fitts's Law（键盘零距离）。
- **具体改法**：在 `renderSentenceStep()` 绑定 `Space`（播放/重播本句）、`ArrowLeft`/`ArrowRight`（上一句/下一句）、`H`（切换字幕），输入框聚焦与弹窗打开时不拦截，并在 `cleanupStageMedia()` 或 `ctx.onCleanup()` 注销监听；按钮 `title` 标注快捷键。
- **验收标准**：无鼠标可完成 5 句连续「听→核对→下一句」；弹窗/输入框聚焦时按键不误触发；切页后无监听残留。

#### P2-04｜弹窗关闭瞬时消失，与 0.2s 打开动效不对称

- **现象**：`.modal-backdrop.open` 打开有 0.2s 淡入 + 面板上浮，关闭时 `modalRoot.innerHTML=""` 立即清空，无退场过渡；快速开关有「闪一下」感。
- **浏览器与视口**：Chrome 159、Edge 159；全视口。
- **复现路径**：`#/home` 点视频卡打开「开始精听」弹窗 → 按 Esc 或点遮罩关闭。
- **代码位置**：`web/assets/js/ui.js:288-336`（`openModal` / `closeModal`）、`web/assets/styles.css:404-407`。
- **违反的 UX 原则**：R17 动效语义、R1#4 一致性。
- **具体改法**：`closeModal({animate:true})` 先移除 `.open` 类、`await` 180ms（或监听 `transitionend`）再清空 `modalRoot`；路由切换 `app.js:281` 调用 `closeModal()` 仍走瞬时路径避免阻塞切页；`prefers-reduced-motion` 下跳过等待。
- **验收标准**：打开/关闭均为 0.18–0.2s 对称过渡；Esc/遮罩/路由切换后 `document.body.style.overflow` 恢复，无残影与焦点丢失。

#### P2-05｜单词本空态 7 个零值标签，工具栏 4 行密度过高

- **现象**：空态时顶部同时呈现 3 个类型 chip + 4 个状态 chip + 4 个统计标签共 7 个「0」，再叠 1 个空态引导卡，首个有效 CTA 被推至页面中段。
- **浏览器与视口**：Chrome 159、Edge 159；全视口（空态 QA 账号实测）。
- **复现路径**：`#/wordbook`（单词本 0 项时）。
- **代码位置**：`web/assets/js/pages-wordbook.js:62-88`（`renderToolbars()`）、`pages-wordbook.js:129-139`（`renderGrid()` 空态卡）。
- **违反的 UX 原则**：R5 Progressive Disclosure、R1#8 极简美学、R7 Hick's Law、R2 外在认知负荷。
- **具体改法**：`data.counts.total === 0` 时隐藏 `#wbStats` 与状态 chip（仅保留空态引导卡 + 1 个主 CTA「去挑一节精听课」）；有词后再逐步展示筛选与统计。
- **验收标准**：空态下 `#view` 内仅 1 个主 CTA、零值标签 0 个；添加首个词后筛选/统计自动恢复。

---

## 6. 回归与复评口径（给老大猫头鹰）

1. **先修 P0-01**，再按 §5 分组拆给「仅 CSS」与「涉及 JS」两位工程师；#48 已修项保持回归不回退。
2. **四维复评流程**：同设备矩阵（Chrome 159 + Edge 159 × 4 视口）→ 跑同一旅程 9 站 → 逐项填 §3.1 的 16 个子项分 → 与本次基线（8.5 / 7.5 / 8.5 / 8.0）对比并写明变化来源；P0 清零前易用性上限按口径不超过 8.0。
3. **必测回归点**：路由瞬时归零（含 `scrollY=900` 点卡）、逐句精听遮挡/显示宽度差 0px 且 0 滚动、语速菜单无裁切、复习 0 任务禁用、AA 对比度、`prefers-reduced-motion:reduce`、双引擎同视口截图一致性。
4. 本报告**未重建索引、未 git 提交、未改 Vikunja / `agents.json` / `ratings.json`**，由老大统一处理。

---

*编制：用户体验设计-04（档案 a-30）｜ 2026-12-31 ｜ Vikunja #49 ｜ 向老大猫头鹰汇报*
