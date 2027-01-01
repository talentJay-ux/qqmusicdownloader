"""用独立的临时浏览器会话登录 QQ 音乐。"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable, Mapping
from urllib.parse import urlsplit

from playwright.async_api import Browser, BrowserContext, BrowserType, async_playwright
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from .qq_music_api import MUSIC_API_URL, QQMusicAPI

PROFILE_URL = "https://y.qq.com/n/ryqq/profile"
_COOKIE_NAMES = {
    "uin",
    "wxuin",
    "qm_keyst",
    "qqmusic_key",
    "login_type",
    "tmeLoginType",
}
_DOMAINS = {"qq.com", "y.qq.com", "u6.y.qq.com"}


class LoginError(Exception):
    """可直接向用户显示的登录提示。"""


def music_cookie(cookies: Iterable[Mapping]) -> str:
    """只选择适用于音乐 API 的会话字段，优先使用更具体的域名。"""
    fields = {}
    for item in sorted(cookies, key=lambda c: len(c["domain"])):
        name, value = item["name"], item["value"]
        if (
            item["domain"].lstrip(".") in _DOMAINS
            and name in _COOKIE_NAMES
            and re.fullmatch(r"[!-:<-~]+", value)
        ):
            fields[name] = value

    if not (fields.get("qqmusic_key") or fields.get("qm_keyst")):
        return ""
    if not any(
        re.fullmatch(r"[oO]?0*[1-9][0-9]*", fields.get(k, "")) for k in ("wxuin", "uin")
    ):
        return ""
    return "; ".join(f"{key}={value}" for key, value in fields.items())


async def wait_for_login(context: BrowserContext, interval: float = 1) -> str:
    """等待登录完成，避免在半成品会话上频繁调用用户接口。"""
    previous = ""
    retry_at = 0.0
    loop = asyncio.get_running_loop()
    while context.pages:
        header = music_cookie(await context.cookies(MUSIC_API_URL))
        if header and (header != previous or loop.time() >= retry_at):
            if await QQMusicAPI(header).validate_cookie():
                return header
            previous = header
            retry_at = loop.time() + 10
        await asyncio.sleep(interval)
    raise LoginError("已取消登录。")


async def _launch(chromium: BrowserType) -> Browser:
    for channel in ("chrome", "msedge", None):
        try:
            return await chromium.launch(channel=channel, headless=False)
        except PlaywrightError:
            continue
    raise LoginError(
        "无法打开浏览器。请安装 Chrome、Edge 或运行 uv run playwright install chromium。"
    )


async def browser_login(timeout: int = 300) -> str:
    """打开官网供用户操作，浏览器关闭后不保留登录页面和历史。"""
    try:
        async with async_playwright() as pw:
            browser = await _launch(pw.chromium)
            try:
                context = await browser.new_context(accept_downloads=False)
                page = await context.new_page()
                await page.goto(PROFILE_URL, wait_until="domcontentloaded")
                address = urlsplit(page.url)
                if address.scheme != "https" or address.hostname != "y.qq.com":
                    raise LoginError("未能打开 QQ 音乐官网，请检查网络。")
                try:
                    await page.get_by_text("立即登录", exact=True).first.click(
                        timeout=4000
                    )
                except PlaywrightTimeout:
                    # 官网改版或已显示登录弹窗时，仍可手动点击。
                    pass
                async with asyncio.timeout(timeout):
                    return await wait_for_login(context)
            finally:
                await browser.close()
    except (TimeoutError, PlaywrightTimeout):
        raise LoginError("登录超时，请检查网络并重新运行 login。") from None
    except PlaywrightError:
        raise LoginError("登录窗口已关闭或官网加载失败，请重新运行 login。") from None
