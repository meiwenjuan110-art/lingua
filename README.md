# LINGUA 精听工坊 · 视频英语精听工具

一个可直接运行的 Python 全栈应用：**上传 / 导入视频 → 自动生成字幕与翻译 → 定位四级、六级重点词汇、短语与发音 → 逐句切片 → 单词本与发音录音 → 五步精听用户旅程 → 批量生成精听视频**。

- 后端：Python 3.12 · FastAPI · SQLAlchemy · SQLite · ffmpeg · faster-whisper（本地 Whisper）· yt-dlp · OpenAI 兼容大模型（Token Plan 千问，可在管理端切换）
- 前端：原生 HTML / CSS / ES Modules（无构建步骤、无外部 CDN 依赖），由 FastAPI 同源托管
- 默认地址：`http://127.0.0.1:8010`，API 文档：`/api/docs`
- 开箱即用：内置 3 节真实 TED 精听课程（约 1.5 分钟/节，共 43 句切片、97 个重点词、23 个短语），每个词 / 短语都已缓存美音 + 英音

![首页](docs/screenshots/home.png)

| 上传视频 | 精听完成奖章 |
| --- | --- |
| ![上传视频](docs/screenshots/upload.png) | ![精听奖章](docs/screenshots/journey-done.png) |

## 1. 快速启动

环境要求：macOS / Linux，`ffmpeg`、`ffprobe`（macOS：`brew install ffmpeg`），Python 3.12。

```bash
cd lingua-video
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # 可选；默认配置即可直接跑
# 可选：在 .env 填入韦氏词典 Key（MW_LEARNERS_KEY / MW_COLLEGIATE_KEY），启用官方美音与英文释义
./start.sh                    # 启动前会检查词典、Whisper 模型与 ffmpeg
```

打开 <http://127.0.0.1:8010>。手动启动等价于：

```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8010
```

> 当前工作目录里的 `.venv` 已安装好全部依赖，`data/models/faster-whisper-base.en`（约 138 MB，CTranslate2 int8 模型）与 `data/dict/ecdict.sqlite` 也已就绪。若换机器：`bash scripts/fetch_asr_model.sh` 从 ModelScope 下载模型；`scripts/build_dictionary.py` 用内置词书 + `resources/dictionary_extra.json` 离线重建词典，无需外网。

### Docker 部署与迁移（运行时镜像 + 外挂工程目录）

Docker 镜像只打包「运行环境」：`python:3.12-slim` + `ffmpeg/ffprobe`、`espeak-ng`（Linux 离线发音兜底）、`libgomp1`（faster-whisper CPU）、`curl`、`tzdata`，以及 `requirements-runtime.txt` 里的 Python 依赖（FastAPI / Uvicorn / SQLAlchemy / faster-whisper / yt-dlp / opencc 等）。**项目代码、词典、Whisper 模型、本地发音库、演示课、上传视频、SQLite 数据库和 `.env` 都不进镜像**，运行时把整个工程目录外挂（bind mount）到容器 `/app`：

```
lingua-video/                      ← 外挂目录（Windows 示例：C:\lingua-video）
├── app/ web/ scripts/ resources/  ← 代码、前端、脚本、词表等资源（改完无需重建镜像）
├── data/                          ← SQLite、上传视频、本地发音库、Whisper 模型、离线词典、缓存
├── .env                           ← AI / 韦氏 / 管理员 / 微信登录等密钥
├── docker-compose.yml             ← 把 ./ 挂到 /app，映射 8010，带健康检查
├── requirements-runtime.txt       ← 镜像构建时安装的依赖清单（只有它进镜像）
└── Dockerfile                     ← 运行时镜像定义
```

```bash
# 构建 / 导出 x86 运行时镜像（Mac Apple Silicon 也要显式指定 linux/amd64 给 Windows / x86 服务器用）
docker buildx build --platform linux/amd64 -t lingua-video:runtime --load .
docker save lingua-video:runtime | gzip > lingua-video-runtime-amd64.tar.gz

# 目标机器：加载镜像 + 解压工程目录后启动
docker load -i lingua-video-runtime-amd64.tar.gz
# 把工程文件夹（含 data/ 与 .env）放到 C:\lingua-video（Linux: /opt/lingua-video）
cd C:\lingua-video
docker compose up -d
curl http://127.0.0.1:8010/api/v1/health
```

- **镜像内只有环境**：导出压缩包约 360 MB（`docker load` 后约 1.5 GB），不含用户数据；以后换代码、更新词典/模型/音频、上传视频、改数据库都只改外挂目录，`docker compose restart lingua-video` 即可（前端静态文件刷新浏览器就生效）。
- **外挂目录即数据**：`docker-compose.yml` 使用 `volumes: - .:/app` 把工程根目录整体挂进容器，SQLite（`data/lingua_video.db`）、视频（`data/media/videos`）、发音库（`data/media/audio`）、词典（`data/dict/ecdict.sqlite`）、模型（`data/models/faster-whisper-base.en`）、缓存和 `.env` 都直接存在宿主机工程目录里，随目录一起备份/迁移，容器删除重建不丢数据。
- **SQLite 日志模式**：compose 默认 `SQLITE_JOURNAL_MODE=DELETE`，避免 Docker Desktop（尤其 Windows）bind mount 上 WAL 共享内存 mmap 的兼容问题；原生 Python 启动仍默认 WAL。需要时可在 `.env` 或环境变量里改回 `WAL`。
- **修改映射端口**：`LINGUA_PORT=8080 docker compose up -d`（容器内仍为 8010）。Windows PowerShell：`$env:LINGUA_PORT=8080; docker compose up -d`。
- **Windows 部署**：安装 Docker Desktop（WSL2 后端）后按上面三步即可；首次运行若 Windows 防火墙弹窗请允许专用网络访问 8010（或 `New-NetFirewallRule -DisplayName "LINGUA 8010" -Direction Inbound -Protocol TCP -LocalPort 8010 -Action Allow`）。工程目录与镜像 tar 可通过 U 盘 / 局域网 / `scp` 复制。
- **迁移到另一台机器**：把 `lingua-video-runtime-amd64.tar.gz`（或 arm64 镜像）与整个工程目录（至少 `app/ web/ scripts/ resources/ data/ .env docker-compose.yml requirements-runtime.txt`）复制过去，`docker load` 后 `docker compose up -d` 即可，无需导出/导入数据库。`scripts/docker_backup.sh` / `scripts/docker_restore.sh` 仍可用于容器内一致性快照备份（输出/恢复的是 `data/` 下的内容）。
- **联网能力**：AI 翻译 / 扩展生成 / 韦氏音频等通过 `.env`（或管理端 `#/admin`、`data/ai_config.json`）配置；不联网也能离线运行演示课、本地词典和本地发音库。
- **镜像构建加速**：Dockerfile 内默认使用阿里云 Debian 与 PyPI 镜像源；如网络环境不同可用 `--build-arg BASE_IMAGE=... --build-arg PIP_INDEX_URL=...` 覆盖。运行时镜像内置 ffmpeg / espeak-ng / faster-whisper 依赖，**不需要 GPU、不需要外网**。

### 账号体系与用户隔离（多用户）
- **登录方式**：邮箱 + 密码、手机号 + 密码（注册时可同时绑定邮箱/手机号），以及 **微信小程序登录**（`POST /api/v1/auth/wechat/login`，后端用 `code2session` 换取 openid，需在 `.env` 配置 `WECHAT_APP_ID` / `WECHAT_APP_SECRET`；浏览器端按钮会提示在小程序内使用）。
- **默认管理员**：首次启动或老版本数据迁移时自动创建 `admin@lingua.local` / `lingua123456`（可用 `.env` 的 `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_PHONE` 覆盖，已有用户后不会覆盖）。**原有单机数据（课程、单词本、精听记录、批量任务）会全部归到这个管理员账号下**；登录后请到 `#/account` 修改密码。
- **数据隔离**：`users` / `auth_tokens` 表 + 各业务表 `user_id`（`videos.owner_user_id`、`wordbook_entries.user_id`、`journey_sessions.user_id`、`batch_jobs.user_id`）；单词本唯一键改为 `(user_id, lemma_key, item_type)`；视频库只返回公共演示课 + 自己的上传；精听、答题、跳过、复述、单词本、录音、批量任务全部校验归属；词典、单词音频、演示课、`word_details` 扩展缓存继续全局共享。
- **私有媒体访问控制**：`/media/videos/...`、`/media/uploads/...`、`/media/recordings/...` 需要登录并校验归属（浏览器通过登录写入的 HttpOnly Cookie 自动携带；API / App / 小程序可用 `Authorization: Bearer` 或 `?access_token=`）；`/media/seed/...` 演示课与 `/media/audio/...` 公共单词音频保持公开。
- **登录态**：服务端随机 Token（DB 存哈希、默认 30 天）同时写入 `localStorage`（Bearer）与 HttpOnly Cookie；退出登录吊销当前 Token；修改密码会吊销该用户其他 Token；停用账号后已签发 Token 立即失效。
- **后台管理（仅管理员）**：`#/admin` 新增「用户管理」——用户搜索、注册信息、数据量统计、设为管理员/取消管理员、停用/启用、重置密码、删除用户及其数据；新增 `/admin/overview`、`/admin/users`、`/admin/users/{id}`、`/admin/users/{id}/reset-password`、`/admin/videos` 管理接口；AI 配置与本地语音覆盖/预下载接口也仅在管理员身份下可用。
- **认证接口**：`POST /auth/register`（`email` / `phone` + `password` + 可选 `nickname`）、`POST /auth/login`（`identifier` 可为邮箱或手机号 + `password`）、`POST /auth/wechat/login`（`code`）、`POST /auth/logout`、`GET /auth/me`、`PATCH /auth/me`、`POST /auth/change-password`。
- **未包含（如需可继续补）**：短信/邮箱验证码（当前为密码注册登录，未接入短信/邮件服务商）、微信开放平台网页扫码登录、找回密码邮件/短信流程、风控验证码与登录限流。

