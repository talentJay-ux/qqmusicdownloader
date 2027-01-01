# QQ 音乐命令行工具

首次运行会打开 QQ 音乐官网。用微信或 QQ 扫码登录，窗口在验证成功后自动关闭。无需复制 Cookie。

## 快速开始

需要 Python 3.11+、[uv](https://docs.astral.sh/uv/)、Node.js 和桌面浏览器。工具会依次尝试 Chrome、Edge 和 Playwright Chromium。没有可用浏览器时，先执行 `uv run playwright install chromium`。

```sh
uv run qqmusicdownloader login
uv run qqmusicdownloader status
uv run qqmusicdownloader liked
uv run qqmusicdownloader search "晴天"
uv run qqmusicdownloader album "周杰伦"
uv run qqmusicdownloader album "周杰伦" --index 6
uv run qqmusicdownloader formats "发如雪" --index 1
```

不带参数运行时，已有会话会检查登录状态，首次运行会打开登录窗口。登录窗口等待 5 分钟。若未自动弹出二维码，请在官网点击「登录」。

## 会话

工具使用临时浏览器窗口，只获取发往 QQ 音乐 API 的必要会话字段，调用登录用户接口验证。会话保存在 macOS 钥匙串、Windows 凭据管理器或 Linux Secret Service 中。需要可用且已解锁的系统凭据库。

- 换账号或会话过期时，重新运行 `uv run qqmusicdownloader login`。取消登录不覆盖原会话。
- `uv run qqmusicdownloader logout` 清除工具保存的本机会话，不影响其他浏览器。
- `liked` 和 `search` 默认只列出歌名、歌手和专辑。查看可选参数请运行 `uv run qqmusicdownloader search --help`。只处理你有权保存的内容。

## 开发

```sh
uv sync --locked
uv run ruff check .
uv run pytest -q
```

浏览器集成测试使用本地模拟页面，需要 Chrome 或 Playwright Chromium，无需真实账号。
