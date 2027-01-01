"""QQ 音乐命令行入口。"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
from pathlib import Path

from qqmusicdownloader.infrastructure.browser_login import LoginError, browser_login
from qqmusicdownloader.infrastructure.session_store import SessionStore
from qqmusicdownloader.services import DownloadService

QUALITY = {"128": 1, "320": 2, "flac": 3}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="qqmusicdownloader",
        description="在 QQ 音乐官网登录，查询收藏或搜索歌曲。首次运行可直接登录。",
    )
    commands = root.add_subparsers(dest="command", title="命令")
    commands.add_parser("login", help="在独立浏览器窗口登录或切换账号")
    commands.add_parser("status", help="验证已保存的会话")
    commands.add_parser("logout", help="清除本机保存的会话")
    formats = commands.add_parser("formats", help="查看歌曲的音质、格式和文件大小")
    formats.add_argument("keyword", help="歌曲名，可带歌手")
    formats.add_argument("--index", type=int, default=1, help="搜索结果的序号，默认 1")
    for name, description in (
        ("search", "按关键词搜索"),
        ("liked", "列出我的收藏"),
        ("album", "列出歌手的专辑和专辑曲目"),
    ):
        command = commands.add_parser(name, help=description)
        if name == "search":
            command.add_argument("keyword", help="歌曲名、歌手或专辑")
        if name == "album":
            command.add_argument("singer", help="歌手名")
            command.add_argument("--index", type=int, help="专辑序号；给出后列出曲目")
        command.add_argument(
            "--download",
            type=int,
            nargs="+",
            metavar="N",
            help="选择结果序号，从 1 开始",
        )
        command.add_argument(
            "--output", type=Path, help="输出目录，默认 ~/Desktop/QQMusic"
        )
        command.add_argument(
            "--quality", choices=QUALITY, default="128", help="音质，默认 128"
        )
    return root


def _error(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def _single_line(text: str) -> str:
    return "".join(c if c.isprintable() else " " for c in text)


async def run(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        store = SessionStore()
        if args.command == "logout":
            store.clear()
            print("已清除本机登录会话。")
            return 0

        if not shutil.which("node"):
            return _error("验证登录需要 Node.js，请安装后重试。")
        header = None if args.command == "login" else store.load()
        if args.command == "login" or (not args.command and not header):
            print(
                "请在打开的 QQ 音乐官网用微信或 QQ 登录。验证后会话将保存到系统凭据库。",
                flush=True,
            )
            header = await browser_login()
            store.save(header)
            print("登录成功。运行 qqmusicdownloader liked 查看「我喜欢」。")
            return 0
    except LoginError as exc:
        return _error(str(exc))
    except Exception:
        return _error("无法访问系统凭据库。请检查钥匙串或 Secret Service 是否已解锁。")

    if not header:
        return _error("尚未登录，请运行 qqmusicdownloader login。")
    service = DownloadService.from_cookie(header)
    if not await service.validate_cookie():
        return _error(
            "未能验证登录。请检查网络，或运行 qqmusicdownloader login 重新登录。"
        )
    if args.command in (None, "status"):
        print("已登录 QQ 音乐。运行 qqmusicdownloader liked 查看「我喜欢」。")
        return 0

    if args.command == "album":
        if args.download and args.index is None:
            return _error("下载前请用 --index 选定一张专辑。")
        singer = await service.find_singer(args.singer)
        if not singer:
            return _error(f"没有找到歌手：{args.singer}")
        albums = await service.singer_albums(singer["mid"])
        if args.index is None:
            for i, album in enumerate(albums, 1):
                print(
                    _single_line(
                        f"{i:>3}. {album['date']}  {album['name']}  ·  {album['type']}"
                    )
                )
            print(f"{singer['name']}：共 {len(albums)} 张")
            return 0
        if not 1 <= args.index <= len(albums):
            return _error(f"共 {len(albums)} 张专辑，没有第 {args.index} 张。")
        album = albums[args.index - 1]
        print(_single_line(f"{singer['name']}《{album['name']}》{album['date']}"))
        songs = await service.album_songs(album["mid"])
    elif args.command == "liked":
        songs = await service.liked()
    else:
        songs = await service.search(args.keyword)
    if args.command == "formats":
        if not 1 <= args.index <= len(songs):
            return _error(f"共 {len(songs)} 条结果，没有第 {args.index} 条。")
        song = songs[args.index - 1]
        minutes, seconds = divmod(song["interval"], 60)
        print(
            _single_line(
                f"{song['name']} — {song['singer']} · {song['album']} · {minutes}:{seconds:02d}"
            )
        )
        for label, size in song["formats"].items():
            print(f"{label:<15} {size / 1048576:>7.2f} MiB")
        if not song["formats"]:
            print("曲库未提供已标明格式的文件大小。")
        if extra := song["other_sizes"]:
            print(
                f"另有 {len(extra)} 个未标明格式的大小记录，最大 {max(extra) / 1048576:.2f} MiB。"
            )
        print("以上为曲库信息，未检查播放或下载权限。")
        return 0

    for i, song in enumerate(songs, 1):
        print(
            _single_line(
                f"{i:>3}. {song['name']} — {song['singer']}  ·  {song['album']}"
            )
        )
    print(f"共 {len(songs)} 首")
    if not args.download:
        return 0
    if any(i < 1 or i > len(songs) for i in args.download):
        return _error("所选序号超出范围，未开始下载。")
    if args.output:
        service.set_download_path(args.output)
    failures = 0
    for i in dict.fromkeys(args.download):
        ok = await service.download_song(songs[i - 1], QUALITY[args.quality])
        print(f"{i}. {'完成' if ok else '失败'}")
        if not ok:
            failures += 1
    return int(bool(failures))


def main() -> None:
    try:
        code = asyncio.run(run())
    except KeyboardInterrupt:
        code = _error("已取消。")
    except Exception as exc:
        code = _error(
            f"操作失败（{type(exc).__name__}），请检查网络、账号状态和输出目录。"
        )
    raise SystemExit(code)