- **给 App / 小程序做后端时的注意点**：当前服务是单用户本地模式、无登录鉴权；上线到公网前建议加反向代理 HTTPS（小程序要求合法 HTTPS 域名并在微信后台配置 request / uploadFile / downloadFile 域名）、接口鉴权（Token / 登录）与限流；视频上传与异步任务可继续用现有 `/api/v1/videos/upload` + 状态轮询，或拆成独立 worker + 对象存储。

运行测试（116 项，覆盖上传流水线、字幕对齐（含时间轴整体偏移 / fps 缩放变换与超时长裁剪）、7 个互斥等级（差集：初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶）、多类别选词、专四专八独有词不限量抽取、每轮词量 / 全部单词、本地语音缺口统计与分批预下载、整阶段跳过、答错自动加入单词本、听力考试错词循环 2 次、逐句精听翻译/关键词/术语数据、近似音/近似形辨析与常用标记、短语用法搭配与 AI 缓存、单词/短语扩展页、AI 管理端配置与模型列表、长视频分段与分段精听、韦氏词典解析与发音回退、双口音音频可用性与预加载、翻译回退与离线关键词重译、AI 复述点评与回退、旅程状态机、单词本、批量任务、语音接口、语境词组抽取与句子标注、词组进入听写、扩展页 SQLite 持久化）：

```bash
.venv/bin/python -m pytest -q
```

## 2. 需求对照

