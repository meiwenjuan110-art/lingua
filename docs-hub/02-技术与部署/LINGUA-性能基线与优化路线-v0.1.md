# LINGUA 精听工坊 · 性能基线与优化路线（v0.1）

> 对应任务分配器 #28「性能优化设计师｜性能基线审计与优化路线」｜测量日期：2026-12-31 10:20–10:40（系统时间）｜被测工程：`C:\lingua-video`（当前仓库代码；生产容器 8010 为 2026-12-26 启动的旧进程，见 §1.2）｜本轮**只读审计，未改任何业务代码**

## 0. 结论摘要

1. **服务端本身很快，首屏慢在三件事上**：本机 HTML 2–12ms、已缓存单词语音 12–14ms、句切片音频 Range TTFB 16–22ms；但（a）首屏静态资源 **CSS 171KB + JS 190KB 完全没有压缩**，且每次访问都走 `no-cache` 协商；（b）首页 9 张封面图 **401KB**；（c）课程页 / 逐句精听的状态接口 **0.78–1.0s/次**（每次请求重算句子注释）。
2. **首屏实测**（无头 Chrome，冷缓存，4× CPU）：Fast 4G（10Mbps/40ms）TTFB 41ms ✓、FCP 0.70s、LCP 2.2s、课程卡片就绪 1.15–1.87s、总传输 **789KB**；Slow 4G（1.6Mbps/150ms）FCP 2.41s、LCP 4.28s、就绪 3.9s。**首页 TTFB 已满足「<500ms」预算**（公网 1.5–3.3s 是 Cloudflare 隧道链路问题，属 PM-P1-7）；不达标的是 LCP / 就绪时间 / 体积。
3. **关键接口**：`GET /api/v1/videos` **138 条 SQL/次**（其中 123 条是逐视频 N+1）、121–130ms；`GET /api/v1/videos/{id}`（345 句长课）777–1003ms、448KB；`GET /api/v1/journey/{id}`（逐句精听 179 句）854–923ms、446KB。后两者 cProfile 显示 **94% 时间在 `build_sentence_payloads → collocations.sentence_annotations`**（纯 Python 重复计算，无缓存）。
4. **音频起播链路**：播放器侧机制已到位（切片播放器池、预取窗口 4 词、并发 3、失败回退 mp4）；「进入逐句精听 → 听到第一句」≈ 2.3–3.3s（Fast 4G，按实测分段推算），其中 **state 接口 0.66–0.74s 服务端 + 448KB 响应**是主因，其次是单句切片体积（m4a 中位 80KB、p90 141KB、约 111kbps，16,640 个文件共 1.45GB）。未缓存词首次点击还会在请求线程内同步走在线 TTS 回退链（超时预算合计 >20s）。
5. **3 个 quick win（均 ≤ 半天）**：
   - **QW-1 静态资源 gzip/brotli**（`app/main.py` 中间件目前只压 `/api/`）：首屏 CSS+JS 362KB → 约 98KB（gzip -9 实测），首屏总量 789KB → ≈528KB（-33%）；估算 Fast 4G LCP 2.2s→约 1.8s、Slow 4G 4.3s→约 3.2s。
   - **QW-2 `GET /api/v1/videos` 去掉 N+1**（`app/routers/videos.py:148-156`）：138 → 约 15 条 SQL，121–130ms → 约 25ms。
   - **QW-3 句子注释进程内 LRU 缓存**（`app/services/collocations.py:265`、`app/services/sentence_view.py:86-109`）：`GET /videos/{id}` 858ms → 约 120ms、`GET /journey/{id}` 657ms → 约 100ms；逐句精听每次作答后的状态刷新（也就是「下一句多久能开始播」）直接省 0.7s+。
   - 次快赢（半天级）：versioned 静态资源加 `immutable` 长缓存；首页 `difficulty.json` 去 `no-store` 且不阻塞首渲染；首页封面图 WebP/多尺寸。

---

## 1. 审计范围与方法

### 1.1 被测对象

