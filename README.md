# Bible Pro

面向教会聚会、礼拜、讲道与查经的 Windows 桌面软件，支持圣经阅读、双屏投影与讲篇编辑放映。

主屏用于选经文、搜索、编辑讲篇与控制放映；副屏向投影仪、电视或第二显示器全屏输出。技术栈为 Python、PyQt6 与 SQLite。

<p align="center">
  <a href="https://github.com/XiaoDong1213/bible_projection/releases"><img alt="Release" src="https://img.shields.io/github/v/release/XiaoDong1213/bible_projection?label=Release&color=C9A227"></a>
  &nbsp;
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows-0B1F3A">
  &nbsp;
  <img alt="Stack" src="https://img.shields.io/badge/Python%20%2B%20PyQt6%20%2B%20SQLite-1F3A5F">
  &nbsp;
  <img alt="License" src="https://img.shields.io/badge/License-MIT-2F6F4E">
</p>

---

## 使用流程

### 投影经文

1. 将第二块显示器设置为「扩展这些显示器」。
2. 在主屏选择经文，点击「扩展显示」或按 `F12`（三块及以上可从三角菜单指定输出屏）。
3. 主屏更换经文或滚动时，副屏同步。`Esc` 关闭扩展；若正在放映讲篇，将先结束放映。

### 单屏使用

「扩展显示」变为「全屏显示」。`F12` 进入纯经文全屏，再按 `F12` 或 `Esc` 退出并恢复最大化主窗口。

### 放映讲篇

1. 打开「讲篇」编辑器，新建或打开 `.sermon`。
2. `F5` 开始放映（建议配合扩展屏；单屏时在主窗口内预览）。
3. 需要修改时点「编辑」，完成后点「预览」恢复与观众一致的画面。
4. 底栏可翻页、切换经文 / 讲篇频道或结束；频道切换可淡化，进度保留。
5. 「结束放映」或 `Esc` 后副屏回到经文；再 `Esc` 可关闭扩展屏。

淡化时长：**设置 → 布局与底注 → 讲篇/经文切换**（`0` = 立即切换）。

### 切换译本与搜索

- **设置 → 圣经版本**：选择译本后，当前选区按书卷名自动迁移。
- `Ctrl + F`：相近或一致搜索，可限定书卷范围，从结果定位或投影。

