"""利用者データの置き場（%LOCALAPPDATA%\\SRIMStudio）。"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "SRIM Studio"
APP_DIR_NAME = "SRIMStudio"


def local_appdata() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base)


def app_dir() -> Path:
    """%LOCALAPPDATA%\\SRIMStudio"""
    return local_appdata() / APP_DIR_NAME
