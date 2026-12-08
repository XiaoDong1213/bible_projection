"""讲篇文本排版（编辑画布与放映舞台共用，避免循环导入）。"""

from __future__ import annotations

import json
import logging
import re

from PyQt6.QtCore import Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PyQt6.QtWidgets import QGraphicsTextItem

logger = logging.getLogger(__name__)

TEXT_PLACEHOLDERS = frozenset({"在此输入", "双击编辑文字"})
# 旧版多色 HTML（仍可读）；新导入用 bp-runs
RICH_HTML_MARK = "<!--bp-html-->"
RICH_RUNS_MARK = "<!--bp-runs-->"

_FALLBACK_FAMILIES = (
    "微软雅黑",
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "黑体",
    "SimHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Arial",
)

# 中文字体名 → 系统注册的英文族名。PPT 里常写中文名，而系统字体文件
# 注册的是英文名（如「阿里巴巴普惠体 3.0」实际族名为「Alibaba PuHuiTi 3.0」），
# 不做映射会误判为"未安装"、替换成微软雅黑。
_FAMILY_ALIASES = {
    "阿里巴巴普惠体": "Alibaba PuHuiTi",
    "阿里巴巴普惠体3.0": "Alibaba PuHuiTi 3.0",
    "阿里巴巴普惠体 3.0": "Alibaba PuHuiTi 3.0",
    "阿里普惠体": "Alibaba PuHuiTi",
    "微软雅黑": "Microsoft YaHei",
    "黑体": "SimHei",
    "宋体": "SimSun",
    "仿宋": "FangSong",
    "楷体": "KaiTi",
    "思源黑体": "Source Han Sans SC",
    "苹方": "PingFang SC",
}

# 长 token 在前，避免 ExtraBold 被 Bold 抢先
_WEIGHT_TOKENS: tuple[tuple[str, QFont.Weight], ...] = (
    ("extralight", QFont.Weight.ExtraLight),
    ("ultralight", QFont.Weight.ExtraLight),
    ("semibold", QFont.Weight.DemiBold),
    ("demibold", QFont.Weight.DemiBold),
    ("extrabold", QFont.Weight.ExtraBold),
    ("ultrabold", QFont.Weight.ExtraBold),
    ("light", QFont.Weight.Light),
    ("thin", QFont.Weight.Thin),
    ("medium", QFont.Weight.Medium),
    ("heavy", QFont.Weight.Black),
    ("black", QFont.Weight.Black),
    ("bold", QFont.Weight.Bold),
    ("regular", QFont.Weight.Normal),
)


def is_text_placeholder(text: str | None) -> bool:
    raw = text or ""
    if raw.startswith(RICH_RUNS_MARK):
        try:
            runs = json.loads(raw[len(RICH_RUNS_MARK) :])
            plain = "".join(str(r.get("t", "")) for r in runs if isinstance(r, dict))
        except (json.JSONDecodeError, TypeError):
            plain = ""
        return plain.strip() in TEXT_PLACEHOLDERS
    if raw.startswith(RICH_HTML_MARK):
        from re import sub

        plain = sub(r"<[^>]+>", "", raw[len(RICH_HTML_MARK) :])
        return plain.strip() in TEXT_PLACEHOLDERS
    return raw.strip() in TEXT_PLACEHOLDERS


def is_rich_runs(text: str | None) -> bool:
    return (text or "").startswith(RICH_RUNS_MARK)


def is_rich_html(text: str | None) -> bool:
    return (text or "").startswith(RICH_HTML_MARK)


def parse_rich_runs(text: str | None) -> list[tuple[str, str]]:
    """返回 [(text, #RRGGBB), ...]（兼容旧调用）。

    c 可能缺省（继承整框颜色），此时用占位色，避免 KeyError。
    """
    return [(r.get("t", ""), str(r.get("c") or "#FFFFFF")) for r in parse_rich_runs_ex(text)]


