# LINGUA 精听工坊 — 项目交接 / 上下文说明

> 给后续接手的人或 AI 助手：先读本文件；更细的历史日志在 `docs/context/`（WorkBuddy 项目记忆）。本文件不包含任何密钥明文，密钥都在工程根目录 `.env` 和 `data/ai_config.json`。

## 1. 项目是什么
本地/自托管的英语精听学习应用：上传视频 + 中英字幕（或无字幕自动识别），自动生成逐句中英文本、词汇/短语抽取、单词与短语扩展、美式/英式双口音发音，并提供「听力考试 → 单词背诵 → 无字幕精听（盲听/慢听/逐句/回顾）→ 英文复述」完整学习旅程与多用户账号体系。

- 技术栈：FastAPI + SQLAlchemy + SQLite（WAL 默认，可环境变量切换）+ 原生 ES Module 前端（无构建步骤）+ ffmpeg + faster-whisper CPU（base.en）+ yt-dlp。
- 工程根目录：原 Mac `/Users/mergo/Desktop/workspace/lingua-video`；已迁移到 Windows 服务器 `C:\lingua-video`（与 Mac 版各自独立）。
- 默认端口：8010。

## 2. 目录结构（工程根 = Docker 外挂目录）
```
app/                后端 FastAPI（routers/、services/、models.py、db.py、config.py、deps.py）
web/                前端 index.html + assets/js/*.js（pages-*.js、word-card.js、word-detail.js、sentence-view.js、ui.js、api.js、app.js）+ styles.css
scripts/            运维/数据脚本（词典重建、音频预下载、回填、备份等）
resources/          词表与补充词典 JSON（k12_wordlists.json、dictionary_extra.json 等）
data/
  dict/ecdict.sqlite          离线词典（当前约 1.95 万词 / 5 万短语；差集 7 档等级）
  models/faster-whisper-base.en/  CPU ASR 模型（141MB）
  media/audio/words/          US/UK 本地发音 mp3（约 4.5 万个文件）
  media/seed/                 3 节 TED 演示课切片/封面
  media/videos/               用户上传课程的转码视频、切片、封面（每课一个 v_xxx 目录）
  media/uploads|recordings/   上传原片、单词录音
  cache/                      word_audio_index.json、MW 查词缓存、word_details/translations 等
  lingua_video.db             SQLite：用户、课程、句子、单词、单词本、精听会话、批量任务、word_details
  ai_config.json              管理端 AI 配置（覆盖 .env）
  reports/                    语音缺口报告与预下载状态
.env                本地密钥/配置（AI、韦氏、管理员、微信登录等；勿公开）
Dockerfile          运行时镜像定义（只装环境，不含代码/数据）
docker-compose.yml  单容器 lingua-video，外挂 . 到 /app
requirements-runtime.txt  镜像内安装的运行时依赖
docs/               本文件、MIGRATE-WINDOWS.md、context/（历史记忆）
tests/              pytest（116 项）
```

