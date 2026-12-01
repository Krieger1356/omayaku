"""OmaYaku — Omarchy-native English <-> Japanese translator with offline Kanji lookup."""

from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"
APP_ID = "io.github.krieger1356.omayaku"
APP_NAME = "OmaYaku"


def get_project_root() -> Path:
    """Resolve root directory containing data/kanjidic.db."""
    pkg_dir = Path(__file__).resolve().parent
    candidates = [
        pkg_dir.parent,
        Path.home() / ".local" / "share" / "omayaku",
        Path.home() / ".config" / "omarchy" / "plugins" / APP_ID,
    ]
    for candidate in candidates:
        if (candidate / "data" / "kanjidic.db").exists():
            return candidate
    return pkg_dir.parent


def get_kanjidic_path() -> Path:
    return get_project_root() / "data" / "kanjidic.db"