def parse_rich_runs_ex(text: str | None) -> list[dict]:
    """返回完整 run 列表，每项含 t/c 及可选 f/s/b/i。

    f=字体名, s=字号(px), b=粗体, i=斜体, c=颜色。
    缺字段表示"继承整框 ElementStyle"。旧格式 {t,c} 天然兼容。
    """
    raw = text or ""
    if not raw.startswith(RICH_RUNS_MARK):
        return []
    try:
        data = json.loads(raw[len(RICH_RUNS_MARK) :])
    except (json.JSONDecodeError, TypeError):
        return []
    out: list[dict] = []
    if not isinstance(data, list):
        return out
    for item in data:
        if not isinstance(item, dict):
            continue
        t = str(item.get("t", ""))
        if t == "":
            continue
        run: dict = {"t": t}
        c = item.get("c")
        if c:
            cs = str(c)
            if not cs.startswith("#"):
                cs = f"#{cs}"
            run["c"] = cs.upper() if len(cs) == 7 else cs
        if item.get("f"):
            run["f"] = str(item["f"])
        if item.get("s") is not None:
            try:
                run["s"] = int(item["s"])
            except (TypeError, ValueError):
                pass
        if item.get("b") is not None:
            run["b"] = bool(item["b"])
        if item.get("i") is not None:
            run["i"] = bool(item["i"])
        out.append(run)
    return out


def encode_rich_runs_ex(runs: list[dict]) -> str:
    """把完整 run 列表编码；只保留非继承字段以减小体积。"""
    payload: list[dict] = []
    for r in runs:
        t = str(r.get("t", ""))
        if t == "":
            continue
        item: dict = {"t": t}
        for key in ("c", "f", "s", "b", "i"):
            if key in r and r[key] not in (None, ""):
                item[key] = r[key]
        payload.append(item)
    return RICH_RUNS_MARK + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def encode_rich_runs(runs: list[tuple[str, str]]) -> str:
    """兼容旧接口：[(text, color), ...]。"""
    return encode_rich_runs_ex([{"t": t, "c": c} for t, c in runs if t != ""])


def document_to_rich_runs(document) -> list[dict]:
    """从 QTextDocument 提取逐 run 格式，用于编辑后写回 bp-runs。

    按 charFormat 分段：字体/字号/粗斜体/颜色任一不同就切一个 run。
    """
    out: list[dict] = []
    if document is None:
        return out
    block = document.begin()
    first_block = True
    while block.isValid():
        if not first_block:
            out.append({"t": "\n"})
        first_block = False
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            text = frag.text()
            if text:
                run: dict = {"t": text}
                try:
                    fmt = frag.charFormat()
                except Exception:
                    out.append(run)
                    it += 1
                    continue
                try:
                    brush = fmt.foreground()
                    # NoBrush = 继承整框 defaultTextColor，不能写成 #000000 落盘，
                    # 否则一 reload 白字变黑。
                    if brush.style() != Qt.BrushStyle.NoBrush:
                        color = brush.color()
                        if color.isValid():
                            run["c"] = color.name().upper()
                except Exception:
                    logger.debug("document_to_rich_runs: 读颜色失败", exc_info=True)
                # fontFamily() 在部分 PyQt6/片段状态下会原生崩溃；走 font().family()
                try:
                    family = fmt.font().family()
                    if family:
                        run["f"] = family
                except Exception:
                    logger.debug("document_to_rich_runs: 读字体失败", exc_info=True)
                try:
                    size = int(fmt.property(QTextFormat.Property.FontPixelSize) or 0)
                    if size <= 0:
                        size = int(fmt.font().pixelSize() or 0)
                    if size > 0:
                        run["s"] = size
                except Exception:
                    logger.debug("document_to_rich_runs: 读字号失败", exc_info=True)
                try:
                    weight = int(fmt.fontWeight())
                    if weight >= int(QFont.Weight.Bold):
                        run["b"] = True
                    elif weight <= int(QFont.Weight.Normal):
                        run["b"] = False
                except Exception:
                    logger.debug("document_to_rich_runs: 读粗体失败", exc_info=True)
                try:
                    if fmt.fontItalic():
                        run["i"] = True
                except Exception:
                    logger.debug("document_to_rich_runs: 读斜体失败", exc_info=True)
                out.append(run)
            it += 1
        block = block.next()
    return out


def recolor_rich_runs(content: str | None, color: str) -> str | None:
    """把富文本 content 里每个 run 的颜色统一改成 color。

    用于属性面板改整框颜色：富文本 run 各自带颜色，会盖住整框 style.color，
    所以必须同步改写 run 的颜色，用户改颜色才能立即生效。
    非富文本内容返回 None（调用方只改 style.color 即可）。
    """
    raw = content or ""
    if not is_rich_runs(raw):
        return None
    runs = parse_rich_runs_ex(raw)
    if not runs:
        return None
    c = str(color or "#FFFFFF").upper()
    if not c.startswith("#"):
        c = f"#{c}"
    for r in runs:
        r["c"] = c
    return encode_rich_runs_ex(runs)


