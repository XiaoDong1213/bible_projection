"""圣经版本（多译本数据库）扫描与切换辅助。

一个版本 = 一个 SQLite 数据库文件。仅扫描安装包内置的 resources/，
不支持用户自行添加译本。
显示名优先读库内 metadata 表的 name，缺省用文件名。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .paths import resource_dir

_DEFAULT_FILE = "和合本.db"

_METADATA_NAMES = ("name", "version", "版本", "名称", "shortname")


def resolve_bible_path(filename: str) -> Path | None:
    """按文件名解析内置 resources 中的版本路径。"""
    name = str(filename or "").strip()
    if not name:
        return None
    candidate = resource_dir() / name
    if candidate.is_file():
        return candidate
    return None


def _probe_bible_name(path: Path) -> str:
    """读 metadata 表里的版本名；失败则退回文件名。"""
    stem = path.stem
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(metadata)")]
            if "name" in {c.lower() for c in columns} and "value" in {
                c.lower() for c in columns
            }:
                for key in _METADATA_NAMES:
                    row = conn.execute(
                        "SELECT value FROM metadata WHERE lower(name)=lower(?) LIMIT 1",
                        (key,),
                    ).fetchone()
                    if row and str(row[0] or "").strip():
                        return str(row[0]).strip()
        finally:
            conn.close()
    except sqlite3.Error:
        pass
    return stem


def available_bible_versions() -> list[dict]:
    """扫描内置版本：[{name, file, path, builtin}]，和合本排最前。"""
    versions: list[dict] = []
    seen: set[str] = set()

    for path in sorted(resource_dir().glob("*.db")):
        if not path.is_file() or path.name in seen:
            continue
        seen.add(path.name)
        versions.append(
            {
                "name": _probe_bible_name(path),
                "file": path.name,
                "path": path,
                "builtin": True,
            }
        )
    # 和合本排最前
    versions.sort(key=lambda v: (v["file"] != _DEFAULT_FILE, v["file"]))
    return versions