| 你的要求 | 实现 |
| --- | --- |
| 视频链接（B 站 / YouTube） | `POST /videos/from-url` + 页面「粘贴视频链接」；yt-dlp 下载视频与可用字幕，有字幕直接对齐，无字幕自动 Whisper 听写 |
| 视频 + 英文字幕 | 解析 `.srt / .vtt`，自动翻译成中文（AI 大模型 → MyMemory → Google 翻译公共接口 → 离线关键词兜底） |
| 视频无字幕 | ffmpeg 抽 16k 单声道音频 → 本地 faster-whisper `base.en` 听写带时间戳英文 → 翻译 → 切片 |
| 视频 + 中英字幕 | 支持单个双语字幕文件，或英文字幕 + 中文字幕两个文件；用**字幕级动态规划（DP）单调对齐**再合并成句，处理时间轴偏移与字幕切分差异 |
| 重点短语、重点单词、语音分级 | 每节课输出约 36 个常规重点词 + 12 个短语（另有语境词组；仅专四 / 专八 / 托福 / GRE 的词汇不设上限，见下）；含 IPA 音标、中文释义、**韦氏英文释义**、互斥考纲标签（每个词只保留最低的一个等级：初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 考研 / 雅思 / 托福 / GRE）、美音 US + 英音 UK 发音；离线词典由 10 本词书 + 初中/高中词表合并并补充常用词（19,235 词 + 50,944 短语） |
| 单词语音库（上哪里找） | 配置 Key 后：美音用**韦氏学习者词典官方真人发音**（主）→ 有道发音（备，含英音）→ 系统语音兜底，全部本地缓存；页面「词库与来源」给出 5 类可替换来源与许可提示，详见下文第 5 节 |
| 视频逐句切片 + 对应句子、翻译 | ffmpeg 按句切出独立小视频（`s001.mp4…`），每句含起止时间、英文、中文、可点击重点词 chips、在线播放 / 下载 |
| 加入单词本、记录语音和词语 | ① 课程页右侧词汇面板勾选后「加入单词本」；② 点击句子里高亮的词 chips 单独加入；③ 完成页对未收藏词「全部加入单词本」；④ **听写中选择「没听清 / 不认识」时自动加入单词本**并在答案卡提示；单词本中可录制 / 回放 / 删除自己的发音，标记新加入 / 学习中 / 已掌握 |
| 用户旅程：选等级 → 本视频需知单词 | 课程页「开始精听之旅」弹窗**可多选类别**（初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶，如「六级 + 专四」），实时预览合并后的本视频需知单词（含音标、释义、发音）；7 个等级互不重叠（差集），弹窗里直接显示「各类别互不重叠：初中 x + 高中 y + … = 合计」；超过 5 分钟的视频还可在弹窗中选择只精听某一段 |
| 听力考试（先听发音，再看答案自评） | 只播发音不显示拼写；点「查看答案」后只显示**单词 + 音标 + 中文释义**（简洁版），再选「听出来了 / 没听对」。选「听出来了」→ 本轮不再出现；选「没听对」→ **默认自动加入单词本**，该词在本轮**至少再循环出现 2 次**（连续听对 2 次才算通过），再次没听对则重置循环；右上角可「跳过听力考试」 |
| 单词背诵（参考扇贝） | 只显示拼写；`认识` → 本轮不再出现；`不认识` → 显示答案 + 自动发音 + 自动加入单词本，并放回末尾再次出现；右上角可「跳过单词背诵」 |
| 无字幕视频：1× → 0.75×（可跳过）→ 逐句听 → 全部听 | 四步走，**每一步都有跳过按钮**：① 1.0× 盲听（可跳过）→ ② 0.75× 慢听（可跳过）→ ③ 逐句精听（**0.75× / 1.0× 倍速按钮**自由切换、自动播一遍后可随时点播放键或句中喇叭重听；**只保留「下一句」**，播放中也能随时跳转；「显示原文与翻译」后呈现与课程页句子列表一致的卡片：**原文 + 翻译 + 关键词/IPA 高亮 + 短语高亮与双喇叭 + 可点词查词 + 句末关键词 chips + 重听本句小喇叭**）→ ④ 1.0× 全片回顾（可跳过）；全程无字幕；盲听时**默认保留画面**，如需防止原视频自带的硬字幕泄露答案，可点视频**右下角高亮的「遮挡画面（盲听）」按钮**开启全画面模糊遮罩、只留声音（再点「显示画面」恢复；选择会记在 localStorage `lingua_mask_on`） |
| 视频上传与字幕对齐 | 单个视频上限放宽到 **2048 MB**（`MAX_UPLOAD_MB` 可调，前端从 `/meta` 读取实际上限）；支持「视频 + 中英字幕」（单文件双语或 EN/ZH 两文件）、「视频 + 英文字幕」、「无字幕 Whisper 听写」，字幕格式支持 `.srt` / `.vtt` / `.ass` / `.ssa`（≤10 MB）；支持把视频和字幕一起拖入上传页自动按扩展名与内容识别（单独拖字幕也会自动进入对应字幕槽位）。中英文字幕时间轴不一致时自动估算**整体偏移 + 帧率缩放**（`estimate_timing_transform`）后再做单调 DP 匹配；超出视频时长 / 负时间戳的字幕自动裁剪或丢弃，英文字幕全部不可用则回退 Whisper；整份字幕相对音频整体偏早/偏晚可在上传页填写**时间偏移（毫秒）**；对齐结果写入 `video.subtitle_sync` 并在课程页提示 |
| 语音输入英文复述 | MediaRecorder 录音 → 后端 Whisper 转写 → 可手动校对 → 提交；未配置大模型时启发式评分，配置 AI 后由大模型给分并写中文点评（失败自动回退）；麦克风不可用 / 权限拒绝时自动引导键盘输入 |
| 完成出现奖章 | 按复述得分颁发金 / 银 / 铜「精听奖章」，带彩带落下动画、四项学习数据、逐条复述反馈、关键概念覆盖、参考表达、一键把未收藏词加入单词本；复述页同样可「跳过英文复述，直接完成」 |
| 进阶：批量生成视频 | 「批量生成」页面一次粘贴最多 10 条 B 站 / YouTube 链接，后台队列依次跑完整流水线，每成功一条生成一节精听课；逐条展示进度与失败原因 |
| 每个词的近似音 / 近似形辨析（含常用标记） | 每个重点词（及单词本、答案揭示卡）展示「近似音 / 近似形 / 一词多音 / 一词多义」：近似音来自 CMU 发音词典音素比对，含完全同音（whole / hole、site / sight / cite、weak / week）和只差一个音素的近音（**want / won't**、quiet / quite、ship / sheep、went / want，点击可听发音）；近似形来自离线词书的拼写距离比对（**deliberate / delicate**、diary / dairy、desert / dessert、adapt / adopt 等），自动排除词形变化；一词多音为同一拼写的不同读音与词义（present n./v.、record、lead、read…）；一词多义来自离线词书多词性释义。更常用的词按词频表与考试词表权重标注「更常用」（如 deliberate → delicate 更常用） |
| 单词内容更丰富（扇贝式扩展页） | 课程词汇、单词本、揭示卡新增「扩展」按钮，打开扩展页：多义项、语体（日常口语 / 中性 / 书面正式）与语气（积极 / 消极 / 冒犯 / 视语境而定）、潜台词与使用提醒、日常用法、词组搭配（如 anxiety about sth / anxiety to do sth）、大字例句（目标词高亮）、同根词 / 派生词（anxious / anxiously）、近反义词（标注常用）与词源记忆；AI 生成并缓存，离线词书兜底 |
| 日常对话 vs 文绉绉、积极 vs 消极语气 | 扩展页「语气与使用场景」专门区分口语 / 书面语体和情绪色彩，并给出潜台词提醒：例如 **What's wrong with you?** 既可以是关心「你怎么了」，在尖锐语调下也是不耐烦 / 责备「你有病吗？」，说明何时会冒犯、正式场合怎么替换；近义词也标注「常用」 |
| 全界面词语可点击（快捷词卡） | 界面上所有学习词语都能点击：① 近似音 / 近似形 chips（词 + 音标 + 独立喇叭按钮播放发音，点词打开词卡）；② 一词多音每个读音旁有喇叭；③ 扩展页的派生词 / 近义词 / 反义词全部带音标（短语自动拼接逐词音标）和发音按钮；④ 课程词汇标题、字幕句子每个英文单词、例句/搭配里的每个词、句子重点词 chips、单词本词条与语境、听写揭示词全部可点。点任意词弹出**快捷词卡**：音标、美/英发音、词性释义、英文释义、语气提示（若已缓存扩展页）、1–4 条例句（优先带上你点击时所在的句子，目标词高亮）、**加入单词本**（无需先在课程词汇里勾选）和「查看完整扩展页」。变形词自动还原原形（architects → architect），缩写自动给释义（what's / won't / don't 等），常用虚词 from / has 等已补入离线词典 |
| 句子 / 字幕难点标注与词组高亮 | 每个句子和字幕都会自动标注：① **难听懂的重点词**用荧光底色 + 下划线标出，并在词后内联显示音标（如 vibrations `/vaɪˈbreɪʃn/`）；没有音标的词不标记；② **围绕重点词的语境词组**用蓝色底色整体标注并附短语音标（如 computational cognitive scientist），译文里对应的「计算认知科学家」用黄色底色高亮；③ 短语旁有「重听这个短语」喇叭按钮与「把这个短语加入单词本」按钮（加入后变 ✓）；点击短语或译文高亮都能打开快捷词卡；④ 字幕（主播放器下方）与逐句列表使用同一套标注 |
| 逐句列表跟随方式 + 字幕按钮对句子生效 | 「逐句切片」标题右侧新增「列表：跟随字幕 / 跟随视频」切换：**跟随字幕**（默认）播放时句子列表不自动跳动，点哪句听哪句；**跟随视频**播放时自动滚动到当前句（选择记忆在浏览器）。主播放器上方的「中英 / 仅英文 / 仅中文 / 关闭」字幕按钮现在同时作用于下方所有句子卡片（关闭后句子只保留时间轴与播放按钮）；点击句子仍可在主播放器定位播放 |
| 语境词组自动抽取并进入听写 | 解析视频时围绕重点词按词性模式（形容词 + 名词等）抽取语境词组（如 computational → **computational cognitive scientist**），仅在译文里能对齐到真实中文对应词（「计算认知科学家」）时才收录，存为短语（含音标、中文释义、原句上下文）；存量课程用 `scripts/backfill_collocations.py` 回填。精听 / 听写的候选词池会包含这些语境词组（每个会话最多 2 个，计入原词数上限），可直接听音写短语 |
| 解析时并发生成扩展内容并入库 | 视频解析到词汇抽取阶段时，立即用 4 线程后台池并发生成单词 / 短语的扩展页内容（`services/detail_prewarm.py`），与后续韦氏释义、发音、写库并行；生成结果写入 SQLite `word_details` 表（跨课程共享，重启不丢），启动时也会把旧的 `data/cache/word_details.json` 迁移进库；已生成过的词 / 短语只确保入库、不重复请求模型；打开词卡或扩展页时优先命中数据库，瞬时返回 |
| 差集等级：7 个互不重叠的等级（新增初中 / 高中） | 把 19,235 个单词做成差集划分：每个词只保留它所在的**最低**等级，优先级 `初中(zk) < 高中(gk) < 四级(cet4) < 六级(cet6) < 专四(tem4) < 专八(tem8) < 考研(ky) < 托福(toefl) < 雅思(ielts) < GRE(gre)`，前端 7 张卡片为 **初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶**。例：sustainable 同时属于高中/四级/六级/托福/雅思 → 只算高中；deliberate 同时属于四六级/专四专八/考研/托福/雅思/GRE → 只算四级；student / information → 初中；architecture → 高中。重新划分后各等级词数：初中 1,951、高中 1,898、四级 1,237、六级 1,161、专四 1,923、专八 4,815、进阶 6,171（考研 30 + 托福 2,890 + 雅思 127 + GRE 3,124 的合计，标签仍保留各自具体考试），未分级 79；用 `scripts/reclassify_exam_levels.py` 可重复执行并自动重标所有存量课程 / 单词本 / 种子课；缺失语音预下载用 `scripts/preload_missing_audio.py`（可断点续传）。以 Hinton 风险视频为例：原来 23+15+15+37+39 的重复计数变为 初中 12 + 高中 14 + 四级 6 + 六级 4 + 专四 1 + 专八 2 + 进阶 0 = 39 个，与合并后的 39 个完全一致 |
| 专四 / 专八 / 托福 / GRE 独有词不限量抽取 | 按差集等级抽取：最低等级为 `tem4 / tem8 / toefl / gre` 的单词全部保留，**不设个数上限、也不占用 36 个常规重点词配额**；其余等级仍按分数选 36 个。存量课程已用 `scripts/backfill_unlimited_words.py` 回填（地理课 84–179 词） |
| 本地语音缺口统计 + 按等级分批预下载 | 「管理端」有「本地语音覆盖」面板，接口 `GET /api/v1/audio/coverage`，报告 `scripts/audio_report.py` 输出 `data/reports/audio_coverage.json` 与 `data/reports/audio_missing_words.csv`。按等级（初中 → 高中 → 四级 → 六级 → 专四 → 专八 → 进阶 → 未分级）分批并行预下载缺失的 US + UK 音频：`scripts/preload_missing_audio.py` 在后台独立进程运行，可用 `POST /api/v1/audio/preload/start` 启动 / 断点续传，管理端实时显示总进度、当前等级、每个等级完成数、成功 / 只缺一口音 / 失败数量与失败清单；`GET /api/v1/audio/preload/status` 返回实时进度（进程退出后自动标记为已停止）。批量模式跳过韦氏 API，直接用有道 US/UK（带断线重试）→ DictionaryAPI.dev → 本机 say；已存在的音频文件不重复下载，中断后再点继续只处理仍缺失的词 |
| 每轮词量可调 + 全部单词 | 「开始精听之旅」弹窗新增「本轮词量」：12（默认）/ 20 / 30 / 50 个 / **全部单词**；选择会记住。`POST /videos/{id}/journey` 新增 `limit`（数字或 `"all"`），`"all"` 会纳入所选类别的全部单词与全部语境词组；会话状态返回 `round_limit`，再练一遍时沿用同一设置 |
| 听写核对步骤（查看答案 → 听出来了 / 没听对） | 听力考试默认只有「查看答案」按钮；点击后展示简洁答案卡（**单词 + 音标 + 中文释义**，单词可点开快捷词卡）并出现「听出来了 / 没听对」两个选项。选「听出来了」且此前没听错则直接通过；选「没听对」记为失败、**默认自动加入单词本**、重置循环为还需连续听对 2 次；循环期间每次听对会提示「还要再听对 N 次」，队列末尾重新出现直到通过 |
| 全界面双喇叭（US + UK），缺失口音灰化划掉 | 除单词本身外，近似音 / 近似形 chips、一词多音、扩展页派生词 / 近反义词、课程词汇、单词本、快捷词卡、句子里的短语重听、答案揭示卡与听写核对页的**每个喇叭都是 US + UK 两个**。后端为每个词 / 关联词返回 `audio_us_avail` / `audio_uk_avail`：某个口音没有音频时，对应喇叭变灰、加斜杠图标并禁用（`disabled`，不可点击）；播放时若发现音频 404 也会即时把该口音灰化。听力考试的大播放按钮会自动选用可用口音 |
| 解析时并行预下载英美音频 | 解析视频抽完词汇后立即用 10 线程池并行下载音频（`services/audio_prewarm.py`）：目标单词、短语、每个单词的近似音 / 近似形 / 一词多音词，以及扩展页生成后出现的派生词 / 近义词 / 反义词；本地已有音频直接复用不联网。音频来源：韦氏官方美音 → 有道（US `type=2` / UK `type=1`，自动把有道返回的 WAV 转成 MP3）→ DictionaryAPI.dev（单词的 `-us.mp3` / `-uk.mp3`）→ 本机 `say`（Samantha / Daniel）+ ffmpeg。每个词每个口音的结果记在 `data/cache/word_audio_index.json`，缺的口音不会反复重试；课程标记完成前最多等 25 秒，剩余任务在后台继续。存量数据已用 `scripts/prewarm_audio.py` / 回填脚本预下载（5,000+ 个音频文件） |
| 管理端切换模型 | 左侧「管理端」页面：实时拉取 `/models`、下拉或手动输入模型 ID、修改 Base URL / API Key、启用 / 暂停 AI、测试连接（延迟 + 返回内容）；保存后写入 `data/ai_config.json`（权限 600）并立即生效，无需重启 |
| 短语用法搭配 | 短语增加「用法」一行，例如 `be used to + doing / n. 习惯于……（to 是介词）`、`take over (sth) 接管｜take over from sb`；常见短语由内置人工模板离线提供，未收录短语在配置大模型后自动生成并缓存 |
| 例句放大 + 目标词高亮 | 课程页词汇面板、单词本、答案揭示卡与单词本的例句字号放大，句中对应的目标词（含 -s / -ed / -ing 等变形）用荧光底色高亮 |
| 超过 5 分钟视频提供切片 | 视频超过 5 分钟会按句子边界自动切成若干段，每段 **2–5 分钟**：课程页「分段观看」切换分段（播放器限制在本段内、逐句列表只看本段）；开始精听弹窗可选择「全片」或某一分段，只练该段的句子与词汇 |