def restyle_rich_runs(content: str | None, **fields) -> str | None:
    """把富文本 content 里每个 run 的指定样式字段统一改写。

    用于属性面板改整框样式：富文本 run 各自带 f/s/c/b/i，渲染时这些字段
    优先于整框 style，所以只写 style.* 不生效，必须同步改写每个 run。

    fields 支持: f(字体), s(字号), c(颜色), b(粗体), i(斜体)。
    非富文本内容返回 None（调用方只改 style.* 即可）。
    """
    raw = content or ""
    if not is_rich_runs(raw):
        return None
    runs = parse_rich_runs_ex(raw)
    if not runs:
        return None
    key_map = {"font_family": "f", "font_size": "s", "color": "c", "bold": "b", "italic": "i"}
    updates: dict[str, object] = {}
    for k, v in fields.items():
        rk = key_map.get(k, k)
        if rk not in ("f", "s", "c", "b", "i"):
            continue
        if rk == "c" and v and not str(v).startswith("#"):
            v = f"#{v}"
        updates[rk] = v
    if not updates:
        return None
    for r in runs:
        for rk, v in updates.items():
            r[rk] = v
    return encode_rich_runs_ex(runs)


def content_is_multistyle(content: str | None) -> bool:
    """content 是否含真正多格式（多 run，或带字体/字号/颜色字段）。"""
    runs = parse_rich_runs_ex(content)
    if len(runs) > 1:
        return True
    return bool(runs and any(k in runs[0] for k in ("f", "s", "b", "i", "c")))


def plain_from_content(content: str | None) -> str:
    """讲篇 content 的可见纯文本（含 bp-runs / 旧 bp-html）。"""
    raw = content or ""
    if is_rich_runs(raw):
        return "".join(str(r.get("t", "")) for r in parse_rich_runs_ex(raw))
    if is_rich_html(raw):
        return "".join(t for t, _ in _legacy_html_to_plain_runs(raw[len(RICH_HTML_MARK) :], "#FFFFFF"))
    return raw


def weight_from_font_name(name: str | None) -> QFont.Weight | None:
    """从「… 95 ExtraBold / 105 Heavy」族名解析字重。"""
    low = (name or "").lower()
    for token, weight in _WEIGHT_TOKENS:
        if token in low:
            return weight
    return None


def _family_candidates(name: str) -> list[str]:
    raw = (name or "").strip()
    out: list[str] = []
    if raw:
        out.append(raw)
        stripped = raw
        for token, _ in _WEIGHT_TOKENS:
            stripped = re.sub(rf"(?i)[\s\-_]*{re.escape(token)}\b", "", stripped)
        stripped = re.sub(r"\s+\d{2,3}\s*$", "", stripped.strip())
        stripped = re.sub(r"\s+\d+(\.\d+)?\s*$", "", stripped.strip())
        stripped = stripped.strip(" -_")
        if stripped and stripped not in out:
            out.append(stripped)
        parts = raw.split()
        for i in range(len(parts) - 1, 0, -1):
            prefix = " ".join(parts[:i]).strip()
            if prefix and prefix not in out:
                out.append(prefix)
        # 中英别名映射：对每个候选查表，把英文族名也加入候选
        for cand in list(out):
            alias = _FAMILY_ALIASES.get(cand.strip())
            if alias and alias not in out:
                out.append(alias)
            # 去空格后查（兼容「阿里巴巴普惠体3.0」无空格写法）
            compact = cand.replace(" ", "")
            alias2 = _FAMILY_ALIASES.get(compact)
            if alias2 and alias2 not in out:
                out.append(alias2)
    for fb in _FALLBACK_FAMILIES:
        if fb not in out:
            out.append(fb)
    return out


_FAMILY_CACHE: dict[str, str] = {}
_INSTALLED_CACHE: list[str] | None = None


