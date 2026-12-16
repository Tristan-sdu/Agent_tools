---
name: chrome-persistent-mcp
description: 配置与排查持久化 Chrome DevTools MCP（--browserUrl 共享持久化模式与 --userDataDir 托管模式），解决 Chrome 144+ 下 --autoConnect 每次弹窗 "Allow remote debugging?"、多 session 并发锁死及多浏览器实例登录互踢的问题。
---

# Chrome 持久化 MCP 配置与排查（chrome-persistent-mcp）

本技能提供纯 Python 3 标准库 + Windows PowerShell 5.1 辅助脚本，位于同级 `scripts/` 目录（同步后通常位于 `~/.gemini/config/skills/chrome-persistent-mcp/scripts/`），用于将 `chrome-devtools` MCP 切换为稳定、零弹窗、可复用日常登录态的持久化模式。

> **安全边界**：所有配置修改脚本均支持 `--dry-run`；修改前应先 `--dry-run` 预览，确认不会覆盖用户现有其他 `mcpServers` 或非目标参数。
>
> **沙箱权限提示**：读写用户主目录下的 `~/.gemini/config/mcp_config.json`、写入系统开始菜单目录或探测 `127.0.0.1:<port>` 本地端口在默认沙箱内可能触发权限/网络拒绝，Agent 调用 `run_command` 操作本机真实配置或探测本机端口时需按需使用 `BypassSandbox: true`。

## 一、背景原因（为什么不用默认 `--autoConnect`）

1. **Chrome 144+ 的强制确认弹窗**：`chrome-devtools-mcp` 使用 `--autoConnect` 连接默认浏览器目录时，每次新建 MCP 连接都会强制弹出 **“Allow remote debugging?”**，且 Chromium 官方刻意不提供关闭开关。
2. **Chrome 136+ 禁止默认目录开启调试端口**：Chrome 136 起禁止对默认 `User Data` 目录使用 `--remote-debugging-port` 或 `--remote-debugging-pipe`；即使额外传入 `--profile-directory` 也会被忽略，必须显式指定**非默认** `--user-data-dir`。

## 二、两种模式对比与选型

| 维度 | 模式 A：`--browserUrl` 共享持久化（**推荐主方案**） | 模式 B：`--userDataDir` 托管模式（备选） |
| :--- | :--- | :--- |
| 适用场景 | **日常浏览与 AI 操作共用同一 Chrome 实例** | AI 独立托管、无需日常常驻、或使用测试小号 |
| 登录态与同步 | 登录 Google 账号开启同步，即得个人书签、扩展与密码 | 仅在独立 Profile 内保存状态 |
| 授权弹窗 | **零弹窗**（不走 `--autoConnect`） | 零弹窗 |
| 多 session 并发 | **支持**（多个会话/Agent 可同时接入同一调试端口） | **不支持**（多 session 同时打开同一目录会触发 Profile 锁冲突） |
| 跨端/多实例互踢 | **避免互踢**（小红书等平台只看到同一台桌面浏览器会话） | 若与日常浏览器同时登录同一账号，仍可能触发“设备登录超限”互踢 |
| 启动方式 | 先通过专用启动器打开 Chrome，再由 MCP 连接端口 | `chrome-devtools-mcp` 在首次调用时自动拉起 Chrome |

## 三、推荐主方案（`--browserUrl`）标准配置流程

默认专用目录为 `~/.chrome-mcp-profile`，默认调试端口为 `9222`（均可通过参数自定义）。

### 1. 创建 OS 启动器（不默认污染桌面）

```powershell
# 预览（Windows PowerShell 5.1+，默认在开始菜单 Programs 下创建 "Chrome (AI).lnk"）
powershell -NoProfile -ExecutionPolicy Bypass -File "<skill_root>/scripts/create_launcher.ps1" -DryRun

# 实际创建（可自定义 -Name / -Port / -ProfileDir）
powershell -NoProfile -ExecutionPolicy Bypass -File "<skill_root>/scripts/create_launcher.ps1" -Name "Chrome (AI)" -Port 9222
```

或使用跨平台 Python 入口（Windows 生成 `.lnk`，macOS 生成 `~/Applications/<Name>.app`，Linux 生成 `~/.local/share/applications/<slug>.desktop`）：

```bash
python "<skill_root>/scripts/create_launcher.py" --dry-run
python "<skill_root>/scripts/create_launcher.py" --name "Chrome (AI)" --port 9222 --profile-dir "~/.chrome-mcp-profile"
```