> 说明：这里的「语音分级」落地为 **IPA 音标 + 美/英双发音 + 考纲等级标注**；听力与背诵采用用户自评式判断（与需求描述一致），**没有做声学发音打分**。如需要发音准确度评分，可在现有 `speech/transcribe` 接口旁接入讯飞 / Azure 的发音评估 API。

## 3. 页面导览

| 路由 | 页面 | 内容 |
| --- | --- | --- |
| `#/home` | 视频库首页 | 深绿 Hero、统计、继续精听、课程卡片（处理中自动轮询进度）、本周节奏、单词本速览 |
| `#/upload` | 上传视频 | 本地视频 / 粘贴链接；三种字幕情况；支持视频 + 字幕多文件一起拖拽自动识别、点击选择、校验报错、实时进度流水线、完成后自动进入课程；字幕支持 .srt / .vtt / .ass / .ssa |
| `#/video/:id` | 课程详情 | 播放器（中英 / 仅英 / 仅中 / 关闭字幕，0.75× / 1× / 1.25×，逐句高亮）、长视频「分段观看」条、右侧重点词汇面板（全部 / 初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶 / 短语筛选 + 多选加入单词本 + 用法 / 近似音近似形辨析 / 高亮例句 / 每词「扩展」按钮）、逐句切片列表（切片播放、下载、定位主视频、词 chips 快捷收藏）、**可多选类别 + 选择分段的开始弹窗** |
| `#/journey/:sid` | 精听之旅 | 听力考试 → 单词背诵 → 无字幕精听四小步 → 英文复述 → 奖章；**每一步都有跳过按钮**（含整阶段跳过与跳过复述直接完成）；盲听默认显示画面，视频右下角提供醒目的「遮挡画面（盲听）/ 显示画面」切换按钮；答错自动加入单词本；进度实时落库，可随时「保存并退出」下次续学 |
| `#/wordbook` | 单词本 | 搜索、类型 / 状态筛选、状态切换、单词发音、录制 / 回放 / 删除个人发音录音、来源课程跳转、每张卡片「扩展」按钮 |
| `#/batch` | 批量生成（进阶） | 多链接批量任务创建、任务列表、逐条结果与进度自动刷新 |
| `#/sources` | 词库与来源 | 引擎状态、生成流程、**单词语音库来源清单与许可**、四六级分级规则、上线替换清单 |
| `#/admin` | 管理端 · AI 模型与接口 | 当前模型 / 启用状态、模型下拉 + 常用模型快捷切换 + 手动输入、Base URL 与 API Key（掩码显示）、保存并应用、测试连接、刷新模型列表、AI 功能清单 |

界面为桌面优先，同时适配 390px 移动端（底部固定导航、单列卡片、弹窗自适应）。

## 4. 处理流水线

```
上传视频/字幕 或 链接
  → ffmpeg 转 H.264/AAC MP4（≤720p）+ 生成封面
  → 字幕：解析 SRT/VTT（去滚动重复、异常时间戳、说话人标签）
          或 yt-dlp 抓取字幕；无字幕 → ffmpeg 抽音 → faster-whisper 听写
  → 逐句合并：字幕 cue 合并成带句末标点的句子单元（≤14s / ≤260 字符 / 停顿 >1.5s 切分）
  → 翻译：已有中文直接 DP 对齐；缺失走 AI → MyMemory → Google 公共接口 → 离线关键词，真实译文缓存、关键词不缓存
  → 逐句切片：ffmpeg 并行切出 480p MP4（首尾留 70ms / 230ms 缓冲）
  → 长视频分段：超过 5 分钟按句边界切成 2–5 分钟片段（ffmpeg 流复制，写入 ingest_options["segments"]）
  → 词汇：分词 → 词形还原 → 去停用词 / 过于基础词 → 词典音标 / 释义 / 考纲标签
          → 词频表（Google 10k）与考纲权重打分 → 保证每等级至少 8 个候选 → 最多 36 词
  → 短语：490+ 人工整理高频短语（含词形与表层双匹配）+ 词典 50,000+ 短语搭配按文本频次补充 → 最多 12 个
  → 英文释义：并行查询韦氏学习者词典（缺词回退大学词典）补 en_def、补缺失音标
  → 短语用法：内置搭配模板优先；未收录短语在配置大模型后批量生成并缓存到 data/cache/usage_patterns.json
  → 发音：美音优先韦氏官方音频（短语 / 缺词回退有道）→ 英音有道 → 系统语音，缓存为 MP3（内容哈希命名）
  → 写入 SQLite，状态 ready，前端轮询自动展示
```

- **词汇分级**：每个词可同时带多个标签（如 `cet4 cet6 ky ielts`）。练习时 `cet4` 优先选四级独有词、`cet6` 优先六级核心词、`advanced` 优先不在四六级词表里的高阶词；某等级不足 6 个时自动用高分词补充并标记为拓展词。
- **翻译回退与离线关键词**：Google 翻译公共接口（`clients5.google.com/translate_a/t`）排在 MyMemory 之后，解决 MyMemory 每日额度用完后长视频后半段只能逐词直译的问题。最坏情况下写入的「离线关键词：update 更新 · map 映射 · …」只是关键词表、不是完整翻译：句子卡片会用金色小标签标注「离线关键词 · 非完整翻译」，不写入翻译缓存，并显示「重新翻译」按钮（`POST /videos/{id}/retranslate`）——等额度恢复或配置了大模型后可再试，成功后自动替换为正常译文。
- **缺词在线补齐**：词书未收录的词（如 `existential`、`sustainable`、`prescient`）在处理时按「词形还原候选优先」查询有道词典并写回 `data/dict/ecdict.sqlite`，之后再处理不再联网。可用 `YOUDO_LOOKUP_FALLBACK=false` 关闭。
- **近似音 / 近似形辨析**：`app/services/confusables.py` 读取 `resources/cmudict.dict`（CMU Pronouncing Dictionary，126,052 词条，BSD 风格许可）与离线词书：
  - 近似音（`sounds`）：① 完全同音——音素序列一致、拼写不同（whole / hole、site / sight / cite、weak / week），去除英美拼写变体并过滤冷僻短词；② 近音——只差一个音素，支持元音替换（want / won't、quiet / quite、ship / sheep、bad / bed、went / want）、常见易混辅音替换（R/L、W/V、S/TH、T/D 等）和长词增删一个音素；短词只接受元音最小对立，避免噪声；
  - 近似形（`forms`）：对词书内同首字母、长度相近的词计算 Damerau-Levenshtein 距离（长词最多差 3 个字母，如 **deliberate / delicate**；短词差 1 个字母或相邻换位，如 diary / dairy、quiet / quite、desert / dessert），自动排除派生 / 屈折变化（deliberately、dedicated 等）以及已出现在近似音里的重复词；
  - 常用标记（`common`）：按 Google 10k 词频、考试标签权重与人工校准估算相对常用度，对更常用的那一个标注「更常用」（如 weak → week、quiet → quite、deliberate → delicate、want → won't 反向标注）；
  - 一词多音（`heteronyms`）：人工校订约 40 组（present / record / object / lead / read / live / wind / close / tear / bow / wound / use / progress 等，含音标、词性、释义与例句）+ 音素重音差异自动检测；
  - 一词多义（`senses`）：来自离线词书的多词性释义（最多 4 条），过滤人名 / 地名类噪声义项；
  - 以上字段在 `word_to_dict` / `entry_to_dict` / 旅程词卡序列化时按词计算并缓存（`lru_cache`），不写入数据库；短语不做近似音/近似形辨析。
