# chrome-persistent-mcp

解决 Chrome DevTools MCP 默认 `--autoConnect` 每次连接强弹 **“Allow remote debugging?”**、多 session 并发锁死以及多浏览器实例登录同一平台触发设备互踢的问题。

## 为什么需要这个技能

1. **Chrome 144+ 强弹窗**：使用 `--autoConnect` 连接默认浏览器目录时，每次新建 MCP 会话都会弹出远程调试确认框，且 Chromium 官方刻意不提供关闭开关。
2. **Chrome 136+ 默认目录限制**：Chrome 136 起禁止对默认 `User Data` 目录启用 `--remote-debugging-port` / `--remote-debugging-pipe`（即使加了 `--profile-directory` 也会被忽略）。

## 核心方案

### 方案 A（推荐）：`--browserUrl` 共享持久化模式

* 创建一个非默认持久化目录（默认 `~/.chrome-mcp-profile`）与专用启动器（默认端口 `9222`）。
* 在该专用浏览器中**登录个人 Google 账号并开启同步**，即可完整继承个人书签、扩展与密码，让**日常浏览与 AI 操作共用同一个浏览器实例**。
* 效果：**零弹窗**、**多 session 并发不锁死**、**避免小红书等平台因多端/多浏览器实例登录触发“电脑设备登录超限”互踢**。

### 方案 B（备选）：`--userDataDir` 托管模式

* 适合仅由 AI 按需临时拉起独立浏览器、或使用测试小号的场景。
* **注意**：该模式不支持多个 MCP session 并发打开同一个 `--profile-dir`。

## 前置要求

* **Python 3**（全部脚本仅依赖标准库，零外部依赖）
* **Google Chrome**（桌面版）
* Windows 下使用 PowerShell 5.1+（内置，无需额外安装）

## 快速上手

### 1. 创建专用启动器

* **Windows（开始菜单快捷方式，不污染桌面）**：
  ```powershell
  # 预览
  .\scripts\create_launcher.ps1 -DryRun

  # 在开始菜单创建 "Chrome (AI)" 快捷方式
  .\scripts\create_launcher.ps1 -Name "Chrome (AI)" -Port 9222
  ```
  > [!IMPORTANT]
  > 如需固定到 Windows 任务栏，请**右键开始菜单里的快捷方式 → 固定到任务栏**；不要直接右键运行中的 Chrome 任务栏图标固定（Windows 会丢失启动参数）。

* **macOS / Linux / 跨平台统一入口**：
  ```bash
  # 预览（Windows -> .lnk，macOS -> ~/Applications/Chrome (AI).app，Linux -> ~/.desktop）
  python ./scripts/create_launcher.py --dry-run

  # 创建启动器
  python ./scripts/create_launcher.py --name "Chrome (AI)" --port 9222 --profile-dir "~/.chrome-mcp-profile"
  ```

### 2. 安全更新 `mcp_config.json`

脚本会自动保留 `~/.gemini/config/mcp_config.json` 中其他 MCP 服务以及 `chrome-devtools` 的既有附加参数（如 `--categoryExtensions`）：

```bash
# 预览变更（不修改文件）
python ./scripts/update_mcp_config.py --dry-run

# 写入 --browserUrl=http://127.0.0.1:9222（建议加 --backup）
python ./scripts/update_mcp_config.py --port 9222 --backup
```

若改用托管模式（`--userDataDir`）：

```bash
python ./scripts/update_mcp_config.py --mode userDataDir --profile-dir "~/.chrome-mcp-profile" --dry-run
python ./scripts/update_mcp_config.py --mode userDataDir --profile-dir "~/.chrome-mcp-profile"
```

### 3. 启动并校验端点连通性

先通过专用启动器启动 Chrome（首次可在里面登录 Google 同步并登录常用网站），再运行探针确认调试端口正常：

```bash
python ./scripts/check_cdp.py --port 9222 --list-targets
```

### 4. 重连 / 重启 MCP 服务

修改 `mcp_config.json` 后，请在客户端（Antigravity / IDE / CLI）中重连或重启 `chrome-devtools` MCP 服务使新配置生效。

## 关键注意事项

* **两套隔离的浏览器**：Antigravity 内置的 Browser Pane（`browser` subagent）与 `chrome-devtools` MCP 是完全隔离的两套会话；配置本方案后，请直接调用 `chrome-devtools` MCP 工具才能复用登录态。
* **Windows PowerShell 临时拉起扫码**：若在脚本/命令中临时通过 `Start-Process` 启动 `chrome.exe`，务必加上 `-Wait`（并在后台/异步任务中运行），否则 PowerShell 立即返回会导致进程树回收并瞬间杀掉 Chrome。
