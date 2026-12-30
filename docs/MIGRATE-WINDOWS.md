# 迁移到 Windows 服务器（Docker 运行时镜像 + 外挂工程目录）

整个应用只有一个 Docker 容器 `lingua-video`。镜像只包含运行环境，项目代码与全部数据以「外挂目录」形式挂载进容器 `/app`。

## 一、需要复制到 Windows 的内容（只有两样）

| 文件 / 目录 | 说明 |
|---|---|
| `lingua-video-runtime-amd64.tar.gz` | 运行时镜像（`linux/amd64`）：Python 3.12 + ffmpeg + espeak-ng + faster-whisper 等全部依赖，压缩包约 360 MB（`docker load` 后约 1.5 GB） |
| `lingua-video-project-20261217.tar.gz` | 外挂工程目录（约 3.4 GB）：代码 + `data/` 全部数据 + `.env` |

外挂工程目录解压后就是日常使用的项目文件夹（Windows 建议 `C:\lingua-video`）：

```
C:\lingua-video\
├── app\ web\ scripts\ resources\   # 后端、前端、脚本、词表等
├── data\
│   ├── lingua_video.db             # SQLite（用户、课程、单词本、精听记录…）
│   ├── dict\ecdict.sqlite          # 离线词典
│   ├── models\faster-whisper-base.en\  # CPU 语音识别模型
│   ├── media\audio\words\          # 本地 US/UK 发音库
│   ├── media\seed\                 # 3 节演示课切片
│   ├── media\videos\               # 已上传 / 生成的课程视频
│   ├── media\uploads\ recordings\  # 上传原片、录音
│   ├── cache\                      # 音频索引、韦氏缓存、扩展缓存等
│   └── ai_config.json              # 管理端 AI 配置
├── .env                            # AI / 韦氏 / 管理员 / 微信登录等密钥
├── docker-compose.yml              # 外挂 ./ -> /app，端口 8010，健康检查
├── requirements-runtime.txt        # 构建镜像用的依赖清单
└── Dockerfile
```

> `.env` 含密钥（AI、韦氏等），通过 U 盘或内网传输，不要放到公开网盘。
> **不需要**复制：`.venv`、`__pycache__`、`.pytest_cache`、`backups/`、`data/logs/`。
> 这些东西已包含在外挂目录里，**不需要**再进镜像：代码、词典、模型、发音库、视频、数据库。

## 二、镜像里有什么（换了机器可以重复用）

- 基础系统 `python:3.12-slim`
- `ffmpeg` / `ffprobe`（转码、逐句切片）、`libgomp1`（faster-whisper CPU）、`espeak-ng`（离线发音兜底）、`curl`（健康检查）、`tzdata`
- `requirements-runtime.txt`：FastAPI、Uvicorn、SQLAlchemy、pydantic-settings、httpx、yt-dlp、opencc、faster-whisper 等

镜像**不含**任何代码、数据、密钥。升级依赖时重新构建镜像即可；日常改代码 / 换数据只需要改外挂目录。

## 三、Windows 前置条件

1. Windows 10 64 位（21H2 及以上）或 Windows 11，已开启虚拟化（任务管理器 → 性能 → CPU → 虚拟化：已启用）。
2. 安装 **Docker Desktop for Windows**（使用 WSL2 后端）：https://www.docker.com/products/docker-desktop/
   - 安装后启动一次 Docker Desktop，等左下角显示 Engine running。
   - 安装/首次启动若提示重启或安装 WSL，请按提示完成。
3. PowerShell 中确认：`docker version` 和 `docker compose version` 都能输出版本号。

## 四、启动步骤（PowerShell）

```powershell
# 1. 加载运行时镜像（只需做一次）
docker load -i D:\tools\lingua-video-runtime-amd64.tar.gz
# 输出：Loaded image: lingua-video:runtime

# 2. 解压工程目录到 C:\lingua-video
mkdir C:\lingua-video -Force
tar -xzf D:\tools\lingua-video-project-20261217.tar.gz -C C:\lingua-video

# 3. 启动（镜像已加载，不会联网构建）
cd C:\lingua-video
docker compose up -d

# 4. 验证
docker compose ps
curl.exe http://127.0.0.1:8010/api/v1/health
# {"status":"ok","app":"LINGUA 精听工坊",...}
```

浏览器打开 `http://localhost:8010`，使用原来的管理员账号登录（默认 `admin@lingua.local` / `lingua123456`，如果之前改过密码用新密码）。原有 30 节课程、单词本、精听记录、上传视频都在。

局域网其他设备访问：`http://192.168.5.15:8010`。首次启动若 Windows 防火墙弹窗，允许「专用网络」；或管理员 PowerShell 执行：

```powershell
New-NetFirewallRule -DisplayName "LINGUA 8010" -Direction Inbound -Protocol TCP -LocalPort 8010 -Action Allow
```

## 五、常用维护

```powershell
cd C:\lingua-video

# 修改了 Python 代码后重启容器生效；只改前端/资源文件刷新浏览器即可
docker compose restart lingua-video

# 查看日志
docker compose logs -f --tail=100 lingua-video

# 停止 / 启动（数据仍在外挂目录中，不会丢）
docker compose stop lingua-video
docker compose start lingua-video

# 升级镜像后重建容器（不需要重新解压数据）
docker load -i 新的镜像.tar.gz
docker compose up -d --force-recreate

# 换端口（例如 8010 被占用）
$env:LINGUA_PORT = "8080"; docker compose up -d
```

- **备份**：停止容器后把整个 `C:\lingua-video` 复制走即可（至少包含 `data\` 和 `.env`）；只备份数据库时需先 `docker compose stop lingua-video`，再复制 `data\lingua_video.db`。
- **不要删除** `data\`；即使删除容器（`docker compose down`），数据仍在 `C:\lingua-video\data`，重新 `docker compose up -d` 即恢复。
- **`.env`** 里可追加 `WECHAT_APP_ID`、`WECHAT_APP_SECRET` 以启用小程序登录；改完 `.env` 后 `docker compose up -d --force-recreate` 生效。
- **SQLite 日志模式**：compose 默认 `SQLITE_JOURNAL_MODE=DELETE`（适配 Docker Desktop 挂载目录），如需 WAL 可在 `.env` 里写 `SQLITE_JOURNAL_MODE=WAL`。

## 六、常见问题

| 现象 | 处理 |
|---|---|
| `docker load` 报 `no matching manifest` / 启动报 `exec format error` | 导入的镜像架构不对。本包为 `linux/amd64`，适用于常规 x86 Windows；ARM Windows 需用 `--platform linux/arm64` 重新构建镜像。 |
| `docker compose up` 提示找不到镜像并尝试 build | 镜像未成功 `docker load`，或标签不是 `lingua-video:runtime`；执行 `docker images` 确认存在 `lingua-video  runtime`。 |
| 8010 端口被占用 | 用 `$env:LINGUA_PORT="8080"; docker compose up -d` 换端口。 |
| 页面打开很慢 / 视频卡 | 首次启动会建索引；确认 Docker Desktop 的 WSL2 后端与磁盘空间充足。Windows 挂载目录大量小文件（约 4 万个音频）首次扫描会慢几秒，之后正常。 |
| 上传视频后任务中断 | 重启容器会中断进行中的转码/抽取；`app/services/recovery.py` 会在下次启动时自动把排队/处理中的任务重新入队。 |