- **短语用法搭配**：`app/services/usage.py`：人工整理的常用短语模板（~190 条）+ 可选大模型批量生成（`usage.enrich_usage`，每批 12 个短语，失败自动跳过），结果缓存在 `data/cache/usage_patterns.json`，重复处理不重复请求。存量课程 / 单词本可运行 `scripts/enrich_usage.py` 回填。
- **快捷词卡（点击任意词语）**：`GET /words/quick?term=&type=&video_id=&context_en=&context_zh=` 返回音标、音频 URL、多义项、英文释义、例句与是否已在单词本；前端 `web/assets/js/word-card.js` 用全局事件委托处理所有 `[data-word-card]` 元素，`ui.js` 的 `highlightTerm` / `clickableEnglish` 会把英文文本逐词包成可点击按钮。`POST /wordbook` 支持按词条直接加入单词本（自动识别原形、短语、变形与缩写，幂等，可带来源课程与例句）；`serializers.entry_to_dict` 增加 `lemma_key`；`GET /words/detail` 与 `/words/quick` 均返回 `in_wordbook`。关联词音标由 `rich_word.attach_relation_ipa` 在返回前统一补齐（单词/短语都标），加入/删除后前端通过 `lingua:wordbook-added` 事件即时同步课程页的「已在单词本」状态与单词本列表。
- **不限量抽取与每轮词量**：`vocab.is_unlimited_advanced(tags)` 判定「专四 / 专八 / 托福 / GRE 独有」（`tem4/tem8/toefl/gre` 且不含 `cet4/cet6/ky`）；`extract_key_words` 先收全部这类候选，再用剩余词填满 `max_words`，因此这类词数量不封顶。`select_words_for_level(s)` 支持 `limit=None`（全部匹配词 + 全部语境词组）；`journey.normalize_round_limit` 把 `limit` 规范为 12 / 正整数 / `"all"`，存入 `progress["round_limit"]` 并作为复用进行中会话的匹配条件，`serialize_state` 返回 `round_limit`；弹窗词量选择保存在 `localStorage.lingua_round_limit`。
- **听力考试答案卡与错词循环**：`pages-journey.js` 的 `renderQuiz("listening")` 默认只显示「查看答案」按钮，点击后内联渲染 `listenAnswerHtml`（单词 + 音标 + 中文释义）并切换为「听出来了 / 没听对」。后端 `answer_listening` 用 `progress["listening_repeat"]` 记录每个错词还需连续听对的次数（`LISTENING_REPEAT_CYCLES = 2`）：没听对时重置为 2 并加入单词本、把词放回队尾；循环中每听对一次减 1 并继续排队，减到 0 才标记 `passed`；返回值包含 `correct / passed / requeued / repeat_remaining / repeat_cycles / auto_added_to_wordbook`。逐句精听句子载荷由共享的 `app/services/sentence_view.py` 构建（复用课程页的 `terms` + `annotations` + 短语双口音音频），前端由 `web/assets/js/sentence-view.js` 统一渲染原文高亮、译文高亮、短语工具与关键词 chips。
- **双口音音频可用性与并行预加载**：`audio.py` 新增 `data/cache/word_audio_index.json`（按词 + 口音记录文件或失败时间，失败 7 天内不重试）、`audio_info` / `serialize_audio`（返回 `audio_us_url/audio_uk_url` 与 `audio_us_avail/audio_uk_avail`，`ensure=True` 用于 `/words/quick`、`/words/detail` 即时生成）、`attach_confusable_audio`（给 sounds / forms / heteronyms 每个关联词补音频字段）。`word_audio_file` 优先用本地文件；在线源顺序 韦氏 → 有道 → DictionaryAPI.dev（`ENABLE_DICTIONARYAPI_AUDIO`）→ 本机 `say`（修复了 ffmpeg 临时文件无 `.mp3` 扩展导致 say 永远失败、以及有道部分英音返回 WAV 被误判为无效的两个问题）。`services/audio_prewarm.py` 在 `ingest` 抽词后调度目标词 / 短语 / 近似词 / 扩展页关联词（`detail_prewarm` 生成后回调），`wait_pending(25s)` 后课程即 ready；`scripts/prewarm_audio.py` 与 `scripts/backfill_unlimited_words.py` 负责存量回填。`serializers.word_to_dict`、`entry_to_dict`、`journey._word_payload`、`videos.py` 的句子短语标注都附带音频可用性；前端 `ui.js` 的 `accentInfo` / `speakerBtn` / `audioButtons` / `pronButtons` 统一渲染 US+UK 两个喇叭，`is-off` 为灰化禁用 + `volumeOff` 斜杠图标，`markAccentOff` 处理播放失败即时降级。
- **句子标注与语境词组**：`app/services/collocations.py` 离线完成两件事：① 抽取——对每个句子按「形容词 / 名词连续片段」匹配围绕重点词的 2–5 词词组，并用离线词书多义项组合与句子中文翻译做对齐（如 computational cognitive scientist ↔ 计算认知科学家），只有中文能对齐的词组才在解析时（`ingest`）或回填脚本 `scripts/backfill_collocations.py` 写入 `video_words`（`item_type=phrase`、`reason=语境词组…`、`contexts` 带句子序号与中英片段偏移）；② 标注——`GET /videos/{id}` 为每句附加 `annotations`：`phrases`（英文与中文起止偏移、短语音标、中文对应、是否在单词本）与 `hard_words`（重点词起止偏移 + 内联音标，没有音标的不标）。精听 / 听写选词（`vocab.select_words_for_level(s)`）把这批语境词组纳入候选，每个会话最多 2 个并占用原词数上限。
- **扩展内容并发预生成**：`app/services/detail_prewarm.py` 在 `ingest` 抽完词汇后立刻把词 / 短语投递到 4 线程后台池并发生成扩展页内容；生成结果落到 SQLite `word_details` 表（`models.WordDetail`，按 `word:term` / `phrase:term` 唯一，含来源、模型、版本、完整 JSON），`rich_word.get_detail` / `peek_cached` 先查库再查 JSON 缓存，`save_detail_to_db` 在每次生成 / 回填时 upsert；服务启动时 `migrate_json_cache_to_db` 把旧 JSON 缓存迁入库。因此同一词条跨课程只生成一次。
- **单词 / 短语扩展页**：`app/services/rich_word.py` + `GET /words/detail`：服务端先汇总离线词书释义、韦氏英文释义、视频原句与短语用法模板，再（配置 AI 时）调用模型按统一 JSON 结构生成多义项、语体 / 语气 / 潜台词、日常用法、词组搭配、例句、同根词 / 派生词、近反义词（含常用标记）与词源记忆；结果清洗校验后同时写入 SQLite `word_details` 表与 `data/cache/word_details.json`（按 `word:term` / `phrase:term` 缓存，读取时数据库优先，重复打开瞬时返回；`?refresh=1` 重新生成）。AI 不可用时返回离线兜底内容并标注来源。前端 `web/assets/js/word-detail.js` 用大弹窗展示（例句 17.5px + 荧光高亮目标词）。
- **AI 模型与管理端**：`app/services/ai.py` 统一封装 OpenAI 兼容 `/chat/completions`（自动带 `enable_thinking: false` 关闭 Qwen 思考过程，400/422 时逐级降级字段）；`app/services/ai_settings.py` 提供配置读取、保存、模型列表（`GET /models` 实时缓存到 `data/cache/ai_models.json`，失败回退内置列表）与连接测试。运行期配置保存到 `data/ai_config.json`（权限 600），`get_settings()` 启动时叠加到 `.env` 之上，管理端保存时直接更新内存中的 Settings，因此所有服务无需重启即可切换模型。当前默认 `qwen3.8-flash`（Token Plan Base URL），字幕翻译 / 复述点评 / 短语用法 / 扩展页四处共用。
- **差集等级（互不重叠）**：`resources/k12_wordlists.json` 保存初中（zk，1,985 词）与高中（gk，3,740 词）词表；`scripts/reclassify_exam_levels.py` 把 `data/dict/ecdict.sqlite` 中每个词的标签按 `zk < gk < cet4 < cet6 < tem4 < tem8 < ky < toefl < ielts < gre` 归并为**唯一的最低等级**，然后调用 `scripts/retag_vocab.py` 重标 `video_words` / `wordbook_entries` / `data/seed/lessons.json`。`lexicon.lowest_exam_tag()` 统一计算最低等级，`Lexicon.exam_tags()` 只返回这一个标签，`level_of()` 返回 `zk/gk/cet4/cet6/tem4/tem8/advanced/extended`；`vocab.matches_level()` 中 7 个等级互不重叠（「进阶」只匹配 `ky/toefl/ielts/gre`，不再包含专四专八），`is_unlimited_advanced()` 对 `tem4/tem8/toefl/gre` 最低等级词不限量。`journey.LEVELS` 为 7 个类别（初中、高中在最前），`select_words_for_levels(words, levels)` 合并所选互斥类别按优先级排序，匹配词不足 6 个时用高分词补充为拓展词；会话的 `levels` 列表存入 `journey_sessions.levels`，`level` 保留第一个类别兼容旧接口。重建词典时 `scripts/build_dictionary.py` 也会合并初中/高中词表并归并为单一最低标签。
- **按等级分批预下载音频**：`scripts/preload_missing_audio.py` 先扫描全词库缺失音频的词，按 初中 → 高中 → 四级 → 六级 → 专四 → 专八 → 进阶（考研/托福/雅思/GRE 合并）→ 未分级 逐批用 24 线程并发补齐每词缺失的 US/UK 音频；批量模式使用 `word_audio_source="youdao"`（跳过韦氏 API，避免 17k 次查询超限），有道在并发下偶发断线会自动重试 3 次，仍失败再走 DictionaryAPI.dev 与本机 `say`。进度写入 `data/reports/audio_preload_status.json`（含每级 total/done/ok/partial/failed、当前等级、pid、起止时间、前后覆盖对比），失败/只缺一口音的清单写入 `data/reports/audio_preload_failed.json`；`audio.py` 的索引写入做了节流（1.2 秒）并提供 `flush_index()`，避免每词重写整个索引文件。`POST /api/v1/audio/preload/start` 用独立会话进程启动脚本，`GET /api/v1/audio/preload/status` 通过 pid 存活检查把异常退出的任务标为 stopped；管理端面板每 2 秒轮询进度，完成后自动刷新覆盖统计，支持「开始 / 继续预下载」按钮。
- **本地语音覆盖统计**：`app/services/audio_coverage.py` 用 `os.listdir` 列出本地 `data/media/audio/words` 文件，按 `audio_filename(word, us|uk)` 哈希判断全部 19,235 个词典单词的 US/UK 文件是否存在，返回 `summary`（total_words / complete / missing_uk / missing_us / missing_both / audio_files）、按等级的 `by_level` 与（可选）单词列表；`GET /api/v1/audio/coverage?list=missing_uk|missing_us|missing_both|complete` 供管理端面板展示与搜索，`scripts/audio_report.py` 生成 JSON + CSV 报告到 `data/reports/`。
- **跳过与自动单词本**：`POST /journey/{sid}/skip {stage: listening|recognition|video|summary}` 可跳过整阶段（未通过词标记为 `skipped`，不虚增通过数；跳过复述直接完成并发铜牌）；听力 / 背诵答错时在 `answer_*` 内自动调用 `wordbook_service.add_words_to_wordbook`（幂等），返回 `auto_added_to_wordbook`。
- **分段精听**：`app/services/segments.py`：`compute_segments` 用 `k = ceil(总时长 / 5min)` 等分并吸附到句首边界，保证每段 2–5 分钟且句子不跨段重复；开始旅程可传 `segment`，会话把分段写入 `progress["segment"]`，逐句步骤、句子总数、播放地址（分段 MP4）与候选词汇都限定在该段。
- **韦氏词典（Merriam-Webster）**：在 `.env` 配置 `MW_LEARNERS_KEY`（主）与 `MW_COLLEGIATE_KEY`（备）后自动启用，相关开关见 `WORD_AUDIO_SOURCE=auto|mw|youdao|none`。处理视频时为每个词 / 短语写入 1–3 条浅显英文释义（`en_def`，卡片与揭示页与中文释义一起展示；多词短语要求词条 id 精确一致，避免把 `wipe out` 错配成名词 `wipeout`）；美音优先下载官方 MP3 覆盖缓存；英音仍走有道。查词结果（含未命中）缓存在 `data/cache/mw/`，24 小时内不重复请求；未配置 Key 时自动跳过，行为与之前一致。旧数据库升级时会自动 `ALTER TABLE` 补 `en_def` 列。
- **后台任务与断点恢复**：轻量 `ThreadPoolExecutor` 队列（`SYNC_JOBS=true` 时同步执行，便于测试）。任务跑在服务进程内，**重启服务会中断正在进行的视频处理 / 批量任务**，因此 `app/services/recovery.py` 会在启动时自动恢复：把 `queued/processing` 的批量任务重新入队（未完成条目复用原来的 Video 行继续处理，不产生重复视频，计数按条目状态重算），并把不属于活跃批量任务的卡住视频（上传 / 单条链接导入）重新排队。批量写入 `job.items` 时使用字典副本，避免 SQLAlchemy JSON 列原地修改不落库的问题。生产环境建议换成独立 worker（Celery / RQ / Arq）+ PostgreSQL + 对象存储（并配任务超时与重试）。

