# codex-worker（Codex 苦力协同）

让 **Gemini Neon** 负责用人话对齐需求、拆任务和验收汇报，把具体写代码、排查报错或独立 Code Review 派给后台的 **OpenAI Codex CLI**。

## 前置要求

1. **Python 3**（脚本仅依赖标准库，无需安装额外依赖）
2. **Codex CLI** 并完成登录：
   ```bash
   npm install -g @openai/codex
   codex login
   ```

## 使用方式

* **斜杠触发**：`/codex-worker 把 src/utils 补齐边界单测并跑通 pytest`
* **口语点名**：“让 codex 写一下这段”、“让 codex review 我未提交的代码”
* **自动协同**：遇到大块重构、样板代码、复杂排错或需要二审时，主 Agent 会主动调用 `codex-worker` 派活并独立验收。