* **Windows 任务栏固定关键提醒**：如需固定到任务栏，必须打开开始菜单，**右键点击开始菜单里的快捷方式 → 固定到任务栏**。**切勿**直接右键任务栏上正在运行的 Chrome 图标去固定——Windows 会丢弃 `--remote-debugging-port` 与 `--user-data-dir` 参数。
* **macOS / Linux 手动参考**：
  * macOS 可直接用生成的 `.app`（支持 `--format command` 生成 `.command`）或命令行：
    `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --remote-debugging-port=9222 --user-data-dir="$HOME/.chrome-mcp-profile"`
  * Linux 可直接用生成的 `.desktop`（或 `--format sh`）或命令行：
    `google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.chrome-mcp-profile"`

### 2. 安全更新 `mcp_config.json`

默认读取 `~/.gemini/config/mcp_config.json`，完整保留其他 `mcpServers` 及 `chrome-devtools` 的其他参数（如 `--categoryExtensions`、`--memoryDebugging`），仅移除冲突的 `--autoConnect` / 旧 `--userDataDir` / 旧 `--browserUrl` 并写入 `--browserUrl=http://127.0.0.1:<port>`：

```bash
# 先预览变更
python "<skill_root>/scripts/update_mcp_config.py" --dry-run

# 确认后写入（可加 --backup 备份原文件）
python "<skill_root>/scripts/update_mcp_config.py" --port 9222 --backup
```

若需要切换为 **备选模式 B（`--userDataDir` 托管模式）**：

```bash
python "<skill_root>/scripts/update_mcp_config.py" --mode userDataDir --profile-dir "~/.chrome-mcp-profile" --dry-run
python "<skill_root>/scripts/update_mcp_config.py" --mode userDataDir --profile-dir "~/.chrome-mcp-profile"
```

### 3. 启动 Chrome 并校验 CDP 连通性

请用户通过刚创建的启动器打开 Chrome（首次建议在该窗口登录 Google 账号开启同步，并登录常用网站），然后探测调试端点（脚本默认绕过系统代理直连 `127.0.0.1`）：

```bash
python "<skill_root>/scripts/check_cdp.py" --port 9222 --list-targets
```

确认输出 `[OK] CDP endpoint reachable at http://127.0.0.1:9222` 且返回 `Browser` 与 `WebSocket URL`。

### 4. 重连 / 重启 `chrome-devtools` MCP 服务

**修改 `mcp_config.json` 后，必须在客户端（Antigravity / IDE / CLI）重连或重启 `chrome-devtools` MCP 服务才能生效。**

## 四、关键避坑指南与故障排查

1. **Antigravity 内置 Browser Pane（`browser` subagent）与 `chrome-devtools` MCP 是两套隔离环境**
   * `browser` subagent 操作的是 Antigravity 内置独立 webview 会话，**不会**复用你本地的 `~/.chrome-mcp-profile` 登录态与扩展。
   * 配置好本方案后，当需要复用已登录账号、Cookie 或当前标签页时，应**直接调用 `chrome-devtools` MCP 工具**（如 `list_pages`、`new_page`、`navigate_page`、`take_snapshot`），而不要派发给 `browser` subagent。
2. **Windows PowerShell 中临时 CLI 拉起 Chrome 扫码登录必须加 `-Wait`**
   * 若在自动化命令或终端中用 `Start-Process` 临时启动 Chrome 让用户扫码登录，必须加 `-Wait`（并在异步/后台任务中执行），否则 PowerShell 立即返回会触发进程树回收并瞬间杀掉 Chrome：
     ```powershell
     Start-Process -FilePath "<chrome_exe>" -ArgumentList @(
       "--remote-debugging-port=9222",
       "--user-data-dir=`"$env:USERPROFILE\.chrome-mcp-profile`""
     ) -Wait
     ```
3. **`check_cdp.py` 探测失败常见原因**
   * **已有无调试端口的同目录进程在运行**：若 `~/.chrome-mcp-profile` 之前被不带 `--remote-debugging-port` 的窗口占用，再次点击快捷方式会直接复用旧进程并忽略端口参数。解决：先彻底关闭该 Profile 的全部 Chrome 窗口，再重新用专用快捷方式启动。
   * **错误使用了默认 User Data 目录**：Chrome 136+ 会静默忽略默认目录的 `--remote-debugging-port`。解决：检查启动参数是否确实指向非默认目录。
   * **Windows 任务栏图标被直接固定**：右键运行中窗口固定的图标会丢失参数。解决：取消任务栏固定，改从开始菜单快捷方式右键固定。
4. **`--userDataDir` 模式下多 session 报错**
   * 若同时在两个会话中使用 `--userDataDir` 模式连接同一目录，第二个会话会因 Profile 目录锁冲突无法启动。解决：改用 `--browserUrl` 模式，或为不同独立任务指定不同的 `--profile-dir`。
