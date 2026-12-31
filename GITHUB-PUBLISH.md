# GitHub Release / 发布说明

ColabAPI Studio 是 [Nahom-digital/colabapi](https://github.com/Nahom-digital/colabapi) 的非官方 MIT 许可证 fork，基于上游 0.2.3；保留原作者 lil-limbo、许可证及 Git 历史。

## 版本 0.2.3+zh.3

- 固定窗口布局，避免整个页面滚动；最小尺寸 900×640。
- 实例列表分页，终端保留历史。
- 保留中英双语、日间/夜间主题、可扩展语言包和独立桌面窗口。

## 构建与验证

使用 Python 3.12+：

```bash
cd frontend
npm ci
npm run build
cd ..
python -m pip install build
python -m build
python tests/test_localization.py
python tests/test_studio.py
```

Release 标签使用 `0.2.3-zh.3`，附件为 wheel、sdist 和 SHA256SUMS.txt。安装前校验文件；本地版本标识 `+zh.3` 适用于 GitHub Release，不发布到原项目的 PyPI 名称。截图来自只读演示模式。不要将演示数据标为实际 Colab 测量值，也不要提交本地 OAuth 令牌、会话文件、个人路径和构建缓存。

