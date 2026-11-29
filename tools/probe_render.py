# 离屏渲染探针：按用户真实配置渲染经文窗，存 PNG 并量 paint 耗时。
# 用法：python tools/probe_render.py <输出目录标签>
# 输出：<标签>_sub.png（副屏 1280x1024）、<标签>_main.png（主屏逻辑 1707x1067）、耗时打印。
import os
import sys
import time
import tempfile

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
os.environ["QT_SCALE_FACTOR"] = "1"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)

from ui.display.scripture_display import ScriptureDisplay  # noqa: E402

# 用户实况配置（config.ini）：抖音美好体 115 号、行距 120、圣经背景图
SETTINGS = {
    "font_family": "抖音美好体",
    "font_size": 115,
    "font_color": "#FFFFFF",
    "bg_color": "#000000",
    "bg_image": "C:/Users/XiaoDong/Desktop/破烂们/与主同行/ppt背景/圣经背景.jpg",
    "line_spacing": 120,
    "margin": 60,
}

VERSES = [
    (None, "1", "起初，神创造天地。"),
    (None, "2", "地是空虚混沌，渊面黑暗；神的灵运行在水面上。"),
    (None, "3", "神说：「要有光」，就有了光。"),
    (None, "4", "神看光是好的，就把光暗分开了。"),
    (None, "5", "神称光为「昼」，称暗为「夜」。有晚上，有早晨，这是头一日。"),
]

SCROLL_Y = 137.37  # 非整数滚动位，暴露亚像素行为


def render_case(w, h):
    d = ScriptureDisplay()
    d.resize(w, h)
    d.apply_settings(dict(SETTINGS))
    d.set_scripture("创世记", 1, 1, 5, VERSES)
    d.force_scroll_to(SCROLL_Y)
    d.repaint()  # 预热（背景图缩放缓存等）
    return d


def bench(d, label):
    body_times = []
    whole_times = []
    for _ in range(31):
        t0 = time.perf_counter()
        d.text_display.grab()      # 纯文本层（ScriptureBody.paintEvent）
        body_times.append((time.perf_counter() - t0) * 1000.0)
        t0 = time.perf_counter()
        d.grab()                   # 整窗（背景图 + 文本层）
        whole_times.append((time.perf_counter() - t0) * 1000.0)
    pix = d.grab()
    body_times = body_times[1:]    # 首次含冷启动，去掉
    whole_times = whole_times[1:]
    print(f"[{label}] body文本层  avg={sum(body_times)/len(body_times):.2f}ms "
          f"max={max(body_times):.2f}ms min={min(body_times):.2f}ms")
    print(f"[{label}] 整窗       avg={sum(whole_times)/len(whole_times):.2f}ms "
          f"max={max(whole_times):.2f}ms min={min(whole_times):.2f}ms")
    return pix


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "run"
    sub = render_case(1280, 1024)
    pix_sub = bench(sub, f"{tag} 副屏1280x1024")
    pix_sub.save(os.path.join(tempfile.gettempdir(), f"bible_{tag}_sub.png"))
    mainw = render_case(1707, 1067)
    pix_main = bench(mainw, f"{tag} 主屏1707x1067")
    pix_main.save(os.path.join(tempfile.gettempdir(), f"bible_{tag}_main.png"))
    print("done")


if __name__ == "__main__":
    main()
