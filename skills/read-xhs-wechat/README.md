# read-xhs-wechat

用于让 Agent 读取小红书笔记（含短链）和微信公众号文章正文的技能包。

## 小红书读取（内置开箱即用）

已内置纯 Python 3 标准库实现 [scripts/xhs_reader.py](./scripts/xhs_reader.py)，**不依赖 MediaFlow 或任何外部仓库/第三方 Python 包**，同步技能后即可直接读取 `xiaohongshu.com`、`xhslink.cn`、`xhslink.com` 笔记正文与元数据。

## 微信公众号读取（可选配置）

微信公众号需要依赖本地 Chrome 会话：

1. **安装 `wechat-reader`**：
   ```bash
   git clone https://github.com/xiguawang/wechat-reader.git
   cd wechat-reader
   python -m venv .venv
   # 激活 .venv 后安装并准备浏览器
   pip install -e .
   playwright install chromium
   ```
2. **配置本机路径**：
   将同目录下的 `local.example.json` 复制为 `local.json`（已加入 `.gitignore`，不会被提交或覆盖），填入本机实际路径：
   ```json
   {
     "wechat_reader_bin": "/path/to/.venv/bin/wechat-reader",
     "archive_dir": "/path/to/archive"
   }
   ```