## 5. 单词语音库上哪里找？

| 来源 | 类型 | 许可 / 注意 | 适用阶段 |
| --- | --- | --- | --- |
| **Merriam-Webster Learner's Dictionary API**（本项目主来源，配置 Key 后启用）`dictionaryapi.com` | 官方真人美音 + IPA + 学习者英文释义；美音覆盖率高，短语多无音频 | 免费申请 Key，有调用限额，需保留出处署名；正式产品友好 | 正式产品 |
| **有道词典发音接口**（备用；未配 Key 时的默认）`dict.youdao.com/dictvoice?audio=word&type=2/1` | 真人美音 / 英音，短语覆盖好，可直接按词拉取 | 公开页面接口，非正式商用授权；适合原型与本地学习 | 原型 / Demo、英音来源 |
| Free Dictionary API + Wikimedia Commons | 开放词典音频（英 / 美 / 澳），部分词缺失 | 音频多为 CC BY-SA，需署名与共享 | 备用来源 |
| CMU Pronouncing Dictionary / CMU ARCTIC | 开源音素库 / 语音库 | 开源许可（BSD 风格）；只有音素，需配 TTS | 自建 / 发音评分基线 |
| 讯飞开放平台 / 有道智云 / Azure Speech / Amazon Polly | 商用 TTS，可批量预生成 | 按量计费、授权清晰、可商用 | 上线推荐 |
| Forvo / Cambridge / Oxford 词典音频 | 真人多口音 / 权威发音 | 版权限制严格，不可批量抓取 | 需单独授权 |

本项目的做法：**美音优先韦氏学习者词典官方音频 → 短语 / 缺词回退有道 MP3（US `type=2` / UK `type=1`，自动把 WAV 转 MP3）→ DictionaryAPI.dev（`-us.mp3` / `-uk.mp3`）→ 按 `sha1(accent+word)` 缓存到 `data/media/audio/words/` → 仍失败时用 macOS `say`（Samantha / Daniel）转 MP3 兜底**；每个词每个口音的成功/失败结果记在 `data/cache/word_audio_index.json`（缺失的口音不反复重试），前端对缺失口音显示灰色禁用的划掉喇叭，不再用浏览器语音伪装。Key 只保存在本地 `.env`（已被 `.gitignore` 忽略）；换 Key 或想整体刷新已有课程时运行 `.venv/bin/python scripts/enrich_merriam.py`（加 `--no-audio` 只刷新释义）。上线前建议替换为已授权的商用 TTS，批量预生成后放对象存储 + CDN。

词典与数据来源同样在 `#/sources` 页与代码注释中说明：内置词书由 CET4 / CET6 / 专四（核心 + 真题高频）/ 专八（核心 + 真题高频）/ 考研 / 雅思 / 托福 / GRE 共 10 本合并并补充常用词为 19,235 词 / 50,944 短语（仅本地学习原型）；词频表来自 Google 10k；演示视频与字幕为 TED 节选（CC BY-NC-ND，仅本地演示，对外服务需替换或取得授权）。

## 6. API 一览（`/api/v1`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` · `/stats` · `/meta` | 健康检查、首页统计、引擎状态与发音来源指南 |
| GET | `/videos` · `/videos/{id}` | 视频列表、详情（句子含 `annotations.phrases` 语境词组英中偏移与音标、`annotations.hard_words` 重点词内联音标；词与短语含 `confusables` / `usage_pattern`；当前 / 最近旅程、长视频 `segments` 分段列表） |
| POST | `/videos/upload` | multipart：`file`、`subtitle_mode=bilingual|en|none`、`title`、`subtitles_bilingual` / `subtitles_en` / `subtitles_zh` |
| POST | `/videos/from-url` | `{url, title?}`，仅 B 站 / YouTube，202 异步 |
| POST | `/videos/{id}/retry` · `/videos/{id}/retranslate` · DELETE `/videos/{id}` | 重试生成、重新翻译只有离线关键词的句子、删除课程及媒体 |
| POST | `/videos/{id}/journey` | `{levels?: [zk|gk|cet4|cet6|tem4|tem8|advanced…], level?, segment?, restart?, limit?}`（`levels` 可多选，各类别互不重叠；`level` 兼容旧调用；`segment` 为分段序号；`limit` 为本轮词量：数字或 `"all"`=全部单词，默认 12） |
| POST | `/videos/{id}/wordbook` | `{word_ids: []}` 批量 / 单个加入单词本（幂等） |
| GET | `/journey/{sid}` · `/journey/active?video_id=` | 读取会话完整状态 |
| POST | `/journey/{sid}/listening/answer` | `{word_id, passed}`；失败自动移到队尾、自动加入单词本并返回 `revealed_word` 与 `auto_added_to_wordbook` |
| POST | `/journey/{sid}/recognition/answer` | 同上，单词背诵阶段 |
| POST | `/journey/{sid}/video/step` | `{step: blind_1x|blind_075x|sentence|full_1x, skipped?, sentence_index?, skip_remaining?}` |
| POST | `/journey/{sid}/summary` | `{text, used_voice?, transcript?}`，评分并颁发奖章 |
| POST | `/journey/{sid}/skip` | `{stage: listening|recognition|video|summary}`，跳过整个阶段；跳过复述直接完成（`summary.skipped=true`） |
| GET | `/wordbook` · PATCH/DELETE `/wordbook/{id}` | 列表 / 统计 / 搜索 / 状态更新 / 移出 |
| POST | `/wordbook/{id}/recordings` · DELETE `/wordbook/recordings/{rid}` | 上传 / 删除发音录音（webm / mp4 / wav / ogg / mp3，≤15 MB） |
| POST | `/speech/transcribe` | 上传录音（≤25 MB），本地 Whisper 转写英文 |
| GET | `/audio/coverage?list=missing_uk|missing_us|missing_both|complete` | 全部 19,235 个单词的本地 US/UK 语音覆盖统计；带 `list` 时返回对应单词列表 |
| GET | `/audio/preload/status` | 按等级分批预下载的实时进度（`data/reports/audio_preload_status.json`；进程不在时自动标记 stopped） |
| POST | `/audio/preload/start` | 启动 / 继续后台预下载缺失语音（独立进程 `scripts/preload_missing_audio.py`，可选 `{levels?, workers?}`） |
| GET | `/audio/word?text=&accent=us|uk` | 按需获取 / 生成单词语音（缓存） |
| GET | `/words/quick?term=&type=word|phrase&video_id=&context_en=&context_zh=` | 快捷词卡：音标、发音 URL、`audio_us_avail/audio_uk_avail`、释义、例句、是否已在单词本（不触发 AI，毫秒级） |
| POST | `/wordbook` | 按词条直接加入单词本（任意点击的词 / 短语 / 变形 / 缩写；幂等；返回 `added/existing/entry`） |
| GET | `/words/detail?term=&type=word|phrase&video_id=&refresh=` | 单词 / 短语扩展页数据（释义、语气场景、日常用法、搭配、例句、派生词、近反义词、词源；AI 生成 + 本地缓存，离线兜底） |
| GET/PUT | `/system/ai/config` | 读取 / 保存管理端 AI 配置（Base URL、Key、模型、启停；立即生效） |
| GET | `/system/ai/models?refresh=1` | 实时拉取上游 `/models` 对话模型列表（带缓存与内置回退） |
| POST | `/system/ai/test` | 用当前或传入参数发一条极小请求测试连接，返回延迟与回复 |
| POST/GET | `/batch/jobs` · `/batch/jobs/{id}` | 批量生成任务（最多 10 条链接），逐条状态与结果 |

