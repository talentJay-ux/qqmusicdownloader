"""用本机浏览器和离线测试页验证登录全过程，不访问真实账号。"""

from unittest.mock import AsyncMock

import pytest
from playwright.async_api import Browser, Error

from qqmusicdownloader.infrastructure import browser_login as auth


@pytest.mark.asyncio
async def test_offline_login_window(monkeypatch):
    original_new_context = Browser.new_context
    opened = []

    async def headless(chromium):
        try:
            browser = await chromium.launch(headless=True, channel="chrome")
        except Error:
            browser = await chromium.launch(headless=True)
        opened.append(browser)
        return browser

    async def new_context(browser, **kwargs):
        context = await original_new_context(browser, **kwargs)

        async def offline_page(route):
            if route.request.url != auth.PROFILE_URL:
                return await route.abort()
            await route.fulfill(
                content_type="text/html; charset=utf-8",
                body="""
                    <button onclick="login()">立即登录</button>
                    <script>
                    function login() {
                      document.cookie = 'wxuin=12345; Domain=.qq.com; Path=/; Secure';
                      document.cookie = 'qqmusic_key=sample; Domain=.qq.com; Path=/; Secure';
                      document.cookie = 'other=value; Domain=.qq.com; Path=/; Secure';
                    }
                    </script>
                """,
            )

        await context.route("**/*", offline_page)
        return context

    monkeypatch.setattr(auth, "_launch", headless)
    monkeypatch.setattr(Browser, "new_context", new_context)
    validate = AsyncMock(return_value=True)
    monkeypatch.setattr(auth.QQMusicAPI, "validate_cookie", validate)
    result = await auth.browser_login(timeout=5)
    assert set(result.split("; ")) == {"wxuin=12345", "qqmusic_key=sample"}
    validate.assert_awaited_once()
    assert not opened[0].is_connected()
