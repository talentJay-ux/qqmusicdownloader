import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from qqmusicdownloader.infrastructure.browser_login import (
    LoginError,
    music_cookie,
    wait_for_login,
)
from qqmusicdownloader.infrastructure.qq_music_api import MUSIC_API_URL, QQMusicAPI


def field(name, value, domain=".qq.com"):
    return {"domain": domain, "name": name, "value": value}


SESSION = [field("wxuin", "123456"), field("qqmusic_key", "test-key")]


def test_cookie_scope_and_domain_precedence():
    fields = [
        field("qqmusic_key", "specific", ".y.qq.com"),
        *SESSION,
        field("uin", "other", "example.org"),
        field("skey", "unrelated"),
        field("psrf_qqaccess_token", "other-token"),
        field("wxunionid", "tracking"),
        field("qm_keyst", "bad; injected=value"),
    ]
    assert set(music_cookie(fields).split("; ")) == {
        "wxuin=123456",
        "qqmusic_key=specific",
    }
    assert not music_cookie([field("uin", "123456")])
    assert not music_cookie([field("qm_keyst", "test-key")])
    assert not music_cookie([field("uin", "0"), field("qm_keyst", "test-key")])
    assert music_cookie([field("uin", "o123456"), field("qm_keyst", "test-key")])


def test_id_not_parsed_from_unrelated_cookie():
    assert QQMusicAPI("otheruin=999; wxuin=123")._uin == "123"
    assert QQMusicAPI("uin=o456; wxuin=0")._uin == "456"


@pytest.mark.asyncio
async def test_wait_validates_only_music_session(monkeypatch):
    context = Mock()
    context.cookies = AsyncMock(
        side_effect=[[], SESSION, SESSION + [field("qm_keyst", "updated")]]
    )
    context.pages = [Mock()]
    check = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(QQMusicAPI, "validate_cookie", check)
    header = await wait_for_login(context, interval=0)
    assert "qm_keyst=updated" in header
    assert check.await_count == 2
    context.cookies.assert_awaited_with(MUSIC_API_URL)


@pytest.mark.asyncio
async def test_wait_cancel_and_timeout():
    context = Mock(pages=[])
    with pytest.raises(LoginError, match="取消"):
        await wait_for_login(context)
    context.pages = [Mock()]
    context.cookies = AsyncMock(return_value=[])
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(wait_for_login(context), timeout=0.01)


@pytest.mark.asyncio
async def test_validate_checks_login_not_public_search(monkeypatch):
    call = AsyncMock(
        return_value={"code": 0, "req_1": {"code": 0, "data": {"body": {}}}}
    )
    monkeypatch.setattr(QQMusicAPI, "_call_musics", call)
    assert not await QQMusicAPI("").validate_cookie()
    call.assert_not_called()
    api = QQMusicAPI("wxuin=100; qqmusic_key=stub")
    assert not await api.validate_cookie()
    request = call.await_args.args[0]["req_1"]
    assert request["method"] == "GetLoginUserInfo"
    call.return_value = {"code": 0, "req_1": {"code": 1000}}
    assert not await api.validate_cookie()


@pytest.mark.asyncio
async def test_liked_pagination_is_scoped_to_account(monkeypatch):
    def page(title):
        return {
            "code": 0,
            "req_1": {
                "code": 0,
                "data": {
                    "code": 0,
                    "dirinfo": {"owndir": 1},
                    "total_song_num": 2,
                    "songlist": [{"title": title, "singer": [{"name": "测试"}]}],
                },
            },
        }

    calls = AsyncMock(side_effect=[page("A"), page("B")])
    monkeypatch.setattr(QQMusicAPI, "_call_musics", calls)
    songs = await QQMusicAPI("uin=1; qqmusic_key=test").liked_songs()
    assert [s["name"] for s in songs] == ["A", "B"]
    params = [c.args[0]["req_1"]["param"] for c in calls.await_args_list]
    assert [p["song_begin"] for p in params] == [0, 1]
    assert all(p["dirid"] == 201 and "host_uin" not in p for p in params)


def test_only_api_headers_receive_cookie():
    api = QQMusicAPI("uin=1; qqmusic_key=private")
    assert "cookie" not in {k.lower() for k in api.headers}
    assert api._build_musics_headers()["cookie"] == api.cookie
