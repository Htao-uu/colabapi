# ColabAPI Studio · 云端计算管理器

A bilingual, redesigned desktop workspace for Google Colab. 基于原版 [Nahom-digital/colabapi](https://github.com/Nahom-digital/colabapi) 0.2.3（原作者 lil-limbo，MIT）的非官方改进版。本项目并非 Google 官方产品。

## 界面预览 / Screenshots

> 以下截图来自实际运行的新版前端（只读 `--demo` 示例模式），用于展示日间/夜间主题与中英双语界面；真实运行时才会显示实时云端数据。

| 简体中文 · 日间模式 | 简体中文 · 夜间模式 |
| :---: | :---: |
| ![简体中文日间模式](docs/images/studio-light-zh.png) | ![简体中文夜间模式](docs/images/studio-dark-zh.png) |

<details><summary>English interface (Light / Dark)</summary>

| English · Light mode | English · Dark mode |
| :---: | :---: |
| ![English light mode](docs/images/studio-light-en.png) | ![English dark mode](docs/images/studio-dark-en.png) |

</details>

## 安装 / Installation

前往 [Releases 页面 (`0.2.3-zh.3`)](https://github.com/Htao-uu/colabapi/releases/tag/0.2.3-zh.3) 下载 `colabapi-0.2.3+zh.3-py3-none-any.whl` 与 `SHA256SUMS.txt` 校验文件。

Ubuntu，Python 3.12+：
```bash
sudo apt install -y pipx python3-tk python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
pipx ensurepath
# 重新打开终端，进入 wheel 所在目录
pipx install ./colabapi-0.2.3+zh.3-py3-none-any.whl
colabapi desktop-install  # 添加应用图标
colabapi ui
```

已有原版或上一汉化版时，退出原窗口，直接用本地 wheel 替换，不需要重新下载依赖：
```bash
pipx runpip colabapi install --no-deps --force-reinstall ./colabapi-0.2.3+zh.3-py3-none-any.whl
colabapi --version
colabapi ui
```

默认打开独立桌面 App 窗口：Linux 优先使用系统 GTK3 / WebKit2 原生 WebView，其次尝试 pywebview，再其次是 Chromium/Chrome/Edge 应用窗口模式（不是普通网页标签）。若没有任何桌面引擎，程序会报告缺少依赖，而不会擅自退回浏览器标签。只有明确使用 --browser 才打开普通浏览器：
```bash
colabapi ui --browser
colabapi ui --demo     # 只读示例，不访问 Google、不申请算力
colabapi ui --classic  # 保留原有 Tk 界面
```

若需要 Linux 应用列表图标，运行 `colabapi desktop-install`；随后从应用菜单点击 ColabAPI Studio。系统 GTK/WebKit 依赖如上。pywebview 为可选依赖：`pipx inject colabapi pywebview`，可能需要系统 GTK/WebKit 或 Qt 后端；未安装时完全可以使用浏览器应用窗口。固定布局已在 900×640、1024×700、1250×850、1440×900 四种窗口尺寸中验证（Chromium 示例模式）；真实 Colab GPU 连接与各平台原生窗口仍需实机验收。

## 主要能力

- Google 官方 CLI 实例管理：账户授权、申请/释放、终端、状态、资源监控、Python REPL、保活服务。沿用原来的后端与命令，Windows 原有独立终端兼容策略保留。
- 现代 UI：4 个资源卡片，蓝色平滑趋势，CPU/GPU 指标及内存/显存明细。真实模式无读数时显示空白，不生成模拟数据。
- 固定桌面布局：支持最小 900×640 的窗口，资源卡片、实例列表和终端均在单一窗口内，不需要滚动整个页面；多个实例通过分页查看，终端历史仍可滚动。
- 账户登录退出收纳进用户菜单；低频操作仅显示在选中实例的工具栏。
- 深浅主题与语言设置保存在非敏感本地配置目录。语言资源独立 JSON，支持外置其他语言包。
- UI 仅在 localhost 监听；随机会话令牌、同源校验、非任意命令白名单，前端资源随 wheel 交付，不依赖 CDN。
- 用户必须自行在 Google 官方页面登录。实例创建可能扣除计算额度；关闭窗口不等于释放云端实例。

## Build / 构建

用户安装 wheel **不需要 Node.js**。只有开发者重建前端需要 Node 与 npm：

```bash
cd frontend
npm ci
npm run build
cd ..
python3 -m venv .venv
source .venv/bin/activate
python -m pip install build
python -m build
```

Tailwind CSS 3.4.17、Lucide Static 0.468.0、xterm.js 5.5.0、xterm fit addon 0.10.0 锁定版本；发布包包含已编译 CSS 和 JS。若修改 vendor 版本，用 `python frontend/vendor.py` 从锁定依赖重新导出本地资产。

## English

ColabAPI Studio replaces the classic Tk layout with a local web desktop front end, including a dark terminal, live resource cards, Lucide icons, and selectable light/dark themes. The dashboard fits the desktop window (minimum 900×640) without page scrolling; runtime lists are paginated while terminal scrollback is preserved. The original CLI and runtime management are preserved; `colabapi ui --classic` opens the original interface. The default language is Simplified Chinese; switch via the language menu or `colabapi language en`. `colabapi ui --demo` displays read-only, clearly labeled examples without using Google credentials or GPU credits. The web UI is loopback-only and token protected. Linux uses the system GTK/WebKit native window first, then optional pywebview, then a standalone Chromium app window. It never opens an ordinary browser tab unless requested with --browser. Use `colabapi desktop-install` for a Linux launcher and icon.

See [localization development](docs/LOCALIZATION.md), [test report](TEST-REPORT.md), [changes](CHANGELOG.md), [upstream documentation](README.upstream.md) and [MIT License](LICENSE). Third-party license notices are provided in `frontend/licenses` and the installed web assets. Do not upload this independently under the original author's PyPI name.

## Credits / 致谢

- [Original colabapi](https://github.com/Nahom-digital/colabapi) — lil-limbo, MIT
- [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) — Apache-2.0
- [Tailwind CSS](https://github.com/tailwindlabs/tailwindcss) — MIT
- [Lucide](https://github.com/lucide-icons/lucide) — ISC
- [xterm.js](https://github.com/xtermjs/xterm.js) — MIT

