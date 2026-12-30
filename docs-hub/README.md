# LINGUA 本地文档管理库

一个零依赖、纯本地的 Markdown 文档库，把分散在 `C:\lingua-video`、旧会话工作区和会话归档里的 LINGUA 项目文档统一索引、分类与全文检索。

## 为什么选这个方案

对「单人 + AI 协作维护一个项目文档」的场景，最优解不是先装一套重型软件，而是**文件即文档**：正文就是磁盘上的普通 `.md`，用文件夹分类，用脚本生成总索引和全文检索。

| 方案 | 数据形态 | 优点 | 代价 | 适合 |
| --- | --- | --- | --- | --- |
| **本地文件夹 + 索引 + 脚本（本库）** | 普通 Markdown | 零依赖、零锁定；任意编辑器/Obsidian/思源可直接打开；Git 可版本化；AI 可直接读写 | 无双链图谱、无 Web UI、无权限 | 项目文档、AI 协作、长期归档 ✅ |
| Obsidian | 普通 Markdown | 双链、图谱、插件生态、全文搜索 | 非开源；团队协作需付费同步 | 个人第二大脑 |
| 思源笔记 / TriliumNext | 专有块格式 / 数据库 | 块引用、中文体验好、强关联 | 数据不在普通 Markdown 文件夹；迁移成本较高 | 中文深度知识整理 |
| BookStack / Docmost / Wiki.js | 数据库 + Web | 层级 Wiki、权限、版本历史、多人协作 | 需 Docker 常驻与维护 | 团队共享 Wiki |
| Paperless-ngx | 数据库 + 扫描件 | 发票/纸质文档 OCR 归档 | 不适合代码项目文档 | 纸质档案数字化 |

**升级路径**：本库全部是标准 Markdown，日后直接用 Obsidian 或思源「打开文件夹作为库」即可获得图形化双链与全文搜索，不需要迁移数据；若未来要多人协作，再导入 BookStack / Docmost。

## 目录结构

```
docs-hub/
├── README.md               # 本文件：方案说明
├── INDEX.md                # 自动生成的总索引（按分类）
├── catalog.json            # 自动生成的机器可读清单（供检索）
├── sources.json            # 库外文档登记表（路径、分类、标签）
├── 00-总览/                # 库内自有：总览与导航
├── 01-产品与设计/          # 库内自有：音频与切片设计要点
├── 02-技术与部署/          # 库内自有：运行与核查速查
├── 03-内容与课程/          # 库内自有：内容导入现状
├── 04-会话归档/            # 库内自有：两份聊天归档
├── 05-上下文与日志/        # 库内自有：说明
└── tools/
    ├── build_index.py      # 重建 INDEX.md 与 catalog.json
    └── search_docs.py      # 跨库全文检索
```

**引用而非复制**：`sources.json` 中登记的库外文档（如 `C:\lingua-video\README.md`、`docs\MIGRATE-WINDOWS.md`）保持原位置不动，索引与检索统一覆盖它们；只有从分享页导入的聊天归档作为独立资产复制进 `04-会话归档/`。这样不会出现两份内容不一致。

## 常用操作

```bash
cd C:\lingua-video\docs-hub

# 新增或改动文档后重建索引
python tools\build_index.py

# 全文检索（多个关键词为 AND）
python tools\search_docs.py 预取 静默
python tools\search_docs.py 重切 --category 02-技术与部署
python tools\search_docs.py "CLIP_PAD|AUDIO_PREFETCH" --regex
```

## 维护约定

1. 新文档优先写成 `.md`，放入对应分类目录；散落在别处的重要文档在 `sources.json` 的 `references` 中登记。
2. 改完文档跑一次 `build_index.py`，保持 `INDEX.md` 和 `catalog.json` 同步。
3. 不要把密钥写进库内文档；`docs\context\MEMORY.md` 含敏感配置说明，仅限本机使用，勿外传。
4. 本库位于 `C:\lingua-video\docs-hub`，可通过 `C:\Users\mwjma\WorkBuddy\2026-12-30-17-16-50\lingua-video\docs-hub` 访问（该目录已建联接指向 `C:\lingua-video`）。
