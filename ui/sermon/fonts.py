"""讲篇字体列表：一处维护显示名与真实族名。

属性面板、浮动格式条共用。列表显示中文名，itemData 存系统族名。
英文别名若已有对应中文族，只保留中文一条。
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QComboBox

# 系统族名 → 中文显示名（带字重后缀时保留后缀）
_FONT_DISPLAY_NAMES = {
    "Alibaba PuHuiTi 3.0": "阿里巴巴普惠体 3.0",
    "Alibaba PuHuiTi": "阿里巴巴普惠体",
    "Microsoft YaHei": "微软雅黑",
    "Microsoft YaHei UI": "微软雅黑 UI",
    "SimHei": "黑体",
    "SimSun": "宋体",
    "NSimSun": "新宋体",
    "KaiTi": "楷体",
    "FangSong": "仿宋",
    "DengXian": "等线",
    "Microsoft JhengHei": "微软正黑体",
    "Microsoft JhengHei UI": "微软正黑体 UI",
    "Source Han Sans SC": "思源黑体",
    "Source Han Serif SC": "思源宋体",
    "Noto Sans CJK SC": "思源黑体",
    "Noto Serif CJK SC": "思源宋体",
    "PingFang SC": "苹方",
    "STHeiti": "华文黑体",
    "STSong": "华文宋体",
    "STKaiti": "华文楷体",
    "STFangsong": "华文仿宋",
    "LiSu": "隶书",
    "YouYuan": "幼圆",
    "FangZheng": "方正",
}

# 置顶常用字体：中文族名优先，避免英文别名先占坑
_PREFERRED = (
    "微软雅黑",
    "Microsoft YaHei",
    "宋体",
    "SimSun",
    "黑体",
    "SimHei",
    "楷体",
    "KaiTi",
    "仿宋",
    "FangSong",
    "Arial",
    "Times New Roman",
)

_families_cache: list[str] | None = None


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def display_font_name(family: str) -> str:
    """中文优先显示；含字重后缀时保留后缀（如 65 Medium）。"""
    if not family:
        return family
    base = family.strip()
    # 已是中文族名则原样
    if _has_cjk(base):
        return base
    for en, zh in _FONT_DISPLAY_NAMES.items():
        if base == en:
            return zh
        if base.startswith(en + " "):
            return zh + base[len(en) :]
    return base


def installed_families() -> list[str]:
    global _families_cache
    if _families_cache is None:
        try:
            _families_cache = list(QFontDatabase.families())
        except Exception:
            _families_cache = []
        if not _families_cache:
            _families_cache = ["微软雅黑", "黑体", "宋体", "Arial"]
    return _families_cache


def clear_font_list_cache() -> None:
    """清空字体列表缓存，字体加载完成后调用可重新枚举。"""
    global _families_cache
    _families_cache = None


def populate_font_combo(combo: QComboBox) -> None:
    """填充字体下拉：显示中文名，UserRole 存真实族名；英文别名不重复列出。"""
    families = installed_families()
    family_set = set(families)
    seen_real: set[str] = set()
    seen_display: set[str] = set()
    combo.clear()

    def _add(real: str) -> None:
        disp = display_font_name(real)
        if real in seen_real or disp in seen_display:
            return
        # 英文别名且系统已有对应中文族 → 只留中文那条
        if disp != real and disp in family_set:
            return
        # 映射后的中文名已进列表（例如先加了「微软雅黑」）→ 跳过 Microsoft YaHei
        if disp in seen_display:
            return
        combo.addItem(disp, real)
        # item 带 tooltip：列表项被 ElideRight 截断时，悬停能看到完整字体名
        tip = disp if disp == real else f"{disp}\n系统族名：{real}"
        combo.setItemData(combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        seen_real.add(real)
        seen_display.add(disp)

    # 先中文族 / 常用，再其余；保证中文优先占坑
    preferred_first = [p for p in _PREFERRED if p in family_set]
    cjk_rest = sorted(
        (f for f in families if _has_cjk(f) and f not in preferred_first),
        key=lambda s: display_font_name(s).casefold(),
    )
    en_rest = sorted(
        (f for f in families if not _has_cjk(f) and f not in preferred_first),
        key=lambda s: display_font_name(s).casefold(),
    )
    for fam in preferred_first + cjk_rest + en_rest:
        _add(fam)


def font_combo_family(combo: QComboBox, fallback: str = "微软雅黑") -> str:
    """取当前选中的真实族名。"""
    data = combo.currentData(Qt.ItemDataRole.UserRole)
    if data:
        return str(data)
    text = (combo.currentText() or "").strip()
    return text or fallback


def set_font_combo_family(combo: QComboBox, family: str) -> None:
    """按真实族名选中项；列表里没有则补一条。"""
    fam = (family or "").strip() or "微软雅黑"
    for i in range(combo.count()):
        if str(combo.itemData(i, Qt.ItemDataRole.UserRole) or "") == fam:
            combo.setCurrentIndex(i)
            return
    # 显示名碰巧等于族名（或旧数据）
    idx = combo.findText(display_font_name(fam))
    if idx >= 0:
        combo.setCurrentIndex(idx)
        return
    idx = combo.findText(fam)
    if idx >= 0:
        combo.setCurrentIndex(idx)
        return
    combo.addItem(display_font_name(fam), fam)
    combo.setCurrentIndex(combo.count() - 1)
