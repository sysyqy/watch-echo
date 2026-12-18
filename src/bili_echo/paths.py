"""本地路径解析模块：兼容源码运行、Docker 与 PyInstaller 绿色打包，按类隔离本地档案。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    root_dir: Path
    data_dir: Path
    history_dir: Path
    ai_notes_dir: Path
    notes_md_dir: Path
    backups_dir: Path
    logs_dir: Path
    exports_dir: Path
    covers_cache_dir: Path
    sessions_dir: Path
    static_dir: Path
    extension_dir: Path
    db_path: Path
    key_path: Path
    cred_path: Path
    ai_config_path: Path

    def ensure_runtime_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self.ai_notes_dir.mkdir(parents=True, exist_ok=True)
        self.notes_md_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self.covers_cache_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)


def resolve_paths(data_dir_override: str | Path | None = None) -> AppPaths:
    """根据运行环境解析项目根、数据目录与静态前端目录。"""
    if getattr(sys, "frozen", False):
        # PyInstaller --onedir 模式：exe 同级放 data/logs/exports，内部资源在 _MEIPASS
        exe_dir = Path(sys.executable).resolve().parent
        bundle_dir = Path(getattr(sys, "_MEIPASS", exe_dir))
        root_dir = exe_dir
        static_dir = bundle_dir / "bili_echo" / "static"
        if not static_dir.exists():
            static_dir = exe_dir / "static"
    else:
        package_dir = Path(__file__).resolve().parent
        root_dir = package_dir.parent.parent
        static_dir = package_dir / "static"

    env_data = os.environ.get("BILI_ECHO_DATA_DIR")
    if data_dir_override is not None:
        data_dir = Path(data_dir_override).resolve()
    elif env_data:
        data_dir = Path(env_data).resolve()
    else:
        data_dir = root_dir / "data"

    logs_dir = Path(os.environ.get("BILI_ECHO_LOGS_DIR", str(root_dir / "logs"))).resolve()
    exports_dir = Path(os.environ.get("BILI_ECHO_EXPORTS_DIR", str(root_dir / "exports"))).resolve()

    # 优先使用 watch_echo.db，若旧版 bili_echo.db 存在则无缝沿用，确保数据零丢失
    watch_db = data_dir / "watch_echo.db"
    legacy_db = data_dir / "bili_echo.db"
    db_path = watch_db if (watch_db.exists() or not legacy_db.exists()) else legacy_db

    return AppPaths(
        root_dir=root_dir,
        data_dir=data_dir,
        history_dir=data_dir / "history",
        ai_notes_dir=data_dir / "ai_notes",
        notes_md_dir=data_dir / "notes_md",
        backups_dir=data_dir / "backups",
        logs_dir=logs_dir,
        exports_dir=exports_dir,
        covers_cache_dir=data_dir / "cache" / "covers",
        sessions_dir=data_dir / "sessions",
        static_dir=static_dir,
        extension_dir=root_dir / "extension",
        db_path=db_path,
        key_path=data_dir / ".local_key",
        cred_path=data_dir / "credentials.enc",
        ai_config_path=data_dir / "ai_config.enc",
    )
