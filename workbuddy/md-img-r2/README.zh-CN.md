# 行之 · Markdown 图片助手

[English](README.md)

[版本更新日志](CHANGELOG.md) · [试用步骤](samples.md) · [上架说明](上架说明.md) · [验收记录](verification.md)

这里维护 WorkBuddy 免费版 `xingzhi-md-img-r2`，沿用 [md-img-r2](../../skills/content/md-img-r2) 1.0.7 的本地检查和映射能力。可按序号或相对路径预览已有的 HTTPS 直链，明确确认后只在原稿旁生成 `.linked.md`。不上传、不读取图床密钥、不写回原稿。ClawHub 的图床上传和备份流程继续在原目录维护。

在本目录运行以下命令。运行技能只需 Python 3.9 以上标准库，构建另用 Ruby 标准库解析 YAML。

```sh
python3 -B -m unittest test_release test_materials
python3 -B build.py
python3 -B materials.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```

只上传 `dist/xingzhi-md-img-r2-1.2.0.zip`，其中只有四个运行文件。带 `materials` 的 ZIP 供本地复核。默认使用 `assets/` 中的成图。需要重绘时可在 macOS 运行 `swift artwork.swift --preview`，核对后将 `.local/artwork/` 中的成图更新到 `assets/`。

更新版本时，在 `CHANGELOG.md` 顶部新增一条 `## vX.Y.Z · YYYY-MM-DD`，依次填写 `### 用户更新说明` 和 `### 开发者记录`。前者可以单独转发，后者记录兼容性和验证范围。素材命令会核对首条版本、日期和两节正文，将完整日志及仅含当前版本用户文案的 `更新说明.md` 放入 `dist/` 和素材 ZIP，纳入校验清单。两个文件均不进入代码 ZIP。

改动运行文件后，先验证 `build.py` 生成的包并在验收记录中更新 SHA-256，再制作材料包。材料命令会解压实际交付包，在独立目录按两种映射分别预览、确认另存并验证防覆盖。