## 3. 主要功能模块（均已实现并测试）
- **词典与等级**：离线 ECDICT 19,235+ 词 / 50,944 短语；7 个互斥等级（初中 zk / 高中 gk / 四级 cet4 / 六级 cet6 / 专四 tem4 / 专八 tem8 / 进阶 ky+toefl+ielts+gre），每词只保留最低级（`lexicon.lowest_exam_tag`）；专四/专八/托福/GRE 独有词不限量抽取。
- **全界面点词**：任意英文单词可点开快捷词卡（音标、US/UK 发音、释义、例句、加入单词本、完整扩展页）；变形还原原形；词卡后台可调 `/api/v1/words/detail` 回填并缓存。
- **词/短语扩展页**：`word_details` 表持久化；解析视频抽词后 `detail_prewarm` 4 线程并发生成（每视频上限 80 项，已入库跳过）；扩展页字段含多义项、语体、用法、搭配、例句、派生词、近反义词、词源。
- **近似音/形**：`services/confusables.py`（同音/近音、拼写近似、多音词、多义项），均有 IPA 与双喇叭、可直接加单词本。
- **句子标注**：语境词组（如 computational cognitive scientist ↔ 计算认知科学家）英中同步高亮、可重听/加单词本、进入精听候选；难词内联 IPA；关键词 chips；「跟随字幕/跟随视频」切换（`lingua_follow_mode`）。
- **视频导入**：上传上限 2048 MB（`MAX_UPLOAD_MB`）；支持视频+中英字幕（单文件双语或 EN+ZH 两文件）、视频+英文字幕、无字幕 Whisper；字幕 `.srt/.vtt/.ass/.ssa`（≤10MB）；拖拽自动识别视频与字幕；中英字幕时间轴自动偏移/帧率缩放对齐 + `subtitle_offset_ms` 手动偏移；超时长裁剪。
- **学习旅程**：开始时可配等级与每轮词量（12/20/30/50/全部）→ 听力考试（只看「查看答案」显示单词+音标+释义，再选「听出来了 / 没听对」；没听对默认加单词本并需连续听对 2 次）→ 单词背诵 → 无字幕视频（默认不遮挡画面，右下角高亮「遮挡画面（盲听）」按钮；被遮挡时可恢复；选 0.75×/1.0×；逐句精听支持 0.75/1.0 倍速、显示原文与翻译、点词查词、内联 IPA、关键词 chips、重听喇叭、下一句随时可点；可跳过各阶段）→ 英文复述（录音/文本，AI 点评可选）。
- **本地语音**：单词/短语/近似词/关联词 US+UK 双喇叭，缺口音灰化禁用+斜杠；源顺序 MW→有道→DictionaryAPI.dev→say（Linux 用 espeak-ng）；管理端「本地语音覆盖」可查看缺口并按等级分批预下载。当前覆盖率：complete 19501 / missing_uk 0 / missing_us 0 / missing_both 398（398 为词典在线补充的新词，可跑 `scripts/preload_missing_audio.py` 补齐）。
- **多用户与隔离**：
  - `users`（邮箱/手机号/密码哈希/role/status/wechat_openid）+ `auth_tokens`（哈希存储、30 天、可吊销）。
  - 注册/登录（identifier 自动识别邮箱或手机号）、微信小程序登录 `POST /api/v1/auth/wechat/login`（需 `.env` 配 `WECHAT_APP_ID` / `WECHAT_APP_SECRET`）、登出、`GET/PATCH /auth/me`、改密码。
  - 默认管理员：`admin@lingua.local` / `lingua123456`（首次启动或老库迁移时创建；`.env` 的 `ADMIN_EMAIL/ADMIN_PASSWORD/ADMIN_PHONE` 可覆盖，已有用户后不会覆盖）。**请尽快改密码**。
  - 用户隔离：`videos.owner_user_id`、`wordbook_entries.user_id`（唯一键 `(user_id, lemma_key, item_type)`）、`journey_sessions.user_id`、`batch_jobs.user_id`；视频库只返回公共演示课 + 自己上传；精听/单词本/录音/批量任务/统计/单词查词上下文全按当前用户过滤。
  - 私有媒体：`/media/videos|uploads|recordings` 需登录并校验归属（浏览器 Cookie 自动带；API/App/小程序用 `Authorization: Bearer` 或 `?access_token=`）；`/media/seed/` 演示课与 `/media/audio/` 公共音频公开。
  - 管理端 `#/admin` 仅 admin：用户搜索/角色/停用启用/重置密码/删除、AI 配置、本地语音覆盖与预下载、全站概览；`#/account` 改昵称/改密码/退出。
- **Docker 部署**：见第 4 节。

## 4. 运行与部署
### Mac 本机（原生）
```bash
cd /Users/mergo/Desktop/workspace/lingua-video
env -u PYTHONPATH .venv/bin/python -m pytest -q        # 116 项
./start.sh                                             # http://127.0.0.1:8010
```
### Windows 服务器（Docker，当前生产环境）
- 访问方式：`ssh mwj-ssh`（别名指向 `mwjma@ssh.meiwenjuan.cn`，经 cloudflared；局域网 IP 192.168.5.15）。Windows 11 Pro，64GB/12 核，管理员账号 `mmcc\mwjma`；Docker Desktop 4.103.0 + WSL2（Ubuntu-24.04 / docker-desktop 发行版）。
- **重要**：Docker Desktop 引擎必须由已登录的 Windows 桌面会话启动（headless SSH 直接起会报 `Secrets Engine: logon session does not exist`）。重启 Windows 后需有人在桌面登录一次；之后容器 `restart: unless-stopped` 会自动启动。
- 文件：
  - 工程外挂目录：`C:\lingua-video\`（与 Mac 工程结构相同，含 `.env`、`data/`）
  - 迁移归档：`C:\Users\mwjma\lingua-migrate\`（镜像 tar 360MB + 工程 tar 3.4GB，已不再需要，可留作备份）
  - `C:\lingua-video\docs\context\` 与 `C:\lingua-video\.workbuddy\memory\`：历史上下文记忆
- 常用命令（PowerShell / SSH 到 Windows）：
  ```powershell
  cd C:\lingua-video
  docker compose ps
  docker compose up -d              # 或 docker compose restart lingua-video
  docker compose logs -f --tail=100 lingua-video
  docker compose stop lingua-video
  docker compose down                # 只删容器/网络，数据在 C:\lingua-video\data
  curl.exe http://127.0.0.1:8010/api/v1/health
  ```
- 容器 `lingua-video`：镜像 `lingua-video:runtime`（linux/amd64，1.5GB）；`C:\lingua-video` bind mount 到 `/app`；端口 `0.0.0.0:8010->8010`；healthcheck 正常；Windows 防火墙已加规则 `LINGUA 8010`（LocalSubnet TCP 8010）。
- 从 Windows 本机访问：`http://localhost:8010`。Mac 到 192.168.5.15:8010 受网络隔离/路由影响不通（Windows 本机自测正常）。
- 外挂机制：改 `C:\lingua-video` 下的 Python 代码后 `docker compose restart lingua-video` 生效；只改前端/数据刷新浏览器即可；无需重建镜像。改 `.env` 后 `docker compose up -d --force-recreate`。