安装包见 [Releases](https://github.com/XiaoDong1213/bible_projection/releases)。

---

## 功能说明

### 圣经版本

内置 7 个译本：《和合本》《新標點和合本》（繁）《思高本》（73 卷）《文理和合译本》《文理和合譯本》（繁）、NIV、ESV。

- **设置 → 圣经版本** 卡片网格点选；启动恢复上次译本，全新安装默认《和合本》。
- 切换时按书卷名 / 简称 / 拼音迁移选区（含思高本卷序），左侧书卷网格同步刷新。
- 历史统一保存；涉及多个译本时标注版本，打开条目会先切译本再加载。

### 经文选择与阅读

- 旧约 / 新约与简称定位；章节、起止节、整章或从某节到章末；可连续显示或按节分段。
- 单章 / 跨章 / 跳节切换时自动迁移章号节号；跨章改起章时节号回到该章第 1 节。
- 打开过的经文进历史：再开、置顶、删除、复制标题；启动左侧默认停在「历史」。
- 自动清除错误露出的机器串珠（`{{…}}`）与缩写串珠，保留校勘说明。
- 「清屏」清空主副屏；扩展窗可置顶；窄窗口工具栏自动折行。

投影状态胶囊（单屏时隐藏）：

| 颜色 | 含义 |
| :---: | --- |
| ![](docs/readme-assets/dot-gray.svg) 灰 | 未投影 |
| ![](docs/readme-assets/dot-green.svg) 绿 | 投影中，速度档快捷键生效 |
| ![](docs/readme-assets/dot-yellow.svg) 黄 | 焦点在输入框或其他窗口，导航快捷键暂不生效 |
| ![](docs/readme-assets/dot-red.svg) 红 | 主窗口未激活 |

### 快速定位（Enter）

- 书卷简拼逐步匹配；多候选用方向键 / `Space`，`Enter` 确认。
- 支持章、节与起止范围；候选最多 8 条；跟随亮暗主题。
- 英文译本可输入 `gen` / `genesis` / `exo` / `1s` 等。

### 全文搜索（Ctrl+F）

面板在主窗口右侧，宽度与左导航对齐。

- **相近**（字序匹配，中间可少打）与 **一致**（须连续出现）。
- 空格分词：同一节须全部命中（如 `爱 盼望`）。
- 输入即搜（约 0.3 秒）；可勾选旧约 / 新约 / 具体书卷；结果分页；最近搜索可收纳进「更多历史」。

### 题注、小标题与标点

- 小标题与正文可分开设字体、字号、颜色；工具栏可开关。
- 篇首注、说话人标签等题注独立开关（设置，默认开）。
- 诗篇「（细拉）」在节末；〔说话人〕原位成行。
- **标点紧凑**（设置 → 文字设置 → 正文）：半角标点，两端对齐时更紧凑。

### 排版与滚动

经文由 QPainter 自绘：两端对齐、节号不悬空行尾；中日韩两端对齐，NIV / ESV 左对齐；大容量只绘可见区。  
支持手动 / 滚轮 / 自动滚动（`1`–`9` 档，`0` / `Space` 暂停）。

### 双屏投影

- 默认使用非主屏作投影窗，按副屏尺寸排版。
- 两块屏直接开；三块及以上可指定输出屏并记住。
- 单屏时走「全屏显示」；插拔屏幕即时适应。
- `F12` 开关扩展；关扩展时若在放映会一并结束。
- `Esc`：结束放映 → 退出全屏 → 关闭扩展。
- 主屏换经文与滚动时副屏同步；讲篇 / 经文频道可淡化切换。

### 讲篇编辑与放映

「讲篇」叠在主界面上；「返回经文」不弹保存，退出程序时再询问。

**编辑**

- 多页：文本、图片、形状、背景；可拖拽画框。
- 格式刷、对齐 / 分布、图层、撤销重做；入场动画与换页过渡。
- 浮动格式条：选区可改字体、字号、颜色、粗斜体。
- 存为 `.sermon` 包，请放到「文档」等目录。`sermons/` 是工作缓存，**每次启动清空，不要把存档放进去**。
- 可导入 / 导出 PPTX（需 `python-pptx`），可另存为模板。
- 放映中不可新建 / 打开 / 导入。

**放映**

- `F5`：副屏投讲篇，主屏与观众同画。
- 空格 / 方向键 / 滚轮逐步出现元素再翻页。
- 须点「编辑」才能改画布；「预览」回到观众视角。
- 「显示经文 / 显示讲篇」只切观众画面，不结束进度。

### 设置与更新

- 设置中集中调整正文 / 标题 / 小标题 / 节号 / 题注 / 底注的字体字号颜色，以及行距、边距、背景；主题页切换亮 / 暗。
- **帮助 → 检查更新**：对比 GitHub Release 并展示说明；安装包经 gh-proxy 加速下载。

---

## 快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Enter` | 打开 / 关闭快速定位 |
| `Ctrl + F` | 打开 / 关闭全文搜索 |
| `F1` | 快捷键帮助 |
| `F5` | 开始放映当前讲篇 |
| `F12` | 单屏：全屏；多屏：开 / 关扩展屏 |
| `Esc` | 结束放映 → 退出全屏 → 关闭扩展 |
| `Ctrl + A` | 讲篇：全选页面或图层 |
| `Ctrl + Shift + A` | 讲篇：全选幻灯片 |
| `←` / `→` | 经文：调整结束节；放映：上一页 / 下一步 |
| `Ctrl + ←` / `Ctrl + →` | 调整起始节 |
| `↑` / `↓` | 经文滚动；放映步进；搜索候选 |
| `Space` | 暂停自动滚动；放映下一步；搜索确认 |
| `1`–`9` / `0` | 自动滚动速度 / 暂停 |

焦点在输入框时，按键优先交给当前控件。

---

## 开发

### 环境与运行

- Windows，Python 3.10+
- 依赖：`pip install -r requirements.txt`（含 PyQt6 等）
- 需能访问 `resources/` 下的译本库

```bash
python main.py
# 或
python -m app.main
```

单测：

```bash
python -m pytest tests -q
```

源码运行时，配置写在项目根目录 `config.ini`；讲篇工作缓存在 `sermons/`（每次启动清空）；模板缓存在 `templates/`（已 gitignore）。安装版用户数据在 `%APPDATA%\bible_projection\`。

### 目录说明

| 路径 | 说明 |
| --- | --- |
| `app/` | 启动与启动页 |
| `core/` | 配置、圣经库、讲篇存储与导入导出 |
| `ui/` | 主窗口、经文显示、搜索、讲篇编辑器、主题 |
| `resources/` | 内置译本 `.db`、图标、样式 |
| `tools/` | 维护脚本（转换经文库等，应用运行不依赖） |
| `tests/` | 单测 |

入口为 `main.py`。

### 打包

1. 运行 `build_exe.bat`（内部调用 PyInstaller，使用 `Bible Pro.spec`），产物在 `dist/Bible Pro/`。脚本会尽量去掉个人配置文件，勿把 `config.ini` / 历史打进包。
2. 用 **Inno Setup 7** 打开并编译 `Bible Pro.iss`，安装包输出到 `dist_installer/Bible_Pro_Setup.exe`。

| 技术 | 用途 |
| --- | --- |
| PyQt6 / QSS | 界面与亮暗主题 |
| SQLite / QPainter | 经文数据与排版 |
| PyInstaller | 生成 EXE 目录 |
| Inno Setup 7 | 生成安装程序 |

---

## 贡献者

<p align="center">
  <a href="https://github.com/XiaoDong1213">
    <img src="https://avatars.githubusercontent.com/u/162651912?s=256&v=4" width="96" height="96" alt="XiaoDong1213"/>
  </a>
  &emsp;&emsp;
  <a href="https://github.com/JiangRTTTR">
    <img src="https://avatars.githubusercontent.com/u/203262448?s=256&v=4" width="96" height="96" alt="JiangRTTTR"/>
  </a>
  <br/><br/>
  <a href="https://github.com/XiaoDong1213">XiaoDong1213</a>
  &emsp;·&emsp;
  <a href="https://github.com/JiangRTTTR">JiangRTTTR</a>
</p>

---

## 版权与许可

本项目代码采用 **MIT License**，详见 `LICENSE`。

感谢 [主内云实验室](https://biblepro.vip) 提供数据支持。  
经文数据来源：[主内圣经](https://biblepro.vip)；思高本：[万有真原](https://www.wanyouzhenyuan.cn)。

```text
Copyright © 2026 XiaoDong and JiangRTTTR
```

译本经文、字体、图标及其他第三方资源版权归权利人所有，不在本项目代码许可证范围内。
