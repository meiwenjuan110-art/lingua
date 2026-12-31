# LINGUA 精听工坊 · 测试清单与执行结果摘要

> 对应任务分配器 #5「测试开发」｜盘点日期：2026-12-31｜被测工程：`C:\lingua-video`（v1.0.0）

## 1. 盘点结论

- 现有 pytest 套件：**16 个测试文件 / 125 个测试函数 / 135 个收集用例**（参数化展开 10 例）。
- 本次新增回归文件 `tests/test_qa_regression.py`：**4 个回归检查**，现共 **17 文件 / 129 函数 / 139 收集用例**。
- 全量执行结果（接入 ffmpeg/ffprobe 后）：**137 通过 / 1 失败 / 1 预期失败（XFAIL）**，失败与 XFAIL 均指向同一已知缺陷 **BUG-01（Windows 原生运行私有媒体 404）**。
- 配套 QA 套件（隔离实例 8011 + 无头 Chrome）：API 功能与安全 55/56、页面渲染与基础交互 28/29、页面深度交互 12/12、生产实例只读基线 10/10、前端 JS 语法 16/16。合计 **242 项、239 通过、3 失败（对应 2 个缺陷）**。

## 2. 测试环境与前置条件

| 项 | 要求 / 实测 |
| --- | --- |
| Python / pytest | Python 3.13.14 / pytest 9.2.0（`pyproject.toml` 要求 >=3.12） |
| 媒体工具链 | **必须同时有 `ffmpeg` 与 `ffprobe` 在 PATH**；默认 PATH 缺失会静默跳过 33 个媒体流水线用例（24% 覆盖缺口） |
| 本机可用二进制 | `ffmpeg`：`imageio_ffmpeg` 自带；`ffprobe`：剪映目录；本次已链接到工作区 `.tools/` 并在命令中前置 PATH |
| 数据隔离 | `tests/conftest.py` 使用临时 `DATA_DIR` + `SYNC_JOBS=true`，不触碰生产库 `C:\lingua-video\data\lingua_video.db` |
| 生产服务 | `http://127.0.0.1:8010`（Docker 容器 `lingua-video`）持续健康，仅做只读检查 |

## 3. 现有测试用例清单

| 测试文件 | 函数数 | 覆盖域与关键检查点 |
| --- | ---: | --- |
| `test_api.py` | 8 | 双语字幕上传流水线、上传校验、无字幕 ASR 回退、URL 导入与批量任务、完整精听旅程与奖章、单词本/录音/删除 |
| `test_auth_and_isolation.py` | 4 | 邮箱/手机注册登录、登出、改密、微信登录 Mock、多用户视频/单词本/旅程/统计隔离、私有媒体鉴权、管理员用户管理 |
| `test_subtitles_vocab.py` | 8 | SRT/VTT/双语解析、DP 单调对齐、ASR 分段去重、词形还原、离线选词与等级筛选 |
| `test_listening_and_sentence_step.py` | 11 | 听力错词循环 2 次、答对即过、逐句精听翻译/术语/标注、字幕时间偏移、时间轴变换与裁剪 |
| `test_learning_upgrades.py` | 11 | 多等级合并选词、整阶段跳过、生词自动入本、近似音/近似形、扩展页与常用标记 |
| `test_exclusive_levels_and_coverage.py` | 6 | 7 档互斥差集等级、等级计数一致性、语音缺口统计与预下载状态 |
| `test_rounds_and_audio.py` | 6 | 专四/专八/托福/GRE 独有词不限量、每轮词量、双口音可用性缓存、语音预热 |
| `test_collocations_and_details.py` | 5 | 语境词组抽取与英中高亮、词组进入听写、扩展页 SQLite 持久化、预生成跳过 |
| `test_srs_review.py` | 6 | 复习偏好与每日计划、评分更新 SRS、幂等与续做、用户隔离、掌握间隔同步 |
| `test_analytics_search_week.py` | 5 | 搜索过滤/分面/游标、系列课程、首页汇总与周报、事件统计、公开分享落地页与私密守卫 |
| `test_translate_gloss.py` | 7 | 离线关键词释义、MyMemory/Google 回退、失败标记、重译接口 |
| `test_merriam.py` | 15 | 韦氏 HTML 清洗、音频目录规则、英文释义裁剪、词条匹配、解析与发音回退 |
| `test_tem_ai.py` | 10 | 专四专八词典与标签、AI 评分 JSON 解析与容错、分数钳制、旅程等级 |
| `test_ai_admin_and_word_detail.py` | 11 | AI 配置掩码与持久化、模型列表、连接测试、扩展页 AI 生成与缓存、离线兜底 |
| `test_ai_tutor_memos.py` | 7 | AI 多轮对话、未配置回退、拒答开关、备忘录隔离与校验、每日复习批处理 |
| `test_recovery.py` | 5 | 中断任务重启恢复、批量任务断点续跑、孤儿视频认领与去重 |
| `test_qa_regression.py`（新增） | 4 | 见第 4 节 |

## 4. 本次补齐的关键回归检查项