def _installed_families() -> list[str]:
    """本机字体列表（缓存）。QFontDatabase.families() 每次调用很慢，
    富文本每个 run 都要查字体，不缓存会导致翻页明显卡顿。

    注意：字体可能在 app 启动后才加载完（如用户字体目录延迟扫描）。
    若首次查到空/极少字体，不写入缓存，下次重查，避免永久缓存残缺列表。
    """
    global _INSTALLED_CACHE
    if _INSTALLED_CACHE is None:
        try:
            found = list(QFontDatabase.families())
        except Exception:
            found = []
        # 只有拿到足够多的字体才缓存；空/残缺列表不缓存，留待后续重查
        if len(found) >= 3:
            _INSTALLED_CACHE = found
        return found
    return _INSTALLED_CACHE


def clear_font_cache() -> None:
    """清空字体解析缓存。字体加载完成后调用可让映射重新生效。"""
    global _INSTALLED_CACHE
    _INSTALLED_CACHE = None
    _FAMILY_CACHE.clear()


def _pick_installed_family(candidates: list[str]) -> str:
    """只返回本机已安装族名；未装的 PPT 字体名绝不当真（否则整页变成方框）。"""
    cache_key = "|".join(candidates)
    cached = _FAMILY_CACHE.get(cache_key)
    if cached is not None:
        return cached
    installed = _installed_families()
    lower_map = {f.lower(): f for f in installed}
    result = None
    for cand in candidates:
        hit = lower_map.get((cand or "").lower())
        if hit:
            result = hit
            break
    if result is None:
        # 模糊：仅当候选足够长，避免「黑」误配
        for cand in candidates:
            cl = (cand or "").lower().replace(" ", "")
            if len(cl) < 4:
                continue
            for fam in installed:
                fl = fam.lower().replace(" ", "")
                if cl in fl or fl in cl:
                    result = fam
                    break
            if result is not None:
                break
    if result is None:
        for fb in _FALLBACK_FAMILIES:
            hit = lower_map.get(fb.lower())
            if hit:
                result = hit
                break
    if result is None:
        result = installed[0] if installed else "微软雅黑"
    _FAMILY_CACHE[cache_key] = result
    return result


def apply_text_tab_stops(item: QGraphicsTextItem, distance_px: float | None) -> None:
    """PPT 默认制表位约 1 英寸；保留 \\t 时靠这个拉开栏目间距。"""
    try:
        dist = float(distance_px if distance_px is not None else 192.0)
    except (TypeError, ValueError):
        dist = 192.0
    dist = max(24.0, min(800.0, dist))
    option = item.document().defaultTextOption()
    option.setTabStopDistance(dist)
    item.document().setDefaultTextOption(option)


def resolve_qfont(
    family: str | None,
    *,
    pixel_size: int,
    bold: bool = False,
    italic: bool = False,
) -> QFont:
    """把 PPT 导入的族名解析成本机可用 QFont（含 ExtraBold/Heavy 字重）。"""
    named = weight_from_font_name(family)
    if named is not None:
        weight = named
    elif bold:
        weight = QFont.Weight.Bold
    else:
        weight = QFont.Weight.Normal
    if bold and int(weight) < int(QFont.Weight.Bold):
        weight = QFont.Weight.Bold

    chosen = _pick_installed_family(_family_candidates(family or ""))
    font = QFont(chosen)
    font.setPixelSize(max(8, int(pixel_size)))
    font.setWeight(weight)
    font.setItalic(bool(italic))
    return font


def _apply_runs(item: QGraphicsTextItem, runs, style) -> None:
    """逐 run 应用字体/字号/粗斜体/颜色；缺失字段回退到整框 style。

    runs 支持新 dict 格式，也兼容旧 (text, color) tuple。
    """
    runs = [
        ({"t": r[0], "c": r[1]} if isinstance(r, (tuple, list)) else r)
        for r in runs
    ]
    plain = "".join(r.get("t", "") for r in runs)
    item.setPlainText(plain)
    if not plain:
        return
    cursor = QTextCursor(item.document())
    cursor.beginEditBlock()
    pos = 0
    base_family = getattr(style, "font_family", None) or "微软雅黑"
    base_size = max(8, int(getattr(style, "font_size", 48) or 48))
    base_bold = bool(getattr(style, "bold", False))
    base_italic = bool(getattr(style, "italic", False))
    base_color = getattr(style, "color", None) or "#FFFFFF"
    for run in runs:
        text = run.get("t", "")
        if not text:
            continue
        end = pos + len(text)
        cursor.setPosition(pos)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        fmt = QTextCharFormat()
        font = resolve_qfont(
            run.get("f", base_family),
            pixel_size=max(8, int(run.get("s", base_size))),
            bold=run.get("b", base_bold),
            italic=run.get("i", base_italic),
        )
        fmt.setFont(font)
        # 关键：QTextCharFormat 的字体属性分开存，setFont 只设整体 QFont，
        # 旧的 fontFamily 直接属性会残留、盖住新字体。必须显式逐个写属性。
        fmt.setFontFamily(font.family())
        fmt.setProperty(QTextFormat.Property.FontPixelSize, max(8, int(run.get("s", base_size))))
        fmt.setFontWeight(int(font.weight()))
        fmt.setFontItalic(bool(font.italic()))
        qc = QColor(run.get("c", base_color))
        if not qc.isValid():
            qc = QColor(base_color)
        fmt.setForeground(qc)
        cursor.setCharFormat(fmt)
        pos = end
    cursor.endEditBlock()


