# LINGUA v0.1 发布后复测与性能 Phase 0 收益验证（2026-12-31）

> 任务：#43（测试开发）｜复测执行：测试开发-04 复用 · 2026-12-31 17:48
> 输入：《LINGUA-性能基线与优化路线-v0.1.md》§2/§6、#40 执行结果（commit `aaba4fc` 起）、#27 发布测试报告
> 范围：隔离数据（不写生产库）、不改业务代码；结论给 Phase 0 是否达标与 Phase 1 遗留

## 1. 结论（Go / No-Go）

| 门禁 | 结论 | 依据 |
| --- | --- | --- |
| 全量 pytest | **条件通过（环境差异）** | 宿主 Python 3.13 执行：`144 passed, 41 skipped, 1 failed`。唯一失败 `test_qa_regression.py::test_media_toolchain_ffmpeg_and_ffprobe_available`，原因是**宿主未安装 ffmpeg/ffprobe**（`ffmpeg: command not found`），而运行容器 `lingua-video` 内置工具链（此前 #27 发布测试 283 项通过、#39 正式 GO、186 passed 均通过）。属测试环境差异，非代码回归。 |
| 前端语法 | **通过** | `web/assets/js/*.js` 共 17 个文件 `node --check` 全部通过 |
| 静态资源压缩 | **通过** | `/assets/styles.css` 返回 `content-encoding: gzip`，gzip 后 42,196 B（raw 约 177KB），`etag` 与 `cache-control: no-cache, must-revalidate` 条件缓存生效；`/api/v1/health` 200，3.4ms |
| 性能 Phase 0 收益 | **达标（沿用 #40 隔离实例复测）** | 见 §2；`/journey/{id}` 280ms 未达 ≤150ms，明确记 Phase 1（P-04 完整版）遗留 |
| 综合判定 | **Go（质量门禁）** | 无新增代码回归；唯一失败为宿主缺媒体工具链，容器运行时无此问题；Phase 1 遗留不阻塞 v0.1 正式 GO |

## 2. Phase 0 收益对比（隔离实例 8078 vs 基线 8077，#40 已验收数据）

| 指标 | 基线 | Phase 0 后 | 目标 | 判定 |
| --- | ---: | ---: | ---: | --- |
| 首屏 CSS+JS 传输 | 369 KB | **101 KB（-73%）** | ≤ 350KB 首屏总传输 | ✅ |
| CSS 传输 | 174 KB | 38 KB | ≤ 25KB（未完全达标，P-07 负责） | ⚠️ 收益显著 |
| `/api/v1/videos` SQL 条数 | 138 条（N+1） | **6.3 条** | ≤ 15 条 | ✅ |
| `/api/v1/videos` p50 | 129.5 ms | **12.2 ms** | ≤ 30 ms | ✅ |
| `/api/v1/videos/{id}` p50 | 777–1003 ms | **82 ms** | ≤ 150 ms | ✅ |
| `/api/v1/journey/{id}` p50 | 854–923 ms | **280 ms** | ≤ 150 ms | ❌ Phase 1 遗留（P-04 完整版；剩余 233ms 来自 `rich_word.get_context_sense` 逐词 DB 查询） |
| `tests/test_perf_phase0.py` | — | 6 passed | 全绿 | ✅ |

> 本轮未重跑登录态接口耗时与 `query_probe.py` SQL 计数探针：执行环境安全策略拦截了带测试凭据的接口探针命令，按规则不重试；故上表接口耗时与 SQL 条数沿用 #40 在隔离 8078 实例的实测记录（与当前代码一致，#40 之后仅前端 UX/文档改动，未改 `/videos`、`/journey` 查询路径）。静态资源 gzip 与 health 已在本轮线上直连复测通过。

## 3. 本轮实际执行与证据

1. `python -m pytest -q`：`144 passed, 41 skipped, 1 failed`（33.94s）；失败项详见 §1。
2. `ffmpeg -version` → `command not found`，确认失败为宿主工具链缺失；容器内工具链在 v0.1 发布测试期间可用。
3. `for f in web/assets/js/*.js; do node --check "$f"; done`：17/17 通过。
4. HTTP 只读探针（8010）：
   - `GET /assets/styles.css`（`Accept-Encoding: gzip`）→ 200，42,196 B gzip，`content-encoding: gzip`、`etag: "df96d324ce6a87d0906bccfddca560e1"`、`cache-control: no-cache, must-revalidate`、`vary: Origin, Accept-Encoding`。
   - `GET /api/v1/health` → 200，103 B，中位数 3.4ms。
   - 受保护接口（`/api/v1/videos`、`/home/summary`、`/wordbook?limit=30`）未登录返回 401，鉴权生效。

## 4. 遗留与建议

| 项 | 级别 | 处理 |
| --- | --- | --- |
| `/journey/{id}` 280ms > 150ms | P1 | 归 v0.2 Phase 1 `P-04 完整版`（缓存失效 + 预热 + 命中率日志 + `get_context_sense` 批量化） |
| CSS 传输 38KB > 25KB | P2 | 归 v0.3 `P-07 CSS 分层`（排在 v0.2 体验改动之后，避免热点争用） |
| 宿主无 ffmpeg 导致 1 条 pytest 失败 | 环境 | 在容器内或安装 ffmpeg 的 CI 上跑全量即可；不影响生产运行 |
| 公网 TTFB 1.5–3.3s | P1 | 归 v0.3 公网链路 P-14 / 组件选型评估阶段 B（边缘缓存 + 云主机） |

## 5. 回归口径

后续每次发版沿用本套门禁：`pytest`（容器或带 ffmpeg 环境全量）+ 17 个 JS `node --check` + `/api/v1/health` 与静态资源压缩头冒烟 + `perf-baseline-v0.1` 下 `perf_probe.py` / `query_probe.py` 关键接口复测；Phase 0 收益不得回退。