新增文件：`C:\lingua-video\tests\test_qa_regression.py`

| 用例 | 类型 | 作用 |
| --- | --- | --- |
| `test_media_toolchain_ffmpeg_and_ffprobe_available` | 环境前置 | 缺少 ffmpeg/ffprobe 时直接失败，防止 33 个媒体用例被静默跳过 |
| `test_secret_hashes_never_exposed_in_auth_and_admin_responses` | 安全 | 登录 / 认证信息 / 管理员用户列表不得返回密码哈希、Token 哈希等敏感字段 |
| `test_media_path_traversal_rejected` | 安全 | `/media/../..` 路径穿越仅允许 SPA HTML 回退，不得泄露源码、`.env` 或 SQLite 内容 |
| `test_windows_backslash_media_path_ownership`（`xfail strict=True`） | BUG-01 守卫 | 断言普通用户可访问自己私有课程的 Windows 反斜杠媒体路径；修复后 XPASS 会主动提醒移除 xfail |

## 5. 可执行测试命令

### 全量后端回归（推荐）
```bash
# Windows Git Bash：先把 ffmpeg/ffprobe 所在目录加入 PATH
export PATH="/c/Users/mwjma/WorkBuddy/2026-12-30-18-01-23/.tools:/c/Users/mwjma/AppData/Local/JianyingPro/Apps/12.2.0.15103:$PATH"
cd /c/lingua-video
python -m pytest -q -rxX --tb=short
```

### 分组 / 单项执行
```bash
python -m pytest -q tests/test_qa_regression.py          # 新增回归检查（约 6 秒）
python -m pytest -q tests/test_auth_and_isolation.py     # 用户隔离与私有媒体
python -m pytest -q tests/test_api.py tests/test_listening_and_sentence_step.py  # 上传与精听主链路
python -m pytest -q -k "isolation or media or upload"    # 按关键字筛选
```

### 可视化 QA 套件（工作区 `C:\Users\mwjma\WorkBuddy\2026-12-30-18-01-23`）
需先在隔离数据目录启动 8011 实例（不污染生产库），并保持无头 Chrome 调试端口 9222：
```bash
python api_functional_test.py    # API 功能与安全边界（56 项）
python page_test.py              # 页面渲染与基础交互（29 项，含 16 张截图）
python page_deep_test.py         # 深度交互与移动端布局（12 项）
python prod_readonly_check.py    # 生产实例 8010 只读基线（10 项）
```

## 6. 执行结果摘要

| 套件 | 结果 | 证据文件 |
| --- | --- | --- |
| 全量 pytest（含新增回归） | **137 通过 / 1 失败 / 1 XFAIL**，70.9s | `pytest-qa-regression.log` |
| 新增回归文件单独执行 | **3 通过 / 1 XFAIL**，5.9s | — |
| API 功能与安全边界 | **55 / 56 通过** | `results_api.log`、`results_api.json` |
| 页面渲染与基础交互 | **28 / 29 通过** | `results_pages.log`、`results_pages.json`、`screenshots/` |
| 页面深度交互与移动端 | **12 / 12 通过** | `results_deep.log`、`results_deep.json` |
| 生产实例只读基线（8010） | **10 / 10 通过** | `results_prod.log`、`results_prod.json` |
| 前端 ES Module 语法 | **16 / 16 通过** | `node --input-type=module --check` |
| 完整视觉与缺陷报告 | 已交付 | `LINGUA-测试报告.html` |

## 7. 遗留缺陷与处理建议

1. **BUG-01（P1）Windows 原生运行普通用户无法播放自己的私有视频/切片**
   - 复现：`tests/test_auth_and_isolation.py:163`；API 套件 `SEC-08`。
   - 根因：`app/main.py:79-91` 收到的路径为反斜杠，`app/services/media_access.py:17` 仅 `lstrip("/")` 并按 `/` 拆分，导致所有权判定失败；管理员绕过路径校验不受影响，Docker/Linux 生产实例不受影响。
   - 建议修复：权限校验前使用 `check_path = str(path).replace("\\", "/").lstrip("/")`，不影响传给 `super().get_response` 的 path；修复后移除 `test_qa_regression.py` 中 `xfail`。
2. **BUG-02（P3）管理端页面标题未同步更新**
   - 复现：页面测试 `P-24`，从 `#/sources` 切到 `#/admin` 后 `document.title` 仍为「词库与来源 · LINGUA 精听工坊」。
   - 建议在 `web/assets/js/pages-admin.js` 的 `renderAdmin` 入口设置 `document.title = "管理端 · LINGUA 精听工坊";`。
3. **环境依赖**：README / CI 需显式声明 `ffmpeg` 与 `ffprobe`，否则 33 个媒体流水线用例静默跳过；新增 `test_media_toolchain_ffmpeg_and_ffprobe_available` 已把该风险转为显式失败。

> 本次所有写操作仅发生在隔离临时库（pytest `TEST_DATA`）与 8011 实例；生产数据库、媒体目录与 8010 服务均未改动。
