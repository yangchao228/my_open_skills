# Xingzhi Markdown Image Checker

[简体中文](README.zh-CN.md)

[Version history](CHANGELOG.md) · [Trial](samples.md) · [Listing](上架说明.md) · [Test record](verification.md)

This directory maintains the free WorkBuddy edition, `xingzhi-md-img-r2`. It
builds on [md-img-r2](../../skills/content/md-img-r2) 1.0.7. It checks a local
article and previews existing HTTPS links by image number or relative path.
Only explicit confirmation creates a sibling `.linked.md` file. No storage
keys, uploads or edits to the original are involved.

From this directory, use Python 3.9+ and Ruby with its standard YAML library.

```sh
python3 -B -m unittest test_release test_materials
python3 -B build.py
python3 -B materials.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```

Only the four runtime files go into `dist/xingzhi-md-img-r2-1.2.0.zip`.
Keep the separate materials ZIP for review. The build uses the checked-in
artwork. To regenerate it on macOS, run `swift artwork.swift --preview`
and move the reviewed PNGs from `.local/artwork/` into `assets/`.

Prepend `## vX.Y.Z · YYYY-MM-DD` to `CHANGELOG.md` for each version, followed
by `### 用户更新说明` (shareable changes) and `### 开发者记录` (technical notes
and verification). The materials command checks the top entry against the
package version, validates the date and both sections, and exports only the
current user section to `更新说明.md`. Both the full log and the user notes
are checksummed in `dist/` and the review kit, outside the code ZIP.

When changing the runtime, check the package from `build.py` and record the
new SHA-256 in the test record before preparing materials. The materials
command replays both mappings against the packaged script offline.
