---
name: read-xhs-wechat
description: 读取用户提供的小红书笔记、小红书分享短链和微信公众号文章，提取正文、标题与来源，用于阅读、摘要或归档。
---

# 读取小红书和微信公众号正文

从用户的分享文字中取出完整 URL，保留查询参数，作为单个字符串参数传给对应读取器。

## 本机配置（仅微信公众号与归档路径需要）

执行微信公众号读取或需要持久化归档时，先检查与本 `SKILL.md` 同目录下的 [local.json](./local.json)（gitignored）：

1. 若 `local.json` 存在，读取其中的 `wechat_reader_bin` 和 `archive_dir`。
2. 若不存在或缺少字段，可回退到环境变量 `WECHAT_READER_BIN`、`AGENT_TOOLS_ARCHIVE`，或 `PATH` 中的 `wechat-reader`。
3. 若必需的 `wechat-reader` 路径缺失，提示用户把同目录的 [local.example.json](./local.example.json) 复制为 `local.json` 并填入本机路径。

## 小红书（内置零依赖，无需外部目录）

适用于 `xiaohongshu.com`、`xhslink.com`、`xhslink.cn` 笔记链接（也可直接传入整段分享文案）。

内置脚本位于同目录下的 [xhs_reader.py](./scripts/xhs_reader.py)（纯 Python 3 标准库，通常位于 `~/.gemini/config/skills/read-xhs-wechat/scripts/xhs_reader.py`）。**由于需要访问公网，调用 `run_command` 时须设置 `BypassSandbox: true`。**

```powershell
# 仅读取正文与元数据（推荐，不写盘）
python "<skill_root>/scripts/xhs_reader.py" "<url>"

# 如配置了 archive_dir，也可同时归档 manifest.json 与 note.md
python "<skill_root>/scripts/xhs_reader.py" "<url>" --archive "<archive_dir>"
```

检查 stdout 返回的 JSON：确认 `ok` 为 `true`，按 `item.title`、`item.author.name`、`item.description`（正文）与 `item.tags` 回答。此模式仅提取笔记文案与元数据；只有实际查看图片或转写视频后，才能据此描述媒体内容。若返回需要登录或验证提示，直接报告状态。

## 微信公众号

适用于 `mp.weixin.qq.com` 文章链接，使用专用 Chrome 会话（需要网络与本地 Chrome 会话，设置 `BypassSandbox: true`）：

```powershell
& "<wechat_reader_bin>" read $url --strategy launch --json --output "<archive_dir>/wechat"
```

检查返回的 `status`、`title`、`content`。成功时引用实际正文，归档位置见 `Saved` 输出。遇到 `captcha_required` 时请用户在专用窗口完成验证后重试；遇到 `rate_limited` 时告知用户微信正在限流，稍后再试。
