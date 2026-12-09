# 中文会话自动命名规则

在每个**顶层新会话的首轮回复**结束前，如果你尚未为本会话设置中文标题，请静默执行一次同插件下的 [rename_session_zh.py](../scripts/rename_session_zh.py)（位于本规则文件同插件目录的 `../scripts/rename_session_zh.py`，通常对应 `~/.gemini/config/plugins/chinese-session-title/scripts/rename_session_zh.py`），将本会话标题设置为 **6–15 字的简洁简体中文标题**（准确概括用户首条请求的主题，不带书名号或多余标点）：

```powershell
python "<plugin_root>/scripts/rename_session_zh.py" "<简洁中文标题>"
```

执行时请把 `<plugin_root>` 替换为本规则文件头路径对应的当前插件实际绝对字面路径（macOS/Linux 可用 `python3`）。

执行约束：
1. **仅限顶层会话**：子 Agent（subagent）不要执行此命令（脚本也会自动跳过子会话）。
2. **默认沙箱、低打扰**：在默认沙箱（`BypassSandbox: false`）下执行即可；不要在回复中额外提及“已重命名会话”，若命令失败直接忽略，不要阻塞主任务。
3. **不覆盖已有中文标题**：脚本会先检查当前会话标题，若已包含中文（包括用户手动命名的标题）则直接跳过。因此正常只需在首轮调用一次；若后续轮次明确发现当前标题仍为纯英文（例如被后台自动命名覆盖），可再调用一次纠偏，其余轮次不要重复调用。
4. **标题风格**：主体使用简洁简体中文（如 `梳理14篇芯片验证文献`、`排查登录接口超时`、`配置全局中文会话命名`），可保留必要英文专有名词或缩写（如 `RTL`、`Lean 4`、`CUDA`、`Git`）。
