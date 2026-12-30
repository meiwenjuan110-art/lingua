# LINGUA 文档库总览

本库统一管理 LINGUA（英语精听工坊）的项目文档，代码与数据仍在 `C:\lingua-video`，本库不复制源码，只做分类、索引与全文检索。

## 关键路径

| 用途 | 路径 |
| --- | --- |
| 代码根目录 | `C:\lingua-video` |
| 本库根目录 | `C:\lingua-video\docs-hub` |
| 数据库 | `C:\lingua-video\data\lingua_video.db`（约 59 MB） |
| 容器服务 | `lingua-video`，默认端口 8010 |
| 旧会话工作区 | `C:\Users\mwjma\WorkBuddy\2026-12-18-00-45-45` |
| 会话归档来源工作区 | `C:\Users\mwjma\WorkBuddy\2026-12-30-16-53-29` |

## 项目速览

- 技术栈：FastAPI + SQLAlchemy + SQLite + 原生 ES Module 前端（无构建步骤）+ ffmpeg + faster-whisper CPU + yt-dlp。
- 部署形态：单个 Docker 容器只含运行时环境，项目代码与 `data/` 以 bind mount 整体挂载到 `/app`；Windows 上 `SQLITE_JOURNAL_MODE=DELETE` 以规避 WAL 共享内存问题。
- 核心链路：上传视频与字幕 → 逐句文本/词表抽取 → 听力考试 → 单词背诵 → 无字幕精听 → 英文复述。

## 已核实的历史状态（2026-12-30）

- 全量句子切片重切**已完成**：16,640 个 m4a 与 16,597 个 mp4 在 2026-12-28 11:26–13:14 全部更新，覆盖 123 个视频（120 个真实视频目录 + 3 个 demo）；`/tmp/reslice.log` 仅记录到 `[11/123]`，缺少尾部完成日志，但产物完整，无需重跑。
- 音频链路与纯音频听写页改动均已落地：`AUDIO_PREFETCH_AHEAD = 4`、`#jClipAudio`、`CLIP_PAD_BEFORE_MS = 350`、`CLIP_PAD_AFTER_MS = 450`。
- 详细决策见 [音频与句子切片设计要点](../01-产品与设计/音频与句子切片设计要点.md) 与 [运行与核查速查](../02-技术与部署/运行与核查速查.md)。

## 使用方式

- 入口总索引：[INDEX.md](../INDEX.md)
- 方案说明与脚本用法：[README.md](../README.md)
- 检索示例：`python tools\search_docs.py 预取 静默`