| 项 | 值 |
| --- | --- |
| 输入范围 | `web/`（index.html、assets/js/*、assets/styles.css、assets/data/*）、`app/`（routers、services、main.py、config.py、db.py）、`docker-compose.yml`、`.env` 默认配置 |
| 关键接口 | `/api/v1/home/summary`、`/api/v1/videos`、`/api/v1/stats`、`/api/v1/series`、`/api/v1/videos/{id}`、`/api/v1/journey/{id}`、`/api/v1/journey/active`、`/api/v1/wordbook`、`/api/v1/review/daily-plan`、`/api/v1/words/quick`、`/api/v1/words/detail`、`/api/v1/audio/word`、`/api/v1/audio/coverage`、`/api/v1/meta`、`/media/**`（切片、单词音频、视频 Range） |
| 数据快照（10:25） | 123 个视频（88 条带 `series_id`，共 6 个系列；35 条无系列，其中 3 节为 demo）、16,640 句、13,743 个重点词/短语、116 个用户、admin 单词本 124 条、198 条 journey session（含 1 条 stage=video 的 active 会话 `j_78e2d2a55aea`，179 句/95 词）、SQLite 61.5MB；`data/` 27.8GB，其中 `clips_audio/*.m4a` 16,640 个共 1.45GB |

### 1.2 测量环境（只读，不写生产库）

- **生产实例 `http://127.0.0.1:8010`**（容器 `lingua-video`，2026-12-26 03:17 启动）：探针发现它跑的是 **12-26 的旧进程代码**（`/api/v1/contents/meta`、`/api/v1/subscriptions/meta` 均 404）。因此生产实例**只用于**：静态资源响应头/是否压缩、`/` HTML、`/favicon.svg`、公开的 seed 媒体与 `/api/v1/audio/word`（这些文件经 bind mount 实时读取，与仓库一致）。
- **隔离实例 `http://127.0.0.1:8077`**（本次临时拉起，不改仓库）：同一仓库代码（含 12-31 10:15 的 `main.py`/`models.py` 等）、同一 SQLite 快照（`sqlite3.backup()` 拷到临时目录后做探针）、媒体目录通过只读 Junction 复用同一份文件；`AI_DISABLED=true`、`ENABLE_ONLINE_AUDIO=false`、`SQLITE_JOURNAL_MODE=DELETE`（与生产一致）。生产库**零写入**；临时副本内仅重置了 admin 密码用于登录探针（副本内、用后即删）。
- **数据一致性说明**：生产容器需重启才会加载当前代码；接口数值以隔离实例（当前代码）为准，静态资源与生产一致。

### 1.3 工具（脚本与原始输出随附于 `docs-hub/02-技术与部署/perf-baseline-v0.1/`）

| 文件 | 作用 |
| --- | --- |
| `perf_probe.py` | httpx 探针：静态资源/API/媒体各 5–10 次取中位数；输出体积、状态码、缓存头 |
| `wire_probe.py` | 以原始字节（`iter_raw`）统计 identity 与 gzip 的线上传输体积 |
| `query_probe.py` | 隔离副本上 FastAPI TestClient + SQLAlchemy `before/after_cursor_execute`：每请求 SQL 数、DB 耗时、重复 SQL；并对 4 个热点做 cProfile |
| `perf_cdp.mjs` | 独立无头 Chrome 159（`--headless=new`，专用 9333 端口，不占用 QA 的 9222）：`Network.emulateNetworkConditions` + `Emulation.setCPUThrottlingRate(4)`，冷/热缓存，采集 FCP、LCP、CLS、关键 DOM 就绪时间、资源瀑布 |
| `probe_8077.json` / `wire_8077.json` / `query_probe_out.json` / `cdp_perf.json` | 原始输出（`cdp_perf.json` 中的会话参数已脱敏为 `access_token=REDACTED`） |

- 网络档位：**Fast 4G** = 10 Mbps ↓ / 5 Mbps ↑ / 40ms RTT；**Slow 4G** = 1.6 Mbps / 0.75 Mbps / 150ms RTT；**本机** = 不限速（回环）。CPU 4× 降速，桌面视口 1366×900。
- 页面场景：首页（登录 admin，冷缓存）；课程页 `#/video/v_de56c0bf6c1b`（345 句，最长课之一）；逐句精听页 `#/journey/j_78e2d2a55aea`（179 句，已有 active 会话）。
- 局限：未含公网/Cloudflare 边缘与真机数据；未触发任何 AI / 在线 TTS 外呼；探针账号为 admin（可见全部 123 课，属最重场景；普通用户 `/videos` 的 N+1 随可见课程数线性变小，其余结论不变）；`pages-reader.js` 在测量期间被前端工程-04（#36）编辑，属懒加载块，不影响首屏基线。
- 期间只读 `GET /videos/{id}` 会按业务逻辑写一条 `video_opened` 埋点（每次约 0.3KB），属接口固有行为（见 P-13），非本次审计改动。

---

## 2. 性能预算（v0.1，建议由老大/评审确认后生效）

口径：本机服务端耗时用 `perf_probe` 中位数；页面指标用 `perf_cdp`（冷缓存、Fast 4G 为主口径，Slow 4G 为弱网口径）。

| # | 指标 | 预算目标 | 本轮基线实测 | 状态 |
| --- | --- | --- | --- | --- |
| 1 | 首页 HTML TTFB（本机/边缘） | ≤ 500ms | 本机 2–12ms；Fast 4G 41ms；Slow 4G 152ms | ✅（公网 1.5–3.3s 属 PM-P1-7 链路） |
| 2 | 首页 FCP | Fast 4G ≤ 1.0s；Slow 4G ≤ 2.0s | 0.70–0.72s / 2.41s | ⚠️ 弱网超 0.4s |
| 3 | 首页 LCP | Fast 4G ≤ 2.0s；Slow 4G ≤ 3.5s | 2.19–2.22s / 4.28s | ❌ 超 0.2–0.8s |
| 4 | 首页课程卡片就绪（可交互） | Fast 4G ≤ 1.2s；Slow 4G ≤ 2.5s | 1.15–1.87s / 3.91s | ⚠️ |
| 5 | 首屏总传输（冷缓存） | ≤ 350KB | **789KB**（CSS 168 + JS 186 + 图片 392 + 数据 43） | ❌ 2.3× |
| 6 | 首屏 CSS | raw ≤ 80KB；传输 ≤ 25KB | raw 171.3KB；传输 171.6KB（未压缩） | ❌ |
| 7 | 首屏 JS（静态 import 闭包） | raw ≤ 110KB；传输 ≤ 35KB | raw 188.5KB；传输 190.6KB（未压缩） | ❌ |
| 8 | 重复访问的静态资源 | versioned URL 强缓存命中，条件请求 0 个 | 每次重载 8 个 304（各 1 RTT，300B/个） | ❌ |
| 9 | `GET /api/v1/videos` | p50 ≤ 30ms；SQL ≤ 15 条/次 | 121–130ms；**138 条**（123 条 N+1） | ❌ |
| 10 | `GET /api/v1/videos/{id}`（长课 179–345 句） | p50 ≤ 150ms；响应 ≤ 100KB(gz) | 777–1003ms；448KB raw / 89KB gz | ❌ |
| 11 | `GET /api/v1/journey/{id}`（逐句精听状态刷新） | p50 ≤ 150ms | 854–923ms；446KB raw / 96KB gz | ❌ |
| 12 | `GET /api/v1/wordbook`（全量） | p50 ≤ 50ms；响应 ≤ 60KB | 86–119ms；294KB raw / 54KB gz（`?limit=30`：30ms / 38KB ✅） | ❌（分页调用达标） |
| 13 | `GET /api/v1/words/quick`（词卡首屏） | p50 ≤ 50ms | 18–48ms | ✅ |
| 14 | `GET /api/v1/words/detail`（已缓存词） | p50 ≤ 60ms | 19–97ms（DB 16–73ms，句子 LIKE 全表扫描） | ⚠️ |
| 15 | `GET /api/v1/stats` | p50 ≤ 15ms，且路由切换不重复拉 | 21–28ms，8 条 SQL；每次切页都请求（27.7KB raw / 4.2KB gz） | ⚠️ |
| 16 | `GET /api/v1/home/summary` | p50 ≤ 30ms | 32–45ms，12 条 SQL（含 1 次写 commit） | ⚠️ |
| 17 | 单词语音首字节（已缓存） | ≤ 100ms | 本机 12–14ms（6.9–11.2KB） | ✅（未缓存词见 #20） |
| 18 | 句子切片音频首字节 / 体积 | TTFB ≤ 200ms；单句 p90 ≤ 60KB | TTFB 16–22ms；p50 80KB / p90 141KB（约 111kbps） | ⚠️ 体积超标 |
| 19 | 逐句精听首句起播（端到端，Fast 4G 冷） | ≤ 1s（PM 成功指标） | ≈2.3–3.3s（推算：页面就绪 2.04–2.98s 后才开始下音频，首片 175–184KB 再约 0.34s） | ❌ |
| 20 | 未缓存词首次发音 / 词卡详情 | 请求内不得同步外呼，≤ 1s 返回 | 同步走在线 TTS 回退链，超时预算 edge 10s + MW 6s + Youdao 8s + DictAPI 4s | ❌（潜在长尾） |
| 21 | 新增功能对首屏的增量（评审约束） | 首屏增量 ≤ 30KB/次；查询不得 N+1 | `pages-reader.js` 59KB 懒加载 ✓；`/videos` 存量 N+1 123 条 | — |

---

## 3. 基线明细

### 3.1 首屏静态资源体积（`web/`，raw 与 gzip -9 实测）

| 资源 | 路径 | raw (B) | gzip -9 (B) | 首屏 | 说明 |
| --- | --- | ---: | ---: | --- | --- |
| HTML | `web/index.html` | 6,258 | 1,943 | 是 | 无压缩（`cache-control: no-store`） |
| CSS | `web/assets/styles.css` | 171,266 | 35,356 | 是 | 渲染阻塞；1,875 条规则 / 39 `@media` / 16 `@keyframes`，注释仅 3.5KB（不是注释膨胀） |
| JS | `assets/js/app.js` | 14,957 | 5,060 | 是 | 入口模块 |
| JS | `assets/js/api.js` | 4,447 | 1,833 | 是 | |
| JS | `assets/js/ui.js` | 38,277 | 12,188 | 是 | |
| JS | `assets/js/pages-library.js` | 85,909 | 27,498 | 是 | 含 home + upload + batch + sources 四页，首页只用 home |
| JS | `assets/js/pages-auth.js` | 14,923 | 4,124 | 是 | 首页只用到 `renderLogin` |
| JS | `assets/js/word-card.js` | 15,516 | 4,806 | 是 | 点击词卡才用 |
| JS | `assets/js/word-detail.js` | 14,483 | 4,767 | 是 | 点击词卡才用 |
| **合计** | | **366,036（357.5KB）** | **97,575（95.3KB）** | | **gzip 比例 0.27** |
| 懒加载块 | `pages-journey.js` / `pages-video.js` / `pages-reader.js` / `pages-admin.js` / `pages-tutor.js` / `pages-wordbook.js` / `pages-review.js` / `pages-series.js` / `sentence-view.js` | 99,052 / 70,263 / 58,983 / 38,918 / 32,430 / 19,801 / 16,612 / 8,335 / 7,298 | 29,152 / 19,834 / 18,800 / 11,421 / 10,053 / 6,335 / 5,223 / 2,973 / 2,393 | 否 | 懒加载策略已生效（首屏不用） |
| 难度数据 | `assets/data/difficulty.json` | 21,083 | 3,367 | 是（首页 `fetch`） | 每次 `no-store` + `?t=` 重新下载 |
| 单词本/词典数据 | `assets/data/*`（除 difficulty） | 见目录 | — | 否 | — |

`web/assets/js` 全部 18 个文件合计约 543KB（未压缩）。

### 3.2 页面加载实测（CDP 无头 Chrome；两轮，第二轮的冷缓存样本为准；取范围）

| 场景 | 档位 | FCP | LCP | 关键内容就绪 | 总传输 | 构成（transfer） |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 首页（admin，冷缓存） | Fast 4G | 0.70–0.72s | 2.19–2.22s | 1.15–1.87s | **789KB** | CSS 171.6KB + JS 190.6KB + 图片 401.5KB + 数据(fetch) 44.1KB |
| 首页 | Slow 4G | 2.41s | 4.28s | 3.91s | 789KB | 同上 |
| 首页 | 本机 | 0.12–0.16s | 0.73–0.88s | 0.38–0.51s | 789KB | 同上 |
| 首页（重载，允许浏览器缓存） | Fast 4G | 0.40–0.45s | 1.86–2.08s | 1.00–1.67s | 45–98KB | 8 个静态资源全部 304（各 300B、1 RTT）+ `difficulty.json` 21.4KB 重新下载 + API |
| 课程页 `#/video/v_de56c0bf6c1b`（345 句） | Fast 4G | 0.80s | 5.81s | 5.56–5.58s | 599KB | CSS 171.6 + JS 268.8 + 数据 124.7 + 封面 48.1 |
| 课程页（同上） | 本机 | 0.10–0.13s | 1.65–1.76s | 1.54–1.65s | 599KB | 其中 `GET /videos/{id}` 服务端 858ms、97.8KB(gz) |
| 逐句精听 `#/journey/j_78e2d2a55aea`（179 句） | Fast 4G | 0.74s | 2.38–3.32s | 2.04–2.98s | 908KB | CSS 171.6 + JS 297.6 + 数据 101.6 + 预取音频 359.3（2 个切片 175/184KB） |
| 逐句精听（同上） | 本机 | 0.11–0.34s | 1.40s | 0.92–1.06s | 908KB | 其中 `GET /journey/{id}` 服务端 657ms、96.5KB(gz) |

> 降速档位下首屏“几乎全部时间都在等字节”：Fast 4G 总传输 789KB ÷ 1.25MB/s ≈ 0.63s 纯传输，加上 2–3 个 RTT 的调度；Slow 4G 789KB ÷ 200KB/s ≈ 3.9s，与实测就绪 3.91s 吻合。所以 **减体积 + 压缩 + 缓存** 在弱网直接线性生效。

首页首屏 9 张图片（401.5KB）：hero/继续学习封面 + 3 张 seed 封面 + 6 张系列/课程封面，单张 15.5–62.0KB（全库 123 张封面中位 49.8KB、共 6.61MB）；课程卡片的 `loading="lazy"` 已生效（首屏只加载 9 张，未加载全部 35 张卡片）。

### 3.3 关键接口耗时、查询数与响应体积（隔离实例 8077，当前仓库代码；SQL 计数来自同端点 TestClient）

| 接口 | 请求量/场景 | 耗时中位（HTTP） | SQL/次（DB 耗时/次） | 响应 raw → gzip | 备注 |
| --- | --- | ---: | ---: | ---: | --- |
| `GET /api/v1/health` | — | 1.8ms | — | 103B | |
| `GET /api/v1/auth/me` | admin | 5.9ms | 2（0.9ms） | 296B | 每次冷启动路由守卫一次 |
| `GET /api/v1/stats` | admin，123 课 | 21.1ms（TestClient 28.1） | 8（4.0ms） | 27,664 → 4,224B | 含 `completed` 会话的逐条 `db.get(Video)`；每次路由切换都被调用 |
| `GET /api/v1/home/summary` | admin | 31.9ms（TestClient 39.5） | 12（7.8ms） | 27,908 → 4,477B | 内含 `daily_plan` upsert + **commit** |
| `GET /api/v1/videos` | 全量 123 条 | **129.5ms**（TestClient 121.1） | **138**（59.2ms） | 116,899 → 12,162B | **123 条为逐视频 `journey_sessions` 查询**（N+1） |
| `GET /api/v1/videos?q=ai` | 搜索 | 31.7ms | — | 12,006B | |
| `GET /api/v1/videos/search?q=ai` | 搜索 | 28.0ms | — | 22,941B | |
| `GET /api/v1/series` | 6 个系列 | 10.6ms | 3（1.3ms） | 27,659B | |
| `GET /api/v1/videos/v_demo_language` | 14 句 demo | 88.5ms（TestClient 142.4） | 9（7.9ms） | 121,030 → 22,170B | |
| `GET /api/v1/videos/v_db65b7c6ee31` | 34 句 | —（TestClient 241.3ms） | 9（7.4ms） | 229,206B | |
| `GET /api/v1/videos/v_00a24fd1d8c0` | 262 句 | —（TestClient 796.0ms） | 9（9.6ms） | 453,205B | |
| `GET /api/v1/videos/v_de56c0bf6c1b` | 345 句 | **777.3ms**（TestClient 1003.4） | 9（7.2ms） | 448,427 → 89,255B | 服务端 858ms（CDP 瀑布） |
| `GET /api/v1/journey/j_78e2d2a55aea` | 179 句 active，stage=video | **853.7ms** | 9 | 446,162 → 96,452B | 逐句精听状态刷新；`/journey/active?video_id=…` 同量级 922.9ms |
| `GET /api/v1/wordbook` | admin 124 条（默认 `limit=0` 全量） | 85.9ms（TestClient 118.8） | 5（3.1ms） | 293,872 → 53,944B | 另含 `ensure_state_for_entries` + commit |
| `GET /api/v1/wordbook?limit=20` | 20 条 | 30.1ms | 5 | 38,183B | 分页调用达标 |
| `GET /api/v1/review/daily-plan` | admin | 44.7ms | 14（6.4ms） | 418B | |
| `GET /api/v1/review/schedule` | admin | 17.6ms | 6 | 81B | |
| `GET /api/v1/words/quick?term=example` / `abandon` / `experiment` | 词卡首屏 | 33.0 / 47.7 / 18.0ms | — | 2.0 / 1.8 / 2.0KB | 达标 |
| `GET /api/v1/words/detail?term=example` | 已缓存词 | 24.5ms（TestClient 33.7） | 9（16.0ms） | 6,094B | |
| `GET /api/v1/words/detail?term=abandon` | 已缓存词 | 49.2ms（TestClient 97.1） | 10（**72.5ms**） | 6,196B | 2 条 `LIKE '%abandon%'` 全表扫 16,640 句 |
| `GET /api/v1/words/detail?term=on purpose&type=phrase` | 短语 | 39.0ms | — | 4,952B | |
| `GET /api/v1/audio/word?text=experiment&accent=us/uk` | 生产 8010，命中缓存 | TTFB 12.1 / 13.8ms | — | 6,872 / 11,232B | `cache-control: public, max-age=86400`，支持 Range |
| `GET /api/v1/audio/coverage` | admin 全词典 | 131.4ms | — | 1,318B | 管理端用，非热路径 |
| `GET /api/v1/meta` | — | 15.4ms | 0 | 3,796B | |
| `GET /api/v1/contents/meta` / `/contents` | 新模块 | 2.2 / 6.7ms | — | 656 / 186B | 生产容器尚未加载（404） |

- gzip 生效范围：仅 `/api/`（`_ApiGZipMiddleware`，`app/main.py:45-56,220`）。实测压缩比约 10×：videos 116,899→12,162；home/summary 27,908→4,477；stats 27,664→4,224；wordbook 293,874→53,944；video 详情 448,429→89,255；demo 详情 121,034→22,170。
- API 响应无 `Cache-Control` / `ETag`（`/stats`、`/home/summary` 每次全量重算）。

### 3.4 热点剖析（cProfile，每端点 5 次累计；profiler 放大 3–4×，看占比）

| 端点 | 累计 | 主要函数（cumtime） | 解读 |
| --- | ---: | --- | --- |
| `GET /videos/v_de56c0bf6c1b` | 16.90s | `get_video` 16.90s → `sentence_view.build_sentence_payloads` **15.91s（94%）** → `collocations.sentence_annotations` 15.41s（1,725 次=345 句/次）；`collocations._tokens` 12.30s（63,745 次）；`_find_phrase_occurrences` 11.96s（30,930 次）；`_token_info` 9.67s；`lexicon.lemmatize` 6.68s | 注释是**确定性**结果（句子文本 + 词/短语表 + 词典），却在每次请求重算；`_find_phrase_occurrences` 对每个存储短语在每句里重新分词比较 → 与句数×短语数乘积成正比 |
| `GET /journey/{id}`（stage=video） | 同一条路径 | `journey.py:476-490` 在 `serialize_state` 中调用 `build_sentence_payloads`（仅 `stage=="video"` 时） | 每次状态刷新（提交答案、轮询、换设备）都重算 179–345 句注释 |
| `GET /videos` | 1.40s（0.26s/次） | `list_videos` 1.29s；Python 内排序 + 123 次逐视频查询 | 瓶颈是 SQL 次数（138 条），不是 Python |
| `GET /wordbook` | 1.29s（0.23s/次） | `entry_to_dict` 0.99s → `audio.serialize_audio` 0.93s（361 次/请求，每个词条 US+UK）；`_lookup_cached → _index_get → _load_index` 0.295s；`_file_ready` 0.339s | 每条词条都做 2 次文件探测 + 索引读取；`_load_index` 有 mtime 缓存但仍每项加锁+stat |
| `GET /home/summary` | 0.27s（0.042s/次） | `srs.short_plan` 0.185s → `get_or_create_daily_plan` 0.185s（其中 `commit` 0.063s） | 读接口触发写事务（`daily_plans` upsert） |

### 3.5 静态资源交付与缓存头（生产 8010 实测）

| 资源 | 状态 | 关键响应头 | 结论 |
| --- | --- | --- | --- |
| `GET /`（HTML） | 200, 6,181–6,258B | `cache-control: no-store, max-age=0`，`content-encoding` 无 | 每次重新下载（可接受，但可加 ETag）；HTML 把 `/assets/` 重写为 `/assets/v/<12位内容指纹>/` |
| `GET /assets/styles.css`（及 `/assets/v/<ver>/...`） | 200, 171,266B | `cache-control: no-cache, must-revalidate`，`etag`，**带 `Accept-Encoding: gzip` 也不压缩** | 版本化 URL 仍然每次协商（304 各 1 RTT）；未压缩 |
| `/assets/js/*.js`（首屏 7 个 + 懒加载块） | 200 | 同上 | 未压缩；懒加载块同样未压缩（pages-journey 99KB 等） |
| `GET /assets/data/difficulty.json?t=...` | 200, 21,383B | 同上 | 前端 `fetch(..., {cache:"no-store"})` + 时间戳防缓存，每次重下 |
| `GET /favicon.svg` | 200, 316B | `no-cache, must-revalidate` | 可忽略 |
| `/media/**`（seed/公开） | 200/206 | `cache-control: public, max-age=86400`，`accept-ranges: bytes` | 句子 m4a 161,708B（12.3s 句）Range TTFB 16–22ms；切片 mp4 306,509B；视频 4.15MB Range 正常 |
| `/api/v1/audio/word` | 200 | `cache-control: public, max-age=86400`，`audio/mpeg` | 6,872 / 11,232B，TTFB 12–14ms |
| `GET /` 的资产指纹计算 | — | `_compute_assets_version` 对 `web/assets/**` 全量 SHA-256，1s 节流（`app/main.py:109-130,255-263`） | 缓存过期后的首个 `/` 12ms vs 命中 2ms；当前可忽略，资产继续变多会线性增长 |

### 3.6 音频起播链路（现状 + 实测）

**链路（逐句精听 / 听词认词）**

1. 进入 `#/journey/{sid}` → `GET /api/v1/journey/{sid}`（**服务端 657–744ms**，448KB raw / 96KB gz；`app/services/journey.py:476-490` → `sentence_view.build_sentence_payloads`）→ 前端拿到 `sentences[].clip_audio_url` 才开始音频预取。课程页同理：`GET /videos/{id}`（858ms，345 句）× 渲染 345 张 `.sentence-card`（`pages-video.js:537`）。
2. 预取：`prefetchListeningAudio` → 窗口 = 当前词 + 后 3 个词（`AUDIO_PREFETCH_AHEAD = 4`），并发 3（`PREFETCH_CONCURRENCY = 3`），每个词先整句 m4a 再单词 mp3（`web/assets/js/pages-journey.js:574-576, 627-660, 705-745`）；已下载 URL 去重、失败 TTL 60s、离开听词环节取消在飞请求释放带宽。
3. 播放：整句走单个常驻 `<audio>` 元素 `playClipAudio`（`ui.js:499-596`），m4a 失败回退 mp4 切片；单词点击 → `/words/quick`（18–48ms）→ 词卡 → `/api/v1/audio/word?text=…&accent=us`（已缓存 12–14ms，6.9–11.2KB）。
4. 视频课页：切片播放器池 `getClipAudio`（`pages-video.js:783-860`），播放时预取下一句，池只保留相邻 ±1 句。

**实测数字**

| 项 | 实测 |
| --- | --- |
| 逐句精听页（179 句）冷启动到可交互 | Fast 4G 2.04–2.98s；本机 0.92–1.06s；LCP 2.38–3.32s（Fast 4G） |
| 进入后首批音频请求 | 2 个切片 m4a：183,928B / 174,771B，10Mbps 下各 ~0.34s；**慢 4G（200KB/s）单句 p90 141KB ≈ 0.7s、该例 180KB ≈ 0.9s** |
| 第一句实际可播估算（Fast 4G 冷） | state 0.66–0.74s + 渲染/排队 + 首片 175–184KB 下载 0.34s + 解码 ⇒ **≈2.3–3.3s**（目标 <1s） |
| 单词语音（已缓存） | TTFB 12–14ms，6.9–11.2KB；Range 支持 |
| 句子切片 m4a 体积 | 全库 16,640 个共 1.45GB，平均 84.9KB；抽样 800 句：p50 **80.3KB**、p75 110.2KB、p90 **141.1KB**、p99 174.9KB、最大 566KB；码率 p10 104.6 / p50 **111.2** / p90 135.8 kbps；句长中位 4.8s、p90 9.5s |
| 未缓存词首次点击 | `word_audio_file`（`app/services/audio.py:618-671`）在请求线程内同步按序尝试：edge-tts（`edge_tts_timeout_seconds=10`）→ Merriam-Webster（6s）→ Youdao（8s）→ DictionaryAPI（4s）→ 本地 `say`；词卡详情 `serialize_audio(..., ensure=True)`（`app/routers/words.py:293`）也会同步确保音频。命中的缓存词不受影响，但冷词可能拖到数秒至十几秒（代码推导，未实际触发外呼） |

**判断**：前端预取/播放器机制已经比较完善；**起播慢的主因是 state 接口（CPU 重算）与切片体积**，不是播放器或服务端 I/O。

---

## 4. 问题清单（按 收益/成本 排序）

| 编号 | 问题 | 证据 | 预期收益 | 成本 | 建议板块 | 并行/串行 |
| --- | --- | --- | --- | --- | --- | --- |
| **P-01** | 静态资源（CSS/JS/JSON/SVG）完全未压缩 | `app/main.py:45-56,220` 仅压 `/api/`；`styles.css` 171,266B 无 `content-encoding`；首屏 JS 190,612B | 首屏 -260KB（789→≈528KB，-33%）；CSS 171→35KB、首屏 JS 190→约 60KB；估算 Fast 4G LCP -0.4s、Slow 4G -1.0s；懒加载块（journey 99→29KB 等）同步受益 | 0.5h | 后端开发工程师 | 并行组 A（`main.py`） |
| **P-02** | versioned 静态资源仍 `no-cache, must-revalidate` | `app/main.py:59-65,276-280`；重载时 8 个资源各 304/1 RTT | 重复访问 0 个条件请求（省 1–2 RTT，约 0.1–0.3s）；也是让 CDN/Cloudflare 能长缓存静态资源的前提 | 0.5h | 后端开发工程师 | 并行组 A（与 P-01 同文件，串行一次改完） |
| **P-03** | `GET /api/v1/videos` 逐视频 N+1 | `app/routers/videos.py:148-156`；138 条 SQL/次，其中 123 条 `journey_sessions` | 138→约 15 条，121–130ms→约 25ms；首页三并行请求中最慢者被拉平 | 1–2h | 后端开发工程师 | 并行组 A（`videos.py`） |
| **P-04** | 课程页/逐句精听状态每次请求重算句子注释（热点 #1） | `app/services/sentence_view.py:86-109`、`app/services/collocations.py:265+`、`app/services/journey.py:476-490`；`get_video` 777–1003ms、`journey/{id}` 854–923ms，cProfile 94% 在 `build_sentence_payloads` | 两个接口降到 ≤150ms：课程页就绪 5.56s→约 4.7s（Fast 4G）、逐句精听页就绪 2.0–3.0s→约 1.4–2.2s（首音 -0.7s+）、作答后的下一次刷新同样 -0.7s；单 worker 服务端 CPU 省约 70% | 0.5–1 天 | 后端开发工程师（核心） | 并行组 B（`collocations.py` / `sentence_view.py`） |
| **P-05** | 首页封面图过重 | 首屏 9 张 401.5KB（单张 15.5–62.0KB）；全库 123 张共 6.61MB、中位 49.8KB | 首屏图片 ≤150KB（-250KB，占总传输 -32%）；Fast 4G LCP 约 -0.2~-0.4s；弱网更明显 | 2–3h 脚本 + 0.5h 前端 | 后端/代码管理（生成 WebP 多尺寸）+ 前端（`srcset`/`sizes`/`decoding=async`） | 并行组 C |
| **P-06** | 首页数据整形与重复请求 | `pages-library.js:16-24`（`difficulty.json` `no-store`+时间戳）、`:43-52`（`await` 完 `/videos`、`/stats`、`/home/summary`、`difficulty.json` 才首渲染）；`app.js:256` 每次路由切换都 `refreshStats()` → `/stats`（21–28ms、8 SQL、27.7KB） | 首页少 1 个阻塞请求/-21KB（服务端可把难度并入 `/videos` 响应或改成带版本 URL）；切页省 1 次 `/stats`；首页就绪 -0.1~-0.2s | 2–3h | 前端 + 后端 | 并行组 C/D |
| **P-07** | 单个 171KB CSS 阻塞渲染、无分层 | `web/index.html:9`；`styles.css` 1,875 规则 / 39 `@media` | gzip 后 35KB；拆 critical（首屏壳）+ 按页懒加载后，首屏 CSS raw 可降到 ≤60KB（对齐「首屏增量 ≤ 30KB/次」约束） | 0.5–1 天 | 前端工程师 | 串行热点（`styles.css` + `index.html`；排在 #37 体验修复批次之后，单一写入者） |
| **P-08** | 首屏 JS 闭包过大 | `app.js:2-4,21-22`：静态 import `ui.js` 38K + `pages-library.js` 86K + `pages-auth.js` 15K + `word-card.js`/`word-detail.js` 30K = 188.5KB | 拆出 `pages-home.js`；`upload/batch/sources` 懒加载；`word-card/word-detail/pages-auth(注册)` 改动态 import → 首屏 JS 约 -70KB raw（-18KB gz） | 0.5 天 | 前端工程师 | 串行热点（`app.js` + `index.html`） |
| **P-09** | 句子切片音频码率偏高（约 111kbps AAC-LC） | p50 80KB / p90 141KB；16,640 个共 1.45GB；`pages-journey.js:574-576` 预取窗口 4 词 | 转 48–64kbps（HE-AAC 或 Opus，按兼容性选型）→ p50 约 40KB / p90 约 70KB；慢 4G 单句 0.7→0.35s；预取 4 词流量减半；磁盘省约 0.7GB | 2h 脚本 + 后台批处理 + 兼容性验证（iOS Safari/微信 WebView 对 m4a HE-AAC 可、Opus 需回退） | 后端/代码管理 | 并行组 E（离线批处理，不动在线代码） |
| **P-10** | 未缓存词在请求内同步外呼 TTS/词典 | `app/services/audio.py:618-671`（超时预算 edge 10s + MW 6s + Youdao 8s + DictAPI 4s + 本地 say）、`app/routers/words.py:293` `ensure=True` | 消除偶发 3–20s 词卡/音频请求长尾；请求内总预算 ≤1s，生成转后台 + 前端 1s 后重试 | 2–3h | 后端开发工程师 | 并行组 B（`audio.py` / `words.py`） |
| **P-11** | `/wordbook` 默认全量返回、搜索无分页 | `app/routers/wordbook.py:44-47`（`limit` 默认 0）；`pages-wordbook.js:112-126` 搜索/筛选请求不带 `limit`；86–119ms / 294KB raw | 默认或搜索默认 `limit=30`（30ms / 38KB）；搜索改服务端分页 | 1–1.5h | 前端 + 后端 | 并行组 D |
| **P-12** | `/words/detail` 例句检索对 16,640 句做 `LIKE '%term%'` 扫表 | `app/routers/words.py:260-278`；DB 16–73ms/次（`abandon` 72.5ms） | 降到 ≤30ms：建 FTS5 虚表或「词 → 句 idx」倒排表；或缓存结果 | 3–4h（含迁移，需方案评审） | 后端开发工程师 | 后续（Phase 3） |
| **P-13** | 读接口触发写库 / `/stats` 隐藏 N+1 | `videos.py:292-295`（每次 `GET /videos/{id}` 写 `video_opened` 事件 + commit）；`analytics.py:259` → `srs.py:525-540`（`daily_plan` upsert + commit）；`wordbook.py:57-62`（`ensure_state_for_entries` + commit）；`system.py:174-176`（对每个 completed 会话 `db.get(Video)`） | 去掉读路径写放大（SQLite `DELETE` 日志模式下写事务会阻塞其他写），`/stats` 改聚合 SQL；事件改批量/异步 | 2–3h | 后端开发工程师 | 后续（Phase 3） |
| **P-14** | 公网链路（Cloudflare 隧道，TTFB 1.5–3.3s、丢包 25%） | PM 文档《产品需求与迭代优先级清单》PM-P1-7；`cloudflared-lingua` 容器在跑 | 国内直连/备案域名；静态资源用 versioned URL + immutable（P-02）吃边缘缓存，HTML/API 走动态 | 另立项 | 代码管理进程 + 后端 | 不在本轮（已有 PM-P1-7） |
| **P-15** | `/` 每次（指纹缓存过期后）重算全量资源 SHA-256 | `app/main.py:109-130,255-263`；过期后首个 `/` 12ms vs 命中 2ms | 资产继续变多时保持 `/` 的 TTFB；改为 `(mtime,size)` 指纹或进程内监听变更 | 1h | 后端开发工程师 | 顺手，与 P-01/P-02 同文件 |

---

## 5. 三个可立即落地的 Quick Win（不改接口契约）

| QW | 改动点 | 做法 | 预期收益 | 验证方式 |
| --- | --- | --- | --- | --- |
| **QW-1 静态资源 gzip/brotli** | `app/main.py:45-56,220` | 把 `_ApiGZipMiddleware` 扩展为同时压缩 `/assets/` 下 `text/css`、`application/javascript`/`text/javascript`、`application/json`、`image/svg+xml`（≥1KB）；或改写为纯 ASGI 包装按 `Accept-Encoding` 选 br/gzip（level 5–6）。媒体（`/media/`）与 Range 响应保持不压 | 首屏 789→≈528KB（CSS 171→35KB、首屏 JS 190→约 60KB、`difficulty.json` 21→3.4KB）；估算 Fast 4G LCP 2.2→约 1.8s、Slow 4G 4.3→约 3.2s；懒加载块同样受益 | `wire_probe.py` 看首屏各资源 transfer / `content-encoding`；`perf_cdp.mjs` 看 LCP 与总传输；确认 `/media` Range 的 206 不被压缩 |
| **QW-2 消除 `/api/v1/videos` 的 N+1** | `app/routers/videos.py:148-156` | 把循环里的 `db.query(JourneySession)...first()` 换成一次分组查询：`SELECT video_id, MAX(updated_at)`（限定 `user_id` 且 `video_id IN (当前页 ids)`）再按 video_id 取对应 `status`，Python 侧映射 `last_session` | SQL 138→约 15 条；耗时 121–130ms→约 25ms；首页三大并行接口里最慢的一块被拉平 | `query_probe.py`：`/api/v1/videos` 的 `queries_per_request` 与 `median_ms`；补 pytest 断言 `last_session.status` 与原实现一致（含无会话/已完成场景） |
| **QW-3 句子注释 LRU 缓存** | `app/services/collocations.py:265`（新增缓存层）+ `app/services/sentence_view.py:86-109` | `sentence_annotations` 的输入（`text_en`、`text_zh`、词表签名 `[(term, ipa, level, cet_tags…)]`、短语签名、词典版本）完全决定输出；用 `functools.lru_cache(maxsize=1024)` 包装（参数转 tuple），缓存键含词/短语签名，字幕编辑或词表重算后键自然变化即失效；`serialize_audio` 对短语的部分可保留（本身是查索引） | `GET /videos/{id}` 858ms→约 120ms、`GET /journey/{id}` 657ms→约 100ms；课程页就绪 -0.7~0.9s；逐句精听每次作答后的状态刷新 -0.7s+；服务端 CPU 大幅下降 | `perf_probe.py` / `query_probe.py` 前后对比两接口 `median_ms`；加一条单测：同输入二次调用命中缓存且结果与未缓存一致；关注内存上限（1024 条 × 每条约 1–2KB） |

**次快赢（半天级，建议紧随 QW 之后）**：① versioned 静态资源响应改 `public, max-age=31536000, immutable`（仅当 `version == 当前指纹`，非版本化 `/assets/...` 保持 `no-cache`）；② `pages-library.js`：`difficulty.json` 改带版本 URL/ETag 缓存，且不要 `await` 阻塞首渲染（先渲染骨架/课程卡，难度徽标后补）；③ 首页封面图批量转 WebP（宽 480px 两档即可）+ 前端 `srcset`；④ `/` 的 `Cache-Control: no-store` 可保留，但 asset 指纹计算改为 `mtime+size`（P-15）。

---

## 6. 优化路线图（按收益/成本，含并行拆分）

> 对齐《LINGUA-组织架构与协作流程》第 2 节：共享热点文件同一时间单一写入者；不同模块可并行；执行方不越界改看板/其他板块文件。改动涉及 `app/main.py`、`web/assets/js/app.js`、`web/index.html`、`web/assets/styles.css` 中 ≥2 个或影响性能预算的，按《方案评审流程》走评审后再开工。

### Phase 0 · 立即可做（约 0.5 天，1 名后端）

- **QW-1 + P-02 + P-15**（`app/main.py`，一次改完）＋ **QW-2 / P-03**（`app/routers/videos.py`）＋ **QW-3**（`collocations.py` / `sentence_view.py` 的最小可用版：进程内 LRU）。
- 预期结果：首屏 789→≈528KB；Fast 4G LCP 2.2→约 1.8s、首页就绪 1.15–1.87→约 1.0–1.6s；`/videos` 25ms；`/videos/{id}`、`/journey/{id}` ≤150ms；逐句精听首音 -0.7s+。
- 验收：§2 预算 #5–#11、#18–#19 复测；`pytest` 全量通过；复测用 `perf_probe/query_probe/perf_cdp`。

### Phase 1 · 1–2 天（可 3 路并行）

| 并行组 | 任务 | 负责板块 | 预期 |
| --- | --- | --- | --- |
| B | P-04 完整版：缓存失效策略（字幕编辑/词表重算/词典版本）+ 预热（启动/ingest 后预计算）+ 命中率日志 + 单测；P-10 外呼预算 ≤1s、异步生成 | 后端 | 两接口稳定 ≤150ms 且无脏缓存；冷词请求不再长尾 |
| C | P-05 封面 WebP 多尺寸（离线脚本 + 前端 `srcset`）；P-06 首页数据整形（difficulty 缓存/不阻塞；`/home/summary` 与 `/stats` 去重或合并；切页 `/stats` 节流 60s） | 后端（脚本/接口）+ 前端 | 首屏 ≤350KB、Fast 4G LCP ≤1.5s、Slow 4G LCP ≤2.5s |
| D | P-11 `/wordbook` 默认 `limit=30`、搜索分页；P-06 前端部分（若 C 组前端在忙，D 组独立做 wordbook 页） | 前端 + 后端 | `/wordbook` 全量调用消失（≤38KB/30ms） |

### Phase 2 · 3–5 天（前端 CSS/JS 串行，音频批处理并行）

| 并行组 | 任务 | 负责板块 | 约束 |
| --- | --- | --- | --- |
| 串行（热点） | P-07 CSS 分层（critical + 按页懒加载）；P-08 首屏 JS 拆分（`pages-home.js`、upload/batch/sources 懒加载、word-card/word-detail/pages-auth 动态 import） | 前端（单一写入者，`styles.css`/`index.html`/`app.js`） | 须排在 #37「体验走查 P1 修复批次」之后或与其合并排期；每次只动一个热点文件并自测 |
| E（并行） | P-09 切片音频降码率批处理（先 100 条金丝雀 + iOS Safari/微信真机试听，再全量 16,640 条；保留原文件可回滚） | 后端/代码管理 | 离线批处理，不动在线代码；与 P-04 无文件冲突 |
| B（并行） | P-13 读路径去写（事件异步/批量、`/stats` 聚合 SQL 化、`/wordbook` 不在 GET 里 commit） | 后端 | 接口契约不变（仍返回相同字段）；需单测覆盖 |

- 预期结果：首屏 CSS raw ≤60KB、JS raw ≤110KB（gzip 后合计 ≤60KB）；逐句精听首音（Fast 4G 冷）≈1.0–1.5s、Slow 4G ≈1.5–2.0s；单句切片 p90 ≤70KB。

### Phase 3 · 后续（需方案评审或另立项）

- P-12 句子检索索引（FTS5 / 词→句倒排；含迁移与回滚）——后端。
- P-14 公网链路（PM-P1-7）：国内直连/备案域名；配合 P-02 让 versioned 静态资源吃边缘缓存。
- 每版本回归：本报告的 4 个探针 + §2 预算表作为发版前性能门禁（测试开发 #27 的发布测试里增加「性能预算」一栏）。

---

## 7. 验证方式（复测口径）

1. **静态与接口**（对隔离实例或重启后的 8010）：
   ```bash
   python perf_probe.py http://127.0.0.1:8010 probe.json      # 体积/中位耗时/缓存头
   python wire_probe.py http://127.0.0.1:8010 wire.json       # identity vs gzip 线上字节
   python query_probe.py query.json                            # 需指向临时副本 DATA_DIR（只读生产库）
   ```
   看：`bytes`/`gzip_bytes`、`content_encoding`、`cache_control`、`queries_per_request`、`median_ms`。
2. **页面**（独立无头 Chrome + 隔离实例）：
   ```bash
   node perf_cdp.mjs cdp.json   # Fast4G / Slow4G / 本机 × (首页 / 课程页 / 逐句精听页)
   ```
   看：`fcpMs`、`lcpMs`、`readyMs`、`totalTransfer` 与 `byType`。
3. **预算验收**：对照 §2 状态列；每次优化后同法复测并更新本报告（版本号递增）。
4. **上线前**：在公网 4G 真机复测「首页 TTFB」与「点开逐句精听→首句出声」，与 PM 成功指标（TTFB<500ms、音频起播<1s，见《LINGUA-产品需求与迭代优先级清单》）对齐。
5. **前置提醒**：生产容器 `lingua-video` 目前是 2026-12-26 启动的旧进程（`/api/v1/contents/meta`、`/api/v1/subscriptions/meta` 404），上线/复测前需重启以加载当前仓库代码；本报告接口数值来自当前代码的隔离实例（同库快照）。

---

## 8. 附：数据规模与证据文件

**数据快照（2026-12-31 10:25，`data/lingua_video.db` 61.5MB）**

| 表/目录 | 规模 |
| --- | --- |
| 视频 | 123（88 条带系列，6 个系列；35 条独立；3 节 demo） |
| 句子 | 16,640（单课 12–345 句，中位约 110 句） |
| 重点词/短语 | 13,743 |
| 用户 / admin 单词本 | 116 / 124 条 |
| journey session | 198（含 1 条 stage=video 的 active：179 句、95 词、已完成 5 句） |
| 媒体 | `data/` 27.8GB；封面 123 张 6.61MB（中位 49.8KB）；`clips_audio/*.m4a` 16,640 个 1.45GB（平均 84.9KB） |

**证据文件（`docs-hub/02-技术与部署/perf-baseline-v0.1/`）**

| 文件 | 内容 |
| --- | --- |
| `perf_probe.py` / `probe_8077.json` | 隔离实例 8077 的静态/API/媒体耗时中位数、体积、缓存头（10:28 采集） |
| `wire_probe.py` / `wire_8077.json` | identity vs gzip 原始字节；缓存头 |
| `query_probe.py` / `query_probe_out.json` | 每端点 SQL 数、DB 耗时、Top 重复 SQL；4 个热点 cProfile |
| `perf_cdp.mjs` / `cdp_perf.json` | 无头 Chrome 首屏/课程页/逐句精听页的 FCP/LCP/CLS/就绪时间/资源瀑布（Fast 4G、Slow 4G、本机；冷缓存与重载） |

> 说明：证据脚本在 `docs-hub` 中已去掉默认凭据，运行需设 `LINGUA_PROBE_IDENTIFIER` / `LINGUA_PROBE_PASSWORD` 环境变量（仅内存使用，不入库）；`cdp_perf.json` 中媒体 URL 的 `access_token` 已脱敏。本报告不包含任何密码或令牌。
