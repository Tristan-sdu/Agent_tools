<div align="center">

# Agent_tools

**轻量、模块化的个人 Antigravity (AGY) 插件与技能仓库**

[![Antigravity](https://img.shields.io/badge/Antigravity-Plugins_%26_Skills-4285F4?style=flat-square)](#工具一览)
[![Python](https://img.shields.io/badge/Python-3.10%2B_Stdlib-3776AB?style=flat-square)](#工具一览)
[![Platform](https://img.shields.io/badge/Platform-Windows_%C2%B7_macOS_%C2%B7_Linux-2ea44f?style=flat-square)](#快速安装)

开箱即用的多机同步工作流：让 **Gemini Neon** 负责用人话沟通与验收，让 **Codex CLI** 在后台干苦力，并内置常用内容读取与会话体验增强工具。

</div>

---

## 工具一览

| 类型 | 工具 | 解决什么问题 | 运行依赖 |
| :--- | :--- | :--- | :--- |
| **Plugin** | [`codex-worker`](./plugins/codex-worker/README.md) | Gemini 当工头/产品经理，派发底层编码、排错与独立 Review 给 Codex CLI 并用人话汇报 | Python 3 + `@openai/codex`（需 `codex login`） |
| **Plugin** | [`chinese-session-title`](./plugins/chinese-session-title/README.md) | 顶层新会话自动生成 6–15 字简体中文标题，跳过子 Agent 与已有中文标题 | Python 3（纯标准库，零依赖） |
| **Skill** | [`read-xhs-wechat`](./skills/read-xhs-wechat/README.md) | 提取小红书笔记/短链与微信公众号文章正文与元数据 | 小红书：**内置零依赖**；公众号：可选 `wechat-reader` |
| **Skill** | [`chrome-persistent-mcp`](./skills/chrome-persistent-mcp/README.md) | 持久化 Chrome DevTools MCP（`--browserUrl` / `--userDataDir`），消除弹窗、多 session 冲突与登录互踢 | Python 3（标准库）+ Chrome（Windows 用内置 PS 5.1） |

### `codex-worker` 协同模式

```mermaid
flowchart LR
    U["用户（自然语言）"] <-->|"对齐需求 / 人话汇报"| G["Gemini Neon（工头 & 验收官）"]
    G -->|"1. 整理任务单 / review / resume"| C["Codex CLI（后台沉默搬砖工）"]
    C -->|"2. 改代码 / 排错 / 审查结果"| G
    G -->|"3. git diff & 测试独立验收"| G
```

---

## 快速安装

### Windows（PowerShell 5.1+）

```powershell
git clone https://github.com/Tristan-sdu/Agent_tools.git
cd Agent_tools

# 预览将同步的文件（不修改任何目录）
.\install.ps1 -DryRun

# 一键安装全部插件与技能到 ~/.gemini/config/
.\install.ps1

# 或按需只安装指定工具
.\install.ps1 -Tools codex-worker,chinese-session-title
```

### macOS / Linux

```bash
git clone https://github.com/Tristan-sdu/Agent_tools.git
cd Agent_tools

# 预览将同步的文件（不修改任何目录）
./install.sh --dry-run

# 一键安装全部插件与技能到 ~/.gemini/config/
./install.sh

# 或按需只安装指定工具
./install.sh --tool codex-worker --tool chinese-session-title
```

> [!TIP]
> 也可以通过 AGY CLI 单独安装某个插件：`agy plugin install ./plugins/codex-worker`

---

## 上手示例

* **差遣 Codex 干活 / 审查**：直接在对话里输入 `/codex-worker review 一下当前未提交改动`，或正常用人话交代“让 codex 补齐单测并跑通 pytest”。
* **读取小红书笔记（开箱即用）**：直接把小红书链接或分享文案发给 Agent（底层调用内置的纯标准库脚本 `skills/read-xhs-wechat/scripts/xhs_reader.py`）。
* **读取微信公众号文章（可选）**：按 [`skills/read-xhs-wechat/README.md`](./skills/read-xhs-wechat/README.md) 安装上游 `wechat-reader` 并配置本机 `local.json`。
* **会话中文标题**：启用 `chinese-session-title` 后自动生效，可在 AGY 设置的 Plugins 列表随时开关。
* **持久化 Chrome DevTools MCP**：按 [`skills/chrome-persistent-mcp/README.md`](./skills/chrome-persistent-mcp/README.md) 创建专用启动器并用 `--dry-run` 预览更新 `mcp_config.json`，实现日常浏览与 AI 共用登录态且零调试弹窗。

---

## 仓库结构与隐私保护

```text
Agent_tools/
├── install.ps1 / install.sh   # 跨平台一键安装与增量同步脚本
├── AGENTS.md                  # 仓库开发规范（禁止硬编码本机路径）
├── plugins/
│   ├── codex-worker/          # Codex 苦力协同插件
│   └── chinese-session-title/ # 中文会话自动命名插件
└── skills/
    ├── chrome-persistent-mcp/ # 持久化 Chrome DevTools MCP 配置与排障技能
    └── read-xhs-wechat/       # 小红书（内置）+ 公众号（可选）读取技能
```

* **零硬编码路径**：所有被 Git 追踪的文件均不包含本机用户名或绝对盘符。
* **本机配置安全隔离**：`local.json`、`.venv/`、`archive/` 均已加入 `.gitignore`；后续执行 `git pull` 并重新运行 `install.ps1` / `install.sh` 升级时，脚本会自动**保留**目标目录已有的 `local.json`。
