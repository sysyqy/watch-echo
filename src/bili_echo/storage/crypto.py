"""本地凭据与密钥对称加密模块（纯本地 Fernet 保护，绝不落明文）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class LocalVault:
    """使用本地随机对称密钥加解密敏感配置（B站会话、AI API Key）。"""

    def __init__(self, key_path: Path) -> None:
        self.key_path = key_path

    def _load_or_create_key(self) -> bytes:
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        if self.key_path.exists():
            return self.key_path.read_bytes().strip()
        key = Fernet.generate_key()
        tmp_path = self.key_path.with_suffix(".tmp")
        tmp_path.write_bytes(key)
        os.replace(tmp_path, self.key_path)
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass
        return key

    def _fernet(self) -> Fernet:
        return Fernet(self._load_or_create_key())

    def save_json(self, target_path: Path, payload: dict[str, Any]) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        encrypted = self._fernet().encrypt(raw)
        tmp_path = target_path.with_suffix(".tmp")
        tmp_path.write_bytes(encrypted)
        os.replace(tmp_path, target_path)
        try:
            os.chmod(target_path, 0o600)
        except OSError:
            pass

    def load_json(self, target_path: Path) -> dict[str, Any] | None:
        if not target_path.exists():
            return None
        try:
            decrypted = self._fernet().decrypt(target_path.read_bytes())
            data = json.loads(decrypted.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except (InvalidToken, ValueError, OSError):
            return None

    def delete(self, target_path: Path) -> None:
        if target_path.exists():
            target_path.unlink()
