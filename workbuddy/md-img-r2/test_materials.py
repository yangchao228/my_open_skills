"""Check the public notes and their separation from the installed skill."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build
import materials

META = {'version': '1.2.0', 'display_name': '行之 · 示例'}
ENTRY = """## v1.2.0 · 2026-12-14

### 用户更新说明

按路径匹配。

### 开发者记录

技术细节。
"""
OLD = ENTRY.replace('1.2.0', '1.1.1').replace('按路径匹配', '旧版说明')


class ReleaseNotes(unittest.TestCase):
    def test_only_latest_user_section(self):
        log = '# 示例\n\n' + ENTRY + OLD
        expected = '# 行之 · 示例 v1.2.0｜WorkBuddy 免费版更新说明\n\n按路径匹配。\n'
        for newline in ('\n', '\r\n'):
            self.assertEqual(materials.user_notes(log.replace('\n', newline), META), expected)

    def test_missing_stale_or_duplicate_entry(self):
        for log in ('', OLD, OLD + ENTRY, ENTRY + OLD + ENTRY):
            with self.subTest(log=log), self.assertRaises(ValueError):
                materials.user_notes(log, META)

    def test_invalid_date(self):
        for day in ('2026-02-30', '20261214', ''):
            with self.subTest(day=day), self.assertRaises(ValueError):
                materials.user_notes(ENTRY.replace('2026-12-14', day), META)

    def test_both_sections_required_in_order(self):
        swapped = ENTRY.replace('用户更新说明', 'temp').replace('开发者记录', '用户更新说明')
        for log in (swapped.replace('temp', '开发者记录'), ENTRY.replace('按路径匹配。', ''),
                    ENTRY.replace('技术细节。', ''), ENTRY.split('### 开发者记录')[0],
                    ENTRY.replace('### 用户更新说明', ''), ENTRY + '### 其他\n额外内容'):
            with self.subTest(log=log), self.assertRaises(ValueError):
                materials.user_notes(log + OLD, META)

    def test_real_kit_includes_checksummed_notes_outside_code(self):
        with TemporaryDirectory() as folder:
            dist = Path(folder)
            with patch.object(build, 'DIST', dist), patch.object(materials, 'DIST', dist):
                materials.kit()
            kit, = dist.glob('*-materials-*.zip')
            with ZipFile(kit) as bundle:
                log = (build.BASE / 'CHANGELOG.md').read_bytes()
                notes = materials.user_notes(log.decode(), build.checked_meta()).encode()
                sums = bundle.read('SHA256SUMS').decode().splitlines()
                for name, data in [('CHANGELOG.md', log), ('更新说明.md', notes)]:
                    self.assertEqual(bundle.read(name), data)
                    self.assertEqual((dist / name).read_bytes(), data)
                    self.assertIn(f'{sha256(data).hexdigest()}  {name}', sums)
                with ZipFile(BytesIO(bundle.read(kit.name.replace('-materials-', '-')))) as code:
                    self.assertEqual(code.namelist(), [f'{build.SLUG}/{p}' for p in build.RUNTIME])


if __name__ == '__main__':
    unittest.main()
