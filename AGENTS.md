# Agent_tools 仓库规范

本仓库集中维护个人 Antigravity (AGY) 的模块化插件与独立技能：

- `plugins/<name>/`：完整 AGY 插件包（含 `plugin.json`、`rules/`、`skills/`、`scripts/`、`README.md`）。
- `skills/<name>/`：独立 Skill（含 `SKILL.md` 及配套配置模板/说明）。

## 开发与跨平台约束

1. **禁止硬编码本机路径或用户名**：所有被 Git 追踪的文件（`SKILL.md`、`AGENTS.md`、脚本、示例配置）不得写死本机用户名、盘符或特定本地路径。
   - 插件内脚本请相对于插件根目录解析路径。
   - 依赖外部本地程序或归档目录的技能，使用已加入 `.gitignore` 的 `local.json` 存放本机路径，并提供 `local.example.json` 模板。
2. **保持轻量与跨平台**：`install.ps1` 须兼容 Windows PowerShell 5.1；Python 辅助脚本尽量只使用标准库。
3. **修改后同步**：在本仓库修改插件或技能后，运行 `.\install.ps1`（Windows）或 `./install.sh`（macOS / Linux）同步到 `~/.gemini/config/`。
