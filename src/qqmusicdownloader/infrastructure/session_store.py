"""在系统凭据库中保存单个账号，不使用明文文件回退。"""

from __future__ import annotations

import sys

from keyring.backend import KeyringBackend

SERVICE = "qqmusicdownloader"
ACCOUNT = "web-session"


def _system_backend() -> KeyringBackend:
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        from keyring.backends.SecretService import Keyring

    return Keyring()


class SessionStore:
    def __init__(self) -> None:
        self.backend = _system_backend()

    def load(self) -> str | None:
        return self.backend.get_password(SERVICE, ACCOUNT)

    def save(self, header: str) -> None:
        self.backend.set_password(SERVICE, ACCOUNT, header)

    def clear(self) -> None:
        if self.load():
            self.backend.delete_password(SERVICE, ACCOUNT)
