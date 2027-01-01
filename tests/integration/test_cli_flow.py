import asyncio
from pathlib import Path
from typing import Any

import pytest
from qqmusicdownloader.services import DownloadService
from qqmusicdownloader import cli
from unittest.mock import Mock, AsyncMock


class FakeDownloadService:
    def __init__(self, base_dir: Path) -> None:
        self._path = base_dir
        self.global_pause_event = asyncio.Event()
        self.global_pause_event.set()
        self.current_songs: list[dict[str, Any]] = []
        self.search_calls: list[str] = []
        self.download_calls: list[tuple[str, int]] = []
        self.set_path_calls: list[Path] = []
        self.validate_called = False

    async def validate_cookie(self) -> bool:
        self.validate_called = True
        return True

    async def search(self, keyword: str) -> list[dict[str, Any]]:
        self.search_calls.append(keyword)
        songs = [
            {
                "name": "测试歌曲",
                "singer": "测试歌手",
                "album": "测试专辑",
                "songmid": "mid123",
                "media_mid": "media123",
                "interval": 180,
                "size": {},
            },
            {
                "name": "第二首",
                "singer": "歌手",
                "album": "专辑",
                "songmid": "mid456",
                "media_mid": "media456",
                "interval": 200,
                "size": {},
            },
        ]
        self.current_songs = songs
        return songs

    def get_download_path(self) -> str:
        return str(self._path)

    def set_download_path(self, base_dir: Path) -> None:
        self.set_path_calls.append(base_dir)
        self._path = base_dir

    async def download_song(self, song: dict[str, Any], quality: int, **_: Any) -> bool:
        self.download_calls.append((song["songmid"], quality))
        return True


@pytest.mark.asyncio
async def test_login_search_select_logout(tmp_path, monkeypatch, capsys):
    fake = FakeDownloadService(tmp_path)
    store = Mock()
    store.load.side_effect = lambda: store.save.call_args.args[0]
    monkeypatch.setattr(cli, "SessionStore", lambda: store)
    login = AsyncMock(return_value="qqmusic_key=private-session")
    monkeypatch.setattr(cli, "browser_login", login)
    factory = Mock(return_value=fake)
    monkeypatch.setattr(DownloadService, "from_cookie", factory)
    assert await cli.run(["login"]) == 0
    store.save.assert_called_once_with("qqmusic_key=private-session")
    assert await cli.run(["status"]) == 0
    assert (
        await cli.run(["search", "爱错", "--download", "1", "--output", str(tmp_path)])
        == 0
    )
    factory.assert_called_with("qqmusic_key=private-session")
    assert fake.validate_called
    assert fake.set_path_calls == [tmp_path]
    assert fake.search_calls == ["爱错"]
    assert len(fake.current_songs) == 2
    assert fake.download_calls == [("mid123", 1)]
    assert await cli.run(["logout"]) == 0
    store.clear.assert_called_once()
    login.assert_awaited_once()
    out, err = capsys.readouterr()
    assert "完成" in out and "第二首" in out
    assert "private-session" not in out + err


@pytest.mark.asyncio
async def test_cancelled_login_preserves_existing_session(monkeypatch, capsys):
    store = Mock()
    monkeypatch.setattr(cli, "SessionStore", lambda: store)
    monkeypatch.setattr(
        cli, "browser_login", AsyncMock(side_effect=cli.LoginError("已取消登录"))
    )
    assert await cli.run(["login"]) == 1
    store.save.assert_not_called()
    store.clear.assert_not_called()
    assert "已取消登录" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_expired_session_does_not_run_command(monkeypatch, capsys):
    store = Mock()
    store.load.return_value = "secret-test-marker"
    monkeypatch.setattr(cli, "SessionStore", lambda: store)
    fake = AsyncMock()
    fake.validate_cookie.return_value = False
    monkeypatch.setattr(DownloadService, "from_cookie", Mock(return_value=fake))
    assert await cli.run(["liked"]) == 1
    fake.liked.assert_not_awaited()
    out, err = capsys.readouterr()
    assert "login" in err and "secret-test-marker" not in out + err


@pytest.mark.asyncio
async def test_invalid_selection_is_atomic(monkeypatch, tmp_path):
    fake = FakeDownloadService(tmp_path)
    monkeypatch.setattr(DownloadService, "from_cookie", Mock(return_value=fake))
    monkeypatch.setattr(cli, "SessionStore", Mock())
    assert await cli.run(["search", "爱错", "--download", "1", "3"]) == 1
    assert not fake.download_calls


@pytest.mark.asyncio
async def test_locked_keychain_does_not_print_session(monkeypatch, capsys):
    store = Mock()
    store.load.return_value = None
    store.save.side_effect = RuntimeError("secret-test-marker")
    monkeypatch.setattr(cli, "SessionStore", lambda: store)
    monkeypatch.setattr(
        cli, "browser_login", AsyncMock(return_value="secret-test-marker")
    )
    assert await cli.run([]) == 1
    out, err = capsys.readouterr()
    assert "凭据库" in err and "secret-test-marker" not in out + err
    store.clear.assert_not_called()