## 7. 目录结构

```
lingua-video/
├── app/
│   ├── main.py                 # FastAPI 应用、静态托管、lifespan（初始化 + 种子）
│   ├── config.py / db.py / models.py / schemas.py
│   ├── routers/                # system（含 AI 管理端接口）, videos, journey, wordbook, words（扩展页）, audio, batch
│   └── services/
│       ├── ingest.py           # 主流水线（上传 / 链接 → 字幕 → 翻译 → 切片 → 词汇 → 发音）
│       ├── subtitles.py        # SRT/VTT 解析、双语句级 DP 对齐、逐句合并
│       ├── translator.py       # AI → MyMemory → 离线直译 + 缓存
│       ├── lexicon.py          # 离线词典、词形还原、词频、短语查询、在线补齐
│       ├── vocab.py / phrases.py # 重点词与短语打分、按等级选词
│       ├── audio.py / asr.py / media.py / youdao.py / merriam.py  # merriam.py：韦氏 API（音频 / IPA / 英文释义，带缓存）
│       ├── confusables.py      # 近似音 / 近似形 / 一词多音 / 一词多义（CMU 发音词典 + 词书 + 人工校订表）
│       ├── ai.py / ai_settings.py # OpenAI 兼容调用封装、管理端模型配置 / 列表 / 测试
│       ├── rich_word.py        # 单词 / 短语扩展页（离线兜底 + AI JSON 生成 + 缓存）
│       ├── usage.py            # 短语用法搭配（内置模板 + 大模型批量生成 + 本地缓存）
│       ├── segments.py         # 长视频 2–5 分钟分段计算与流复制切片
│       ├── journey.py          # 五步旅程状态机（多类别选词 / 分段 / 整阶段跳过 / 自动单词本）、复述评分、奖章
│       ├── wordbook_service.py / batch_service.py / serializers.py / seed.py / runner.py / recovery.py  # 启动时恢复被中断的批量任务与视频
├── web/                        # index.html + assets/styles.css + assets/js/*.js（含 pages-admin.js / word-detail.js / word-card.js）
├── scripts/
│   ├── build_dictionary.py     # 由词书 zip + 离线补充词表构建 SQLite 词典
│   ├── build_seed.py           # 从本地 TED 语料生成 3 节演示课（剪辑 / 切片 / 词汇 / 释义 / 发音 / manifest）
│   ├── enrich_merriam.py       # 为已有课程 / 单词本回填韦氏英文释义并刷新美音（--no-audio 只刷释义）
│   ├── enrich_usage.py         # 为已有课程 / 单词本 / 种子清单回填短语用法搭配（配置 AI 后可为未收录短语生成）
│   ├── build_segments.py       # 为已存在的 >5 分钟视频补算 2–5 分钟分段并切出分段 MP4
│   ├── retag_vocab.py          # 重建词典后刷新已有课程 / 单词本 / 种子清单的考纲标签（不动物 ID 与会话）
│   └── fetch_asr_model.sh      # 从 ModelScope 下载 Whisper base.en
├── resources/
│   ├── wordbooks/*.zip         # CET4 / CET6 / 考研 / 雅思 原始词书
│   ├── freq_rank_10k.txt       # 英语词频表
│   ├── cmudict.dict            # CMU Pronouncing Dictionary（同音 / 多音检测，约 3.6 MB，BSD 风格许可）
│   ├── dictionary_extra.json   # 离线补充词条（约 53 个）
│   └── k12_wordlists.json      # 初中(zk) / 高中(gk) 词表（差集等级用）
├── data/
│   ├── cache/mw/               # 韦氏 API 响应缓存（按 learners / collegiate 分目录，含未命中）
│   ├── cache/usage_patterns.json # 大模型生成的短语用法缓存（可选）
│   ├── cache/word_audio_index.json # 每个词 US / UK 音频生成结果（可用性索引）
│   ├── cache/word_details.json  # 单词 / 短语扩展页缓存（AI 生成 + 离线兜底）
│   ├── cache/ai_models.json     # 上游 /models 模型列表缓存
│   ├── ai_config.json           # 管理端保存的 AI 配置（权限 600，密钥不返回前端）
│   ├── dict/ecdict.sqlite      # 离线词典（19,235 词 + 50,944 短语 + 词频；四六级/专四专八/考研/雅思/托福/GRE）
│   ├── seed/lessons.json       # 3 节演示课清单
│   ├── lingua_video.db         # SQLite 主库（含 word_details 扩展页表）
│   ├── media/seed/…            # 演示课视频、封面、逐句切片
│   ├── media/audio/words/…     # 已缓存的单词 / 短语 US、UK 发音
│   └── models/faster-whisper-base.en/
├── tests/                      # pytest：字幕对齐/偏移裁剪、词汇、7 个互斥等级（差集/初中/高中）、多类别/跳过/自动单词本、听力考试错词循环、逐句精听翻译与关键词数据、不限量抽取、每轮词量、本地语音覆盖与预下载状态、双口音可用性与预加载、近似音/近似形辨析、扩展页、AI 管理端、用法、分段、韦氏集成、翻译回退、AI 点评、断点恢复、语境词组与句子标注、扩展页入库、API 全流程（116 项）
├── docs/screenshots/           # README 截图
├── requirements.txt · pyproject.toml · .env.example · start.sh · README.md
└── .venv/                      # 已安装依赖
```

## 8. 验证情况与已知边界

**已实际验证**

