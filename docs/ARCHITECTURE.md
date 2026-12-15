# 架构与数据说明（Architecture）

## 1. 系统分层

- **本地采集层（`src/bili_echo/bilibili/`）**
  - `auth.py`：Web 二维码生成与状态轮询、`buvid3/buvid4` 指纹初始化与固定 UA 绑定、`cookie/info` 主动巡检与 `RSA-OAEP-SHA256 CorrespondPath` 自动续期闭环。
  - `wbi.py`：B站 `/x/web-interface/nav` 动态密钥缓存与 64 位 `MIXIN_KEY_ENC_TAB` WBI 签名。
  - `history.py`：`/x/web-interface/history/cursor` 增量游标同步（含礼貌随机节流与退避）、支持导入「哔哩哔哩无限历史记录」扩展导出的 JSON。
  - `content.py`：四级内容降级管线（L1 CC/AI 字幕 -> L2 B站官方 AI 总结 `view/conclusion/get` -> L3 视频简介与分P目录 -> L4 标题/分区/标签保底）。

- **本地存储层（`src/bili_echo/storage/`）**
  - `crypto.py`：基于本地密钥文件（`data/.local_key`）的 Fernet 对称加密，保护 B站凭据与 AI API Key。
  - `archive.py`：按月归档原始观看历史 JSONL（`data/history/YYYY-MM.jsonl`），天然可读、可备份、永不锁死在私有格式里。
  - `db.py`：本地 SQLite 数据库（`data/bili_echo.db`），负责去重索引、知识收件箱状态、日报缓存、防吃灰追踪与秒级检索。

- **业务与分析层（`src/bili_echo/analytics/` & `src/bili_echo/ai/`）**
  - `classifier.py`：解决 `progress=-1`（已看完）与 `progress=0`（可能回零/未播）的区分分级，结合时长、分区、互动（收藏/投币/点赞）识别有效学习、疑似已看、下饭娱乐与路过划水。
  - `reports.py`：每日精力配比、防吃灰提醒（半截长视频 + 疑似吃灰干货）、年度兴趣漂移时间轴、精神食粮 vs 电子榨菜双榜单、灵魂 UP 主与单文件交互式 HTML 年报生成器。
  - `client.py`：OpenAI 兼容客户端（默认 DeepSeek `deepseek-chat` / `deepseek-reasoner`），带每日 Token 预算软上限与结构化中文提炼。

- **前端展示与桌面壳（`web/` & `src/bili_echo/desktop/`）**
  - 前端遵循 Apple Design 极简栅格规范，构建为静态文件由 FastAPI 单进程直出。
  - Windows 绿色版采用 PyInstaller `--onedir` 打包，可选系统托盘常驻与本地定时增量同步。

## 2. 观看状态分级逻辑（防 `progress=0` 误杀）

| 判定状态 | 触发条件 | 在知识库中的处理 |
|---|---|---|
| `completed`（已看完） | `progress == -1` 或播放占比 ≥ 80% | 知识分区视频自动推荐进入「待吸收」 |
| `in_progress`（半截未完） | 播放占比 15%～79% 且总时长 ≥ 8 分钟 | 进入「防吃灰提醒」与续看清单 |
| `suspected_reset`（疑似回零） | `progress == 0` 且属于知识/科技/教程类，或有收藏/投币行为，或视频 ≥ 10 分钟 | **不丢弃**，标为「疑似已看/回零」，由用户在收件箱一键确认或移出 |
| `skimmed`（路过/浅看） | 播放 < 30 秒且无互动、非长视频 | 仅计入浏览计数，不污染学习报告 |
