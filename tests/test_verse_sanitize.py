"""正文串珠载荷 {{[…]} }：剥机器块与紧随引用，保留校勘注。"""

import re
from pathlib import Path

from core.database import BibleDatabase, sanitize_verse_text

_CUV = Path(__file__).resolve().parents[1] / "resources" / "和合本.db"


def test_sanitize_strips_abbrev_xref():
    raw = (
        "这应验经上所说：“亚伯拉罕信　神，这就算为他的义。”"
        '{{[{"b":1,"c":15,"v":"6"}]}}创15:6'
        "他又得称为　神的朋友。"
    )
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "创15:6" not in out
    assert "这就算为他的义。" in out
    assert "他又得称为" in out


def test_sanitize_keeps_full_book_when_variant_zuo():
    """校勘：只剥载荷，保留「历代志上3章1节作“但以利”」。"""
    raw = (
        "次子基利押（“基利押”"
        '{{[{"b":13,"c":3,"v":"1"}]}}历代志上3章1节'
        "作“但以利”），是作过迦密人拿八的妻亚比该所生的；"
    )
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "历代志上3章1节作“但以利”" in out
    assert out.startswith("次子基利押（“基利押”历代志上")


def test_sanitize_keeps_full_book_pure_xref():
    """见士师记9章1节：只剥载荷，保留书名章节。"""
    raw = (
        "从前打死耶路比设（就是“耶路巴力”。见"
        '{{[{"b":7,"c":9,"v":"1"}]}}士师记9章1节'
        "）儿子亚比米勒的是谁呢？"
    )
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "见士师记9章1节）儿子亚比米勒" in out


def test_sanitize_keeps_jie_tong_and_yuanwen():
    raw = (
        "你们都要受割礼（“受割礼”原文作“割阳皮”。"
        '{{[{"b":1,"c":17,"v":"14,23,24,25"}]}}'
        "14、23、24、25节同），这是我与你们立约的证据。"
    )
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "原文作“割阳皮”" in out
    assert "14、23、24、25节同" in out


def test_sanitize_keeps_book_jie_tong():
    raw = '住在那里{{[{"b":42,"c":4,"v":"26"}]}}路加福音4章26节同），我已吩咐'
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "路加福音4章26节同" in out


def test_sanitize_multi_abbrev_list():
    raw = '又说{{[{"b":2,"c":20,"v":"13"},{"b":5,"c":5,"v":"17"}]}}出20:13;申5:17，又说'
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "出20:13" not in out
    assert "申5:17" not in out
    assert out.endswith("，又说") or "，又说" in out


def test_sanitize_strips_abbrev_with_space():
    """汉字与数字间带空格的缩写引用也要剥（可1:2「玛 3:1」）。"""
    raw = (
        '正如先知以赛亚书上记着说：“看哪，我要差遣我的使者在你前面，预备道路。'
        '{{[{"b":39,"c":3,"v":"1"}]}}玛 3:1'
    )
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "玛 3:1" not in out
    assert out.endswith("预备道路。")


def test_sanitize_strips_abbrev_with_space_range():
    """带空格且含区间的缩写（徒7:43「摩 5:25-27」）。"""
    raw = '把你们迁到巴比伦外去。’{{[{"b":30,"c":5,"v":"25-27"}]}}摩 5:25-27'
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "摩 5:25-27" not in out
    assert out.endswith("把你们迁到巴比伦外去。’")


def test_sanitize_strips_dunhao_abbrev_list():
    """列举用顿号的缩写串（约6:31「出16:4、15;尼9:15;…」）。"""
    raw = (
        '如经上写着说：“他从天上赐下粮来给他们吃。”'
        '{{[{"b":2,"c":16,"v":"4,15"},{"b":16,"c":9,"v":"15"},'
        '{"b":19,"c":78,"v":"24"},{"b":19,"c":105,"v":"40"}]}}'
        '出16:4、15;尼9:15;诗78:24;105:40。”'
    )
    out = sanitize_verse_text(raw)
    assert "{{" not in out
    assert "出16:4" not in out
    assert "尼9:15" not in out
    assert "诗78:24" not in out
    assert out.endswith("给他们吃。”。”")


def test_sanitize_comma_chapter_verse_list():
    """逗号后省略书名、重起章:节：创1:27,5:2 / 创12:3,22:18,26:4,28:14。"""
    for tail, tail_punct in [
        ("创1:27,5:2，", "，"),
        ("利5:11,12:8。", "。"),
        ("利13:49,14:2，", "，"),
        ("创12:3,22:18,26:4,28:14", ""),
    ]:
        raw = "正文" + '{{[{"b":1,"c":1,"v":"1"}]}}' + tail + "后续"
        out = sanitize_verse_text(raw)
        assert out == "正文" + tail_punct + "后续", (tail, out)
        assert ":" not in out and "{" not in out


def test_sanitize_range_then_comma_verse():
    """区间之后跟节号列举：申5:17-19,21。"""
    raw = (
        "不可贪婪，"
        '{{[{"b":2,"c":20,"v":"13-17"},{"b":5,"c":5,"v":"17-19,21"}]}}'
        "出20:13-17;申5:17-19,21或有别的诫命，"
    )
    out = sanitize_verse_text(raw)
    assert out == "不可贪婪，或有别的诫命，"
    assert ":21" not in out and ",21" not in out


def test_cuv_comma_xref_live():
    """和合本中曾残留半截引用的 5 节，按展示路径复查。"""
    if not _CUV.is_file():
        return
    db = BibleDatabase(str(_CUV))
    for book, chapter, verse, expected_tail in [
        ("马太福音", 19, 4, "造男造女，"),
        ("路加福音", 2, 24, "献祭。"),
        ("路加福音", 5, 14, "献上礼物，对众人作证据。”"),
        ("使徒行传", 3, 25, "后裔得福。’"),
        ("罗马书", 13, 9, "不可贪婪，或有别的诫命，"),
    ]:
        _, text, *_ = next(
            r for r in db.get_logical_verses(book, chapter, verse, verse)
        )
        assert "{" not in text and "}" not in text, (book, chapter, verse, text)
        assert expected_tail in text, (book, chapter, verse, text[-80:])
        assert not re.search(r"\d\s*[:：]\s*\d", text), (book, chapter, verse, text)
    db.close()


def test_cuv_genesis_james_samuel_live():
    if not _CUV.is_file():
        return
    db = BibleDatabase(str(_CUV))
    _, gen, *_ = next(r for r in db.get_logical_verses("创世记", 17, 11, 11))
    assert "{{" not in gen
    assert "14、23、24、25节同" in gen
    _, jas, *_ = next(r for r in db.get_logical_verses("雅各书", 2, 23, 23))
    assert "{{" not in jas
    assert "创15:6" not in jas
    _, sam, *_ = next(r for r in db.get_logical_verses("撒母耳记下", 3, 3, 3))
    assert "{{" not in sam
    assert "历代志上3章1节作“但以利”" in sam
    db.close()
