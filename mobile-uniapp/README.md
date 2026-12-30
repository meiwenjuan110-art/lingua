# LINGUA 精听工坊 · 移动端（uni-app）

一套 Vue3 + uni-app 代码，同时构建 **微信小程序** 和 **安卓 App**（也支持 H5 预览调试）。

## 已实现的功能（学习端全流程）
- **登录 / 注册 / 微信一键登录**（小程序 `#ifdef MP-WEIXIN`，需配置 AppID 与后端 `WECHAT_APP_ID`/`WECHAT_APP_SECRET`）
- **视频库**（tab）：统计概览、继续学习入口、搜索、课程卡片（演示课 / 已共享课 / 本人课程）
- **课程详情**：视频播放（私有媒体自动带 `access_token`）、**硬字幕模糊遮挡条**（开关 + 6%~40% 高度滑块，记忆设置）、
  逐句中文译文开关、逐句音频切片播放、重点词汇/短语列表、点击查词弹层（美/英发音 + 加入单词本）、
  **开始 / 继续精听之旅**（选择词汇类别 + 每轮词数）
- **精听之旅五步闭环**（`pages/journey/journey.vue`）：
  1. 听力考试（听发音 → 查看答案 → 听出来了 / 没听对，没听对自动进单词本并循环重听）
  2. 单词背诵（看词判断认识 / 不认识，不认识展示音标释义发音，本轮末尾再出现）
  3. 无字幕精听（盲听 1.0×、慢听 0.75×、逐句精听 0.75×/1.0× 音频 + 显示原文、全片回顾；可跳过单步/整阶段；支持硬字幕遮挡）
  4. 英文复述（输入英文概括并提交评分）
  5. 完成页（奖章、统计、一键把本课未入本的词加入单词本、再练一遍）
  - 多端同时打开同一会话冲突（409）时自动同步最新进度并提示，不报红错
- **上传视频**（tab）：链接导入（B 站 / YouTube，支持共享勾选）、本地视频上传（无字幕 → Whisper 听写，支持共享勾选）、
  批量导入（最多 10 个链接，实时显示每个任务进度，可查看历史批量任务）
- **单词本**（tab）：列表、搜索、美音 / 英音发音、移出单词本、状态统计
- **我的**（tab）：账号信息、学习统计、服务器地址切换（局域网调试用）、词库与来源说明、退出登录
- **词库与来源**：数据来源说明页

> 管理端（AI 配置、用户管理、视频共享审核）继续使用电脑网页版；安卓打包与微信登录上线需按资质/AppID 配置。

## 目录结构
```
mobile-uniapp/
├─ src/
│  ├─ config.js              # 后端地址（默认 https://lingua.meiwenjuan.cn，可被 VITE_API_ORIGIN 覆盖）
│  ├─ utils/request.js       # uni.request 封装（Bearer token、401 跳登录、全部 API 方法）
│  ├─ utils/media.js         # 媒体地址拼接 + 私有媒体 access_token
│  ├─ pages/login/login.vue
│  ├─ pages/index/index.vue      # 视频库（tab）
│  ├─ pages/upload/upload.vue    # 上传 / 批量导入（tab）
│  ├─ pages/video/detail.vue     # 课程详情 + 查词 + 开始精听
│  ├─ pages/journey/journey.vue  # 精听之旅五步闭环
│  ├─ pages/wordbook/wordbook.vue# 单词本（tab）
│  ├─ pages/me/me.vue            # 我的（tab）
│  ├─ pages/sources/sources.vue  # 词库与来源
│  ├─ pages.json / manifest.json
└─ package.json
```

## 开发与构建
```bash
cd mobile-uniapp
npm install

# H5 调试（浏览器里预览整套界面）
npm run dev:h5
# 局域网后端调试：创建 .env.local 写 VITE_API_ORIGIN=http://192.168.5.15:8010

# 微信小程序：产物在 dist/dev/mp-weixin 或 dist/build/mp-weixin
npm run dev:mp-weixin      # 开发（监听）
npm run build:mp-weixin    # 发布构建

# 安卓 App（uni-app 需要 HBuilderX 打包）
npm run build:app          # 产物在 dist/build/app，用 HBuilderX 打开后「发行 → 原生 App-云打包」
```
- **微信小程序**：把 `src/manifest.json` → `mp-weixin.appid` 填成你的小程序 AppID（或导入微信开发者工具时填）；微信开发者工具导入 `dist/dev/mp-weixin`，在「详情 → 本地设置」勾选「不校验合法域名」（开发阶段）或在小程序后台配置 request/uploadFile/downloadFile 合法域名为 `https://lingua.meiwenjuan.cn`。
- **安卓 App**：推荐用 HBuilderX 打开本项目 → 运行到手机或模拟器（真机调试）→ 发行 → 原生 App-云打包（DCloud 账号；云打包免费额度足够测试）；正式上架需按前面说的软著 / App 备案 / 隐私合规准备。`manifest.json` 已配置 `minSdkVersion 24`、`targetSdkVersion 35` 和最小权限（INTERNET / ACCESS_NETWORK_STATE / WAKE_LOCK）。
- **微信登录**：后端 `.env` 填 `WECHAT_APP_ID` / `WECHAT_APP_SECRET` 并重启容器；小程序端登录页会自动显示「微信一键登录」（`#ifdef MP-WEIXIN`）。

## 服务器地址
默认 `https://lingua.meiwenjuan.cn`；也可在 App/小程序「我的 → 服务器地址」里临时改成 `http://192.168.5.15:8010` 做局域网测试（保存后存本地存储）。
