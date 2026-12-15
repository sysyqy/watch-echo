# 交给你的 AI 一键部署指南（AI Setup）

如果你不想手动敲命令，直接把本仓库地址和下面这段话发给你的本地 AI 编程助手（Antigravity / Claude Code / Codex / Cursor / DSH），即可自动完成安装与启动。

## 复制给 AI 的部署指令

```text
请帮我在本地安装并启动开源项目 watch-echo（回响）：
1. 克隆仓库（或进入当前已下载的 watch-echo 目录）。
2. 检查本地 Python（>=3.11）和 Node.js（>=18）；若未构建前端，先在 web/ 下执行 npm install && npm run build，使构建产物输出到 src/bili_echo/static/。
3. 使用 uv（推荐：uv sync）或 python -m venv .venv 安装后端依赖。
4. 启动本地服务（默认监听 http://127.0.0.1:18765，仅本机可访问），告诉我访问地址。
注意：不要帮我填写任何 API Key 或自动扫码，隐私协议确认、平台账号绑定与 AI Key 配置都留给我在网页里亲自操作。
```

## 手动 3 步验证清单

1. 终端确认健康检查返回正常：`GET http://127.0.0.1:18765/api/health` 返回 `{"status":"ok",...}`。
2. 浏览器打开 `http://127.0.0.1:18765`，首次访问应看到《用户使用协议与隐私声明》同意门禁。
3. 确认项目内 `.gitignore` 正常工作，`data/` 目录下的本地记录不会被 `git status` 追踪。
