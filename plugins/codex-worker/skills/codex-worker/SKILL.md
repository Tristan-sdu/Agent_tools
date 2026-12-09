---
name: codex-worker
description: >-
  Use when the user asks to delegate work to Codex or GPT (e.g., "让 codex 干/写/查/review"),
  or when the primary agent delegates well-scoped low-level coding, refactoring, debugging,
  or independent code-review tasks to the local Codex CLI while keeping human-facing
  communication in natural, concise language.
---

# Codex 苦力协同工作流

由 Gemini（主 Agent）担任产品经理、工头与验收官，把具体编码、排错或独立 Code Review 派给本机 `codex-cli`，再亲自验收并用人话向用户汇报。

## 核心步骤

### 1. 整理任务单（写入 UTF-8 文件）

先把用户的口语需求整理成清晰、可验证的任务单（不要直接把零散对话扔给 Codex）：
- **目标**：要实现或排查什么问题。
- **范围**：涉及的文件、目录或命令。
- **约束**：不能破坏什么、是否允许改文件、代码规范。
- **验收与输出要求**：要求 Codex 自跑哪些检查，并在末尾只输出精简的“改了什么 / 验证结果 / 风险点”。

将任务单写入当前会话的 scratch 目录（如 `<ArtifactDir>/scratch/codex_task.md`）或系统临时文件。

### 2. 调用派活脚本

派活脚本位于本插件目录下的 [dispatch_codex.py](../../scripts/dispatch_codex.py)（相对于本 `SKILL.md` 为 `../../scripts/dispatch_codex.py`，通常对应 `~/.gemini/config/plugins/codex-worker/scripts/dispatch_codex.py`）。调用时请根据当前系统替换为你解析出的本机绝对字面路径（Windows 用 `python`，macOS/Linux 用 `python3`）。

**注意：`codex` 需要访问网络与 `~/.codex`，调用真实任务时必须设置 `BypassSandbox: true`。**

- **编码 / 排错（默认 `workspace-write`）**：
  ```powershell
  python "<plugin_root>/scripts/dispatch_codex.py" run --cwd "<repo>" --sandbox workspace-write --prompt-file "<task_file>"
  ```
  - 只读调研或纯分析：`--sandbox read-only`
  - 需要隔离工作区避免污染当前分支：加 `--worktree`
- **独立 Code Review（只读）**：
  ```powershell
  python "<plugin_root>/scripts/dispatch_codex.py" review --cwd "<repo>" --uncommitted
  ```
  （也支持 `--base <branch>`、`--commit <sha>`，以及可选 `--prompt-file "<review_focus_file>"`）
- **打回返工（续接上下文）**：
  ```powershell
  python "<plugin_root>/scripts/dispatch_codex.py" resume --cwd "<repo>" --session-id "<thread_id>" --prompt-file "<fix_file>"
  ```
  （省略 `--session-id` 时会自动续接最近一次会话 `--last`）

### 3. 独立验收

读取脚本返回的 JSON（`ok`、`thread_id`、`out_file`、`last_message`；若被截断，读取 `out_file` 全文）：
- 对写代码任务，主 Agent 必须亲自检查 `git status` / `git diff` 并运行关键验证，不能只听 Codex 口头汇报“已通过”。
- 若结果不达标，把具体问题写进返工提示，用 `resume` 打回修改（建议最多返工 2 轮）。

### 4. 用人话汇报

彻底消化改动与验证结果后，用自然、简洁的中文人话向用户总结：
- 完成了什么、关键改动在哪里（附文件链接）。
- 实测结果如何、还有哪些风险或需要用户拍板的事项。
- 不要把 Codex 的原始长篇输出或机械模板直接贴给用户（除非用户明确要求看原文）。

## 异常与权限提示

- 尽量保持上述命令结构为干净的字面路径与参数，便于用户在 AGY 中一次性勾选“Always Allow”。
- 如果脚本返回未登录或认证错误，请提示用户在终端运行 `codex login` 完成登录后重试，不要尝试绕过认证。