def _legacy_html_to_plain_runs(html_body: str, fallback: str) -> list[tuple[str, str]]:
    """尽力从旧 bp-html 抽出纯文本（颜色可能不准，重导 PPT 才完整）。"""
    from re import findall, sub

    parts = findall(r'<span style="color:([^"]+)">([^<]*)</span>', html_body)
    if parts:
        runs: list[tuple[str, str]] = []
        for color, text in parts:
            t = (
                text.replace("&nbsp;", " ")
                .replace("&#12288;", "\u3000")
                .replace("&amp;", "&")
                .replace("&lt;", "<")
                .replace("&gt;", ">")
                .replace("&quot;", '"')
            )
            if t:
                runs.append((t, color if color.startswith("#") else f"#{color}"))
        if runs:
            return runs
    plain = sub(r"<[^>]+>", "", html_body)
    plain = (
        plain.replace("&nbsp;", " ")
        .replace("&#12288;", "\u3000")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    return [(plain, fallback or "#FFFFFF")] if plain else []


def apply_text_content(
    item: QGraphicsTextItem,
    content: str | None,
    style,
    *,
    keep_placeholder: bool = False,
) -> None:
    """写入纯文本或导入的多色 runs（旧 HTML 兼容只读）。

    keep_placeholder=True：编辑画布保留「在此输入」提示；
    False（默认）：放映/缩略图抹成空，避免投影出占位字。
    """
    raw = content or ""
    fallback = getattr(style, "color", None) or "#FFFFFF"
    if is_text_placeholder(raw):
        text = (
            (plain_from_content(raw).strip() or "在此输入")
            if keep_placeholder
            else ""
        )
        if item.toPlainText() != text:
            item.setPlainText(text)
        return
    if is_rich_runs(raw):
        runs = parse_rich_runs_ex(raw)
        if runs:
            _apply_runs(item, runs, style)
            return
        item.setPlainText("")
        return
    if is_rich_html(raw):
        body = raw[len(RICH_HTML_MARK) :]
        runs = _legacy_html_to_plain_runs(body, fallback)
        if runs:
            _apply_runs(item, runs, style)
        return
    if item.toPlainText() != raw:
        item.setPlainText(raw)


def fit_text_item_height(item: QGraphicsTextItem, min_h: float) -> float:
    """按文档实际高度抬高显示框，避免字被裁切。返回采用的高度。"""
    doc_h = float(item.document().size().height())
    h = max(float(min_h), doc_h, 8.0)
    return h


def apply_text_line_spacing(item: QGraphicsTextItem, percent: int | None) -> None:
    """按百分比设置讲篇文本行距（100=单倍）。"""
    try:
        pct = int(percent if percent is not None else 120)
    except (TypeError, ValueError):
        pct = 120
    pct = max(80, min(300, pct))
    kind = getattr(QTextBlockFormat.LineHeightTypes, "ProportionalHeight", 1)
    if hasattr(kind, "value"):
        kind = kind.value
    cursor = QTextCursor(item.document())
    cursor.beginEditBlock()
    block = item.document().begin()
    while block.isValid():
        cursor.setPosition(block.position())
        fmt = block.blockFormat()
        fmt.setLineHeight(float(pct), int(kind))
        cursor.setBlockFormat(fmt)
        block = block.next()
    cursor.endEditBlock()