- `pytest`：116 项全部通过。其中 `tests/test_listening_and_sentence_step.py` 10 项与 `test_subtitles_vocab.py` 的 ASS 测试覆盖：听力考试「没听对」默认加入单词本 + `repeat_remaining=2` + 连续听对两次才通过、首听正确立即通过、逐句精听句子载荷包含 `text_zh` / `terms` / `annotations`、上传字幕偏移 `subtitle_offset_ms` 与 `subtitle_sync` 元数据、`/meta` 暴露 2048 MB 上传上限、中英字幕恒定偏移与 fps 缩放的仿射变换估计、中文整体偏移 5 秒后的逐句对齐、超时长 / 负时间戳字幕裁剪。`tests/test_exclusive_levels_and_coverage.py` 6 项覆盖差集等级、本地语音覆盖统计与预下载状态；并更新了原有测试对差集标签与新听力循环的预期。
- 真实模型实测（2026-12-16）：Token Plan 密钥修正后 `qwen3.8-flash` 可正常调用；管理端「测试连接」约 1 秒返回 OK；真实生成 anxiety / deliberate / what's wrong with you / used to 的扩展页（每次约 9–12 秒，返回完整 JSON：语气场景、搭配、派生词、常用近反义词、词源），第二次读取缓存 <0.05 秒；管理端切换 qwen3.6-flash → 保存 → 切回 qwen3.8-flash 均即时生效且持久化。
- 真实流水线：上传「视频 + 英文字幕」→ MyMemory 得到逐句中文翻译 → 3 段切片 → 20 个重点词、4 个短语；上传「无字幕视频」→ 本地 Whisper 完整转写 → 翻译 → 词汇 → 切片。
- 浏览器端（无头 Chrome）实测（差集等级 + 语音覆盖）：`v_demo_ai_risks` 开始弹窗显示 7 张卡片：初中 12 / 高中 14 / 四级 6 / 六级 4 / 专四 1 / 专八 2 / 进阶 0（合计 39，与合并后的单词数一致），预览标题旁直接显示「各类别互不重叠：初中 12 + 高中 14 + 进阶 0 = 26 个」，词汇面板筛选按钮为 全部 50 / 初中 12 / 高中 14 / 四级 6 / 六级 4 / 专四 1 / 专八 2 / 进阶 0 / 短语 11（相加 = 50）；切到「高中」筛选显示 14 个词。管理端「本地语音覆盖 · 全部 19235 个单词」预下载前面板显示 齐全 2236 / 缺英音 0 / 缺美音 0 / 都缺 16999 / 本地音频文件 5066，点「都缺 16999」可列出并搜索缺失单词；点击预下载后进度面板每 2 秒刷新（运行中显示总进度、当前等级与各级进度条，完成后自动刷新覆盖统计）；全部补齐后最终扫描：**齐全 19235 / 缺英音 0 / 缺美音 0 / 都缺 0 / 本地音频文件 39064**，预下载区显示「已完成」（续跑批次 10555/10555，52 个只缺一口音的词经自动重试全部补齐），课程页 50 行词汇 100 个喇叭全部可用、无灰化；无控制台错误。
- 浏览器端（无头 Chrome，2026-12-17 回归）：隔离数据目录 + 演示课实测新流程——听力考试初始仅有「查看答案」，点击后显示简洁答案卡（单词 / 音标 / 中文释义）且出现「听出来了 / 没听对」；选「没听对」后弹出提示「已默认加入单词本 · 本轮再循环出现 2 次」，单词本自动新增该词，队列仍为 4 词、该词 `repeat_remaining=2`；下一词查看答案后选「听出来了」正常切题。逐句精听实测：无「重听本句 / 跳过本句」按钮，仅有 0.75× / 1.0× 倍速按钮与始终可点的「下一句」；点击「显示原文与翻译」后出现与课程页一致的句子卡片（英文含 4 个难词内联音标、中文翻译完整、4 个关键词 chips、重听小喇叭），点击句中单词弹出快捷词卡；切换 0.75× 后 `audio.playbackRate=0.75`，句中喇叭可重新播放，播放过程中点「下一句」可正常切到第 2 句并再次显示翻译；上传页显示「单个不超过 2048 MB」与字幕偏移折叠项；全程无运行时异常。此前已实测：双喇叭全界面成对、缺失口音灰化划掉、弹窗本轮词量 5 选项、快捷卡与扩展页、管理端模型切换等。
- 浏览器端（无头 Chrome）实测（句子标注与播放控制）：`v_demo_language` 第 4 句蓝色标注 computational cognitive scientist 并带内联短语音标 `/kˌɑmpjuːtˈeɪʃʌnʌl kˈɑɡnɪtɪv sˈaɪʌntɪst/`，译文「计算认知科学家」黄色高亮，短语旁有重听与加入单词本两个按钮；逐句列表 18 个重点词带内联音标（如 vibrations `/vaɪˈbreɪʃn/`）；「跟随字幕 / 跟随视频」切换并记住选择（localStorage）；中英 / 仅英文 / 仅中文 / 关闭四种模式切换后句子卡片的英文、中文、重点词 chips 与关闭占位同步变化；点短语「+」后加入单词本并变为 ✓（同时写入词库、精听候选出现该短语）；近似形芯片 delicate 点「+」直接加入单词本且列表重绘后仍保持 ✓；无控制台错误。
- 浏览器端（无头 Chrome）实测（点词交互）：近似音/近似形 chips 均有音标+喇叭按钮+点词弹快捷词卡；点击句子里的单词「So」弹出词卡并带原句例句；点击 risk 加入单词本后课程行即时变为「已在单词本」；扩展页 10 个派生/近反义词全部带音标与发音按钮（短语音标自动拼接）、点派生词直接弹快捷词卡；单词本标题可点；无控制台错误。此前还实测：首页、上传表单校验 → 上传 → 进度 → 自动进入课程；等级选择弹窗；听力考试 / 失败重排 / 过渡页 / 辨认 / 跳过 0.75× / 逐句 0.75×+1.0× / 全片 / 复述提交 / 金牌奖章全流程；课程页词汇多选加入单词本、切片播放；管理端模型切换 / 测试连接 / 保存生效；课程页 deliberate 展示「近似形 · delicate 更常用」并打开扩展页（释义、语气与使用场景、日常用法、搭配、例句高亮、派生词、近反义词、词源）；单词本、批量页、词库页均无控制台错误。
- 外部网络：当前机器可直接用 yt-dlp 解析 B 站链接；YouTube 因当前网络 SSL 被中断不可达，服务会返回明确错误并建议检查网络 / 代理或改用本地上传（配置 `YT_DLP_PROXY` 或换到可访问 YouTube 的环境即可）。
- **未在无头浏览器中完成**：真实麦克风录音（无头环境没有音频设备，`getUserMedia` 超时）。前端录音逻辑已加 12 秒超时与错误提示，后端录音上传 / 回放 / 删除、`speech/transcribe` 转写接口均已通过测试；建议在真实浏览器里点一次「录发音」和「语音复述」确认权限授权体验。

**边界与生产化建议**

- **AI 大模型（已启用，可在管理端切换）**：默认接入阿里云 Token Plan 的 `qwen3.8-flash`（Base URL `https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`），可在左侧「管理端」实时选模型 / 改 Base URL、Key / 启停 / 测试；也兼容任意 OpenAI 兼容服务（DeepSeek、百炼千问、本地 Ollama 等）。当前接入五处：① 字幕翻译（失败或未配置时回退 MyMemory → Google 公共接口 → 离线关键词）；② 英文复述点评（0–100 分、评级与中文点评，失败回退启发式）；③ 未收录短语的用法搭配批量生成；④ 单词 / 短语扩展页（语气场景、日常用法、搭配、派生词、近反义词、词源）；⑤ 本地 Whisper 不可用时的云端语音转写（`/audio/transcriptions`，需模型支持音频）。调用时默认带 `enable_thinking: false` 关闭 Qwen 思考内容，避免额外延迟与 token 消耗。密钥只保存在本地 `.env` 或 `data/ai_config.json`（权限 600），接口只返回掩码。
- **Token Plan 实测（2026-12-16）**：`/models` 返回 qwen3.8-flash / qwen3.8-max / qwen3.7-plus / qwen3.7-max / qwen3.6-flash / qwen4-max / deepseek-v4.1-flash / deepseek-v4-pro / glm-5.4 等 16 个对话模型（另有图像 / 视频 / 语音模型被管理端列表过滤）；`qwen3.8-flash` 测试连接约 1 秒，扩展页生成约 9–12 秒，内容质量与 JSON 稳定性已实测。`auto` 与重型模型未逐一压测，可自行在管理端切换比较。
- 翻译在未配置 AI 时依次使用 MyMemory 公共接口与 Google 翻译公共接口（clients5）；两者都不可用时降级为「离线关键词」，不冒充完整译文，可在课程页点「重新翻译」。
- 未配置大模型时，复述评分为启发式（关键概念覆盖 55% + 长度 25% + 英文表达质量 20%）；两种情况都不是标准化考试评分。
- 短语用法搭配由内置模板（约 190 条）优先覆盖；未收录短语在启用 AI 时自动生成并缓存，暂停 AI 时该行隐藏。
- 近似音 / 近似形辨析依赖 CMU 词典与词书：只对离线词书收录的词生效（CMU 有发音才能算近似音）；人名、极冷僻词、粗俗词与短语不展示；常见度标记是基于词频表 + 考试词表权重的估算，不是严格语料库排名。
- 扩展页的 AI 生成首次约 9–12 秒（输出约 1,200 字），之后读本地缓存；AI 不可用时自动展示离线词库兜底并在页面标注。扩展内容由模型生成，用于学习参考，正式产品建议接入授权词典内容并由编辑抽检。
- 盲听画面遮挡**默认关闭**（保留画面）；视频右下角有高亮药丸按钮「遮挡画面（盲听）」，点击后以近乎不透明的模糊层覆盖整个播放器画面、只留声音（B 站部分视频把英文字幕烧录在画面中央，底部小遮罩挡不住，所以开启时是整画面遮挡）；开启后按钮变为「显示画面」，点击恢复。选择保存在 `lingua_mask_on`。
- ASR 模型为 `base.en`（本地 CPU int8）；长视频听写耗时随音频时长增加，可调大 `ASR_MODEL_SIZE` 或替换云端 ASR。
- 批量任务 / URL 导入依赖服务器网络访问视频站点及 ffmpeg；失败条目会保留记录与原因，可单独重试。
- 演示课为本地学习用途的 TED 节选；词书来自公开整理数据，正式发布前请按 `#/sources` 页「上线前替换清单」替换为授权词典、授权 TTS 与自有 / 公版内容。

## 9. 重建数据（可选）

```bash
# 1) 重建离线词典（离线可完成；不会联网），再刷新已有数据上的考纲标签
.venv/bin/python scripts/build_dictionary.py
.venv/bin/python scripts/retag_vocab.py

# 2) 重新生成 3 节 TED 演示课（需存在 ../lingua-p1-backend/resources/local_corpus/12_ted_transcripts；会联网拉取缺词与发音）
.venv/bin/python scripts/build_seed.py

# 3) 回填短语用法搭配（内置模板 + 可选大模型）与长视频 2–5 分钟分段
.venv/bin/python scripts/enrich_usage.py
.venv/bin/python scripts/build_segments.py

# 4) 重置为干净的演示状态（停止服务后执行）
rm -f data/lingua_video.db data/lingua_video.db-wal data/lingua_video.db-shm
rm -rf data/media/videos data/media/uploads data/media/recordings
# 重新启动后自动载入 3 节演示课与 6 个示例单词本条目
```