### Docker 镜像重建 / 导出（在 Mac 上交叉构建 x86）
```bash
docker buildx build --platform linux/amd64 \
  --build-arg BASE_IMAGE=docker.m.daocloud.io/library/python:3.12-slim \
  -t lingua-video:runtime --load .
docker save lingua-video:runtime | gzip -1 > backups/migrate-to-windows/lingua-video-runtime-amd64.tar.gz
```
- 镜像内只有环境：python:3.12-slim + ffmpeg/ffprobe + espeak-ng + libgomp1 + curl + tzdata + `requirements-runtime.txt`（FastAPI、Uvicorn、SQLAlchemy、pydantic-settings、httpx、yt-dlp、opencc、faster-whisper 等）。默认用阿里云 Debian/PyPI 源（可用 `--build-arg PIP_INDEX_URL=...` 覆盖）。
- compose 默认 `SQLITE_JOURNAL_MODE=DELETE`（避免 Docker Desktop bind mount 上 WAL shared-memory mmap 兼容问题）；原生运行默认 WAL。

## 5. 关键配置（`.env` / 环境变量，勿提交仓库）
- `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_PHONE`：默认管理员
- `AUTH_TOKEN_DAYS`（默认 30）
- `WECHAT_APP_ID` / `WECHAT_APP_SECRET`：微信小程序登录（未配置时接口返回 503）
- `AI_BASE_URL` / `AI_API_KEY` / `AI_MODEL`（另有 `data/ai_config.json` 管理端可改）
- `MW_LEARNERS_KEY` / `MW_COLLEGIATE_KEY`（韦氏词典音频/释义）
- `WORD_AUDIO_SOURCE`、`ENABLE_ONLINE_AUDIO`、`ENABLE_DICTIONARYAPI_AUDIO`
- `MAX_UPLOAD_MB`（默认 2048）、`SYNC_JOBS`（测试用 true）、`SQLITE_JOURNAL_MODE`、`LINGUA_PORT`
- 其他：`DATA_DIR`、`DICTIONARY_PATH`、`HOST`、`PORT`、`TZ`（compose 内已设）

## 6. 数据与备份
- 当前数据：30 节课程（3 公共演示 + 27 私有上传），用户默认管理员 1 个（另有历史测试用户均已清理或仅存在于早期环境），单词本 23 条（22 词 + 1 短语），精听记录 active 7 / completed 3，词典 19,501 词。
- 备份 = 复制 `C:\lingua-video\data\` + `.env`（先 `docker compose stop lingua-video` 保证 SQLite 一致；或 `scripts/docker_backup.sh` 在容器运行时做一致性快照）。不要删除 `data\`。
- 迁移到其它机器：复制整个 `C:\lingua-video\` 目录 + `docker load` 镜像 tar，`docker compose up -d` 即可。

## 7. 已知事项 / 后续可做
- Windows 重启后需桌面登录一次以启动 Docker Desktop（如需无人值守可配置自动登录或改用 WSL2 内 Docker Engine + 计划任务）。
- Mac→Windows 局域网 8010 不通（网络层隔离）；若需公网/小程序访问，需在 Windows 侧配置 HTTPS 反向代理（Caddy/Nginx）、域名与备案；小程序还需配置 request/uploadFile/downloadFile 合法域名，并把 `WECHAT_APP_ID/SECRET` 写入 `.env`。
- 语音缺口 398 个新词（可 `docker exec` 或本机运行 `scripts/preload_missing_audio.py` 补齐；需要外网）。
- 未接短信/邮箱验证码服务商；无找回密码流程；视频上传/转换任务在服务进程线程内执行，重启会中断，启动时 `services/recovery.py` 会自动重新入队。
- 迁移用的 Windows 归档位于 `C:\Users\mwjma\lingua-migrate\`，确认稳定后可删除；Windows 解压时产生的 macOS `._*` 元数据已清理。
- 演示课与数据版权仅限本地原型，正式上线需替换授权词典、TTS 与视频内容。

## 8. 上下文打包位置
- 本文件：`docs/PROJECT-HANDOFF.md`
- 历史工作记忆（WorkBuddy 格式）：
  - `docs/context/MEMORY.md`（精简长期记忆）
  - `docs/context/2026-12-16.md`、`2026-12-17.md`、`2026-12-18.md`（每日工作日志）
  - 同时复制到 `C:\lingua-video\.workbuddy\memory\`（如后续在 Windows 上用 WorkBuddy 打开该目录，可直接作为项目记忆读取）
