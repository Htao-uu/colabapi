# 给负责 GitHub 发布的 AI

1. 请先确认上游仓库及 fork 关系，通过 GitHub 的 Fork 功能建立用户自己的 fork；不得新建无关联仓库冒充原创。
2. 本版本基于 PyPI 官方发布的 colabapi 0.2.3 源码归档，原作者 lil-limbo，MIT。保留 LICENSE、README.upstream.md、原有历史与版权声明。请从上游对应版本定位提交，在 fork 中创建本地化分支再合并变更，避免覆盖新版或抹除 Git 历史。
3. README.md 已加入中英界面设计预览 SVG，路径 docs/images/。设计预览不是实机截图。若后续完成真实 GUI 测试，可追加真实截图，明确区别。
4. 不提交本机路径、OAuth token、Google 登录信息、Colab 会话文件、构建缓存、虚拟环境。发布前检查 staged diff 与文件列表。
5. 使用 `python -m build` 重新构建 wheel 并验证 `colabapi --version`、双语切换和 `python tests/test_localization.py`。
6. 可创建 GitHub Release 0.2.3-zh.2，附 wheel、源码压缩包、SHA256SUMS.txt 和已知限制。不要尝试发布到原作者的 PyPI 项目。
7. 不声称 VM/GPU 真机测试通过，除非后续实际核验成功。已有两项上游测试失败记录见 TEST-REPORT.md。

## 上游与交付清理

GitHub API 已确认 `https://github.com/lil-limbo/colabapi` 重定向到目前的原仓库 `https://github.com/Nahom-digital/colabapi`，后者不是 fork。应从该实际仓库创建 fork。原始 PyPI 0.2.3 发布的构建证明对应提交 ece7af12254dc0b6ad9a64f834974a0d6338884a；请核对该提交以及对应原始版本。

用户授权：只有在 GitHub fork、源码提交、README 展示图、Release 下载均已验证成功，并确认仓库内容不包含私人数据后，才删除本次 Google Drive 交付文件及专用文件夹。不要清空其他回收站内容，也不要删除不相关文件；如发布未完成则保留云盘副本。

## 最新 Studio 版本发布要求（取代上一版）

当前版本为 **0.2.3+zh.2**。如果已经创建原仓库的 fork，则复用现有 fork，不要重复创建；提交本次 Studio 变更。README 连续展示真实 Chromium 运行的日间、夜间、中英演示截图，不再使用旧设计示意作为主页首图。保留独立的 `--classic` 回退。附新版 wheel、源码和校验文件，不能误传旧版 release。请在验证新版仓库和 Release 后，只删除本次 Studio 交付专用云盘文件夹。

本版默认必须为独立桌面窗口（Linux GTK/WebKit、可选 pywebview 或独立 Chromium app 模式），不自动打开普通标签页。验证 Linux 应用图标入口 colabapi desktop-install 和双语/日夜切换；--browser 只用于主动选择。
