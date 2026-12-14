"""Offline black-box checks for the WorkBuddy release. Use python3 -B -m unittest test_release."""
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import zlib

CLI = Path(__file__).resolve().parent / 'xingzhi-md-img-r2/scripts/check.py'
LINK = 'https://cdn.example.com/a.png'
RUN = """
import runpy, sys
def offline(event, args):
    if event.startswith('socket.'):
        raise AssertionError('Unexpected network operation')
sys.addaudithook(offline)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def png(gray=0):
    def chunk(tag, body):
        return (struct.pack('>I', len(body)) + tag + body +
                struct.pack('>I', zlib.crc32(tag + body)))
    return (b'\x89PNG\r\n\x1a\n' +
            chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 0, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(bytes((0, gray)))) + chunk(b'IEND', b''))


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CLI.is_file(), str(CLI))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base = self.root / '本地 图文'
        self.base.mkdir()
        self.article = self.base / '旅行 笔记.md'
        self.output = self.base / '旅行 笔记.linked.md'
        self.picture = self.base / 'a.png'
        self.mapping = self.base / 'links.json'
        self.article.write_bytes(b'![cover](a.png)')
        self.picture.write_bytes(png())
        self.mapping.write_text(json.dumps({'1': LINK}), encoding='utf-8')

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() if p.is_file() else None
                for p in self.root.rglob('*')}

    def invoke(self, *flags, ok=True, creates=False):
        before = self.snapshot()
        result = subprocess.run([sys.executable, '-I', '-B', '-c', RUN,
                                 str(CLI), str(self.article), *map(str, flags)],
                                cwd=self.base, env={}, timeout=10,
                                capture_output=True, encoding='utf-8')
        log = result.stdout + result.stderr
        self.assertNotIn('Traceback', log)
        self.assertNotIn('opaque-sample', log)
        self.assertNotIn(str(self.root), log)
        self.assertEqual(result.returncode == 0, ok, log)
        after = self.snapshot()
        if creates:
            self.assertNotIn(str(self.output.relative_to(self.root)), before)
            after.pop(str(self.output.relative_to(self.root)))
        self.assertEqual(before, after)
        if ok:
            return json.loads(result.stdout)
        return log

    def preview(self):
        token = self.invoke('--map', self.mapping)['确认码']
        self.assertTrue(token)
        return token

    def apply(self, token, ok=True):
        return self.invoke('--map', self.mapping, '--confirm', token, ok=ok, creates=ok)

    def test_preserve_bytes_and_skip_literal_code(self):
        lines = ['# 游记', '![a](a.png  "保留标题")', '`![demo](a.png)`',
                 '~~~markdown', '![demo](a.png)', '~~~', '```', '![sample](a.png)', '```',
                 '<img alt="封面" src="./a.png" width="10">', '![图][id]',
                 '[id]: a.png "保留说明"', '![old](https://example.invalid/a?demo=opaque-sample)',
                 '![inline](data:image/png;base64,AA==)', '尾行没有换行']
        self.article.write_bytes('\r\n'.join(lines).encode())
        info = self.invoke()
        self.assertEqual(info['本地图片数'], 1)
        self.assertEqual(info['引用位置'][0]['行'], [2, 10, 12])
        self.assertEqual(info['跳过外链和内嵌图'], 2)
        self.assertFalse(info['待处理'])
        self.apply(self.preview())
        lines[1] = lines[1].replace('a.png', LINK)
        lines[9] = lines[9].replace('./a.png', LINK)
        lines[11] = lines[11].replace('a.png', LINK)
        self.assertEqual(self.output.read_bytes(), '\r\n'.join(lines).encode())

    def test_code_within_lists_and_html(self):
        for prefix, end in [('- ', '  '), ('123. ', '     '), ('> * ', '>   ')]:
            with self.subTest(prefix=prefix):
                code = [prefix + '```markdown', end + '![demo](a.png)', end + '```', '',
                        '<PRE class="sample">', '<img src="a.png">', '</PRE>',
                        '<code>![demo](a.png)</code>']
                real = '![real](a.png)'
                before = '\n'.join(code + [real])
                self.article.write_text(before)
                self.assertEqual(self.invoke()['引用位置'], [{'序号': 1, '行': [9]}])
                self.apply(self.preview())
                self.assertEqual(self.output.read_text(), '\n'.join(code + [f'![real]({LINK})']))
                self.output.unlink()

    def test_urls_without_map_file(self):
        token = self.invoke('--urls', LINK)['确认码']
        self.invoke('--urls', LINK, '--confirm', token, creates=True)
        self.assertEqual(self.output.read_text(), f'![cover]({LINK})')

    def test_chinese_path_spaces_and_order(self):
        (self.base / '海 边.png').write_bytes(png(25))
        self.article.write_bytes('![海](<海 边.png>)\n![a](a.png)\n![海](海%20边.png)'.encode())
        info = self.invoke()
        self.assertEqual(info['本地图片数'], 2)
        self.assertEqual([(item['序号'], item['行']) for item in info['引用位置']],
                         [(1, [1, 3]), (2, [2])])
        self.mapping.write_text(json.dumps({'1': LINK, '2': LINK.replace('/a.', '/b.')}))
        self.apply(self.preview())
        result = self.output.read_text(encoding='utf-8')
        self.assertEqual(result.count(LINK), 2)
        self.assertIn('![a](https://cdn.example.com/b.png)', result)

    def test_relative_path_map_preserves_order_and_bytes(self):
        (self.base / '海 边.png').write_bytes(png(55))
        photo = 'https://cdn.example.com/photo.png'
        self.mapping.write_text(json.dumps({'./a.png': LINK, './海%20边.png': photo}))
        body = '\ufeff![海](<海 边.png> "标题")\r\n<img src="海 边.png">\r\n![船](a.png)'
        self.article.write_bytes(body.encode())
        result = self.apply(self.preview())
        self.assertEqual(result['替换处数'], 3)
        self.assertEqual(self.output.read_bytes(), body.replace('海 边.png', photo)
                         .replace('a.png', LINK).encode())

    def test_path_mapping_requires_exact_unique_coverage(self):
        (self.base / 'b.png').write_bytes(png(11))
        self.article.write_text('![a](a.png)\n![b](b.png)')
        for keys in (['1', 'b.png'], ['a.png'], ['a.png', 'b.png', 'other.png'],
                     ['a.png', './a.png', 'b.png'], ['a.png', '%61.png', 'b.png'],
                     ['a.png', 'a.png', 'b.png'], ['a.png', '../b.png'],
                     ['a.png', str(self.base / 'b.png')]):
            with self.subTest(keys=keys):
                self.mapping.write_text('{' + ','.join(json.dumps(k) + ':"' + LINK + '"'
                                                       for k in keys) + '}')
                self.invoke('--map', self.mapping, ok=False)
        self.mapping.write_text(json.dumps({'a.png': LINK, 'b.png': LINK.replace('a.', 'c.')}))
        ticket = self.preview()
        self.mapping.write_text(json.dumps({'a.png': LINK, 'b.png': LINK.replace('a.', 'b.')}))
        self.apply(ticket, ok=False)

    def test_different_images_cannot_share_a_target(self):
        (self.base / 'b.png').write_bytes(png(1))
        self.article.write_bytes(b'![a](a.png)\n![b](b.png)')
        self.mapping.write_text(json.dumps({'a.png': LINK, 'b.png': LINK}))
        for args in [('--urls', LINK, LINK), ('--map', self.mapping)]:
            result = json.loads(self.invoke(*args, ok=False))
            self.assertIn('同一目标直链', result['错误'])
            self.assertNotIn('确认码', result)
        (self.base / 'b.png').write_bytes(self.picture.read_bytes())
        self.assertEqual(self.apply(self.preview())['替换处数'], 2)

    def test_linked_reference_thumbnail(self):
        body = '[![封面][pic]](https://example.com/post)\n'
        self.article.write_text(body)
        self.assertIn('缺少定义', self.invoke(ok=False))
        self.article.write_text(body + '[pic]: <a.png> "图注"')
        row = self.invoke()['引用位置'][0]
        self.assertEqual(row['逐处对应'], [{'使用行':[1], '地址行':2, '类型':'引用定义'}])
        self.apply(self.preview())
        self.assertEqual(self.output.read_text(), body + f'[pic]: <{LINK}> "图注"')

    def test_inline_backticks_and_html_literals(self):
        body = ('```![demo](missing.png)```\n'
                '>     ![example](missing.png)\n'
                '<script>const s = "![a](a.png)"</script>\n'
                '<textarea>![a](a.png)</textarea>\n'
                '<style>/* ![a](a.png) */</style>\n')
        self.article.write_text(body + '![real](a.png)')
        self.assertEqual(self.invoke()['引用位置'], [{'序号':1, '行':[6]}])
        self.apply(self.preview())
        self.assertEqual(self.output.read_text(), body + f'![real]({LINK})')

    def test_preserve_bom_and_lone_cr(self):
        body = '\ufeff# Demo\r![a](a.png)\r![b][pic]\r[pic]: a.png\r`![demo](missing.png)`\r'
        self.article.write_bytes(body.encode())
        row = self.invoke()['引用位置'][0]
        self.assertEqual(row['行'], [2, 4])
        self.assertEqual(row['使用行'], [2, 3])
        self.apply(self.preview())
        self.assertEqual(self.output.read_bytes(), body.replace('a.png', LINK).encode())

    def test_reference_definition_and_usage_lines(self):
        source = ('![甲][id]\n![乙][ID]\n![丙](a.png)\n[id]: ./a.png "说明"\n'
                  '![id]\n![外][other]\n[other]: https://cdn.example.com/p?x=opaque-sample')
        self.article.write_text(source)
        result = self.invoke()
        self.assertEqual(result['引用位置'], [{'序号':1, '行':[3,4], '使用行':[1,2,3,5],
            '逐处对应': [{'使用行':[3], '地址行':3, '类型':'直接地址'},
                          {'使用行':[1,2,5], '地址行':4, '类型':'引用定义'}]}])
        self.assertEqual(result['跳过行'], [7])
        self.assertEqual(result['跳过外链和内嵌图'], 1)
        self.assertEqual(self.apply(self.preview())['替换处数'], 2)
        self.assertEqual(self.output.read_text(), source.replace('./a.png', LINK).replace('(a.png)', f'({LINK})'))

    def test_one_file_multiple_definitions_and_direct_src(self):
        self.article.write_text('![A][a]\n<img src="a.png">\n![B][b]\n[b]: a.png\n[a]: ./a.png')
        preview = self.invoke('--map', self.mapping)
        self.assertEqual(preview['替换处数'], 3)
        self.assertEqual(preview['引用位置'][0]['逐处对应'], [
            {'使用行':[2], '地址行':2, '类型':'直接地址'},
            {'使用行':[3], '地址行':4, '类型':'引用定义'},
            {'使用行':[1], '地址行':5, '类型':'引用定义'}])
        self.apply(preview['确认码'])
        self.assertEqual(self.output.read_text().count(LINK), 3)

    def test_undefined_and_duplicate_definitions(self):
        self.article.write_text('![x][absent]\n![y][a]\n[a]: a.png\n[A]: ./a.png')
        info = json.loads(self.invoke('--map', self.mapping, ok=False))
        problems = info['待处理']
        self.assertEqual([v['行'] for v in problems], [1, 3, 4])
        self.assertIn('缺少定义', problems[0]['原因'])
        self.assertTrue(all('定义重复' in p['原因'] for p in problems[1:]))
        self.assertNotIn('确认码', info)

    def test_bare_spaces_need_escaping(self):
        (self.base / '海 边.png').write_bytes(png(55))
        self.article.write_text('![x](海 边.png "标题")\n![y][id]\n[id]: 海 边.png\n'
                                '![z](海%20边.png)\n<img src="海 边.png">')
        info = json.loads(self.invoke(ok=False))
        self.assertEqual([x['行'] for x in info['待处理']], [1,3])
        self.assertTrue(all('%20' in x['原因'] for x in info['待处理']))
        self.assertEqual(info['引用位置'][0]['行'], [4,5])

    def test_multiline_code(self):
        self.article.write_bytes(b'example `<code>` ``abc\r\n![x](missing.png)\r\n` xyz``\r\n![y](a.png)')
        self.assertEqual(self.invoke()['引用位置'], [{'序号':1,'行':[4]}])
        self.apply(self.preview())
        self.assertEqual(self.output.read_bytes(), self.article.read_bytes().replace(b'a.png', LINK.encode()))

    def test_shared_reference_cannot_rewrite_normal_link(self):
        self.article.write_bytes(b'![cover][pic]\n[normal][pic]\n[pic]: a.png\n')
        self.invoke('--map', self.mapping, ok=False)

    def test_invalid_sources(self):
        (self.base / 'notes.txt').write_bytes(b'notes')
        (self.base / 'fake.png').write_bytes(b'plain text')
        (self.root / 'other.png').write_bytes(png())
        (self.base / 'alias.png').symlink_to(self.root / 'other.png')
        for source in ('', ' ', 'notes.txt', 'fake.png', 'missing.png',
                       '../other.png', '%2e%2e/other.png', 'alias.png'):
            with self.subTest(source=source):
                self.article.write_bytes(f'![bad]({source})'.encode())
                self.invoke(ok=False)
                self.invoke('--map', self.mapping, ok=False)

    def test_bad_maps(self):
        for data in ({}, {'2': LINK}, {'1': LINK, '2': LINK}, {'1': 'http://example.com/p.png'},
                     {'1': 'https://user:opaque-sample@example.com/p.png'},
                     {'1': LINK+'?signature=opaque-sample'}, {'1': 5}, []):
            with self.subTest(data=data):
                self.mapping.write_text(json.dumps(data))
                self.invoke('--map', self.mapping, ok=False)
        self.mapping.write_bytes(b'{')
        self.invoke('--map', self.mapping, ok=False)

    def test_confirmation_binds_inputs(self):
        for item, new in [(self.picture, png(220)), (self.article, b'# changed\n![a](a.png)'),
                          (self.mapping, b'{"1":"https://cdn.example.com/new.png"}')]:
            with self.subTest(item=item.name):
                before = item.read_bytes()
                token = self.preview()
                item.write_bytes(new)
                self.apply(token, ok=False)
                item.write_bytes(before)

    def test_no_overwrite(self):
        token = self.preview()
        self.invoke('--confirm', token, ok=False)
        self.apply('invalid', ok=False)
        self.apply(token)
        self.assertEqual(self.output.read_bytes(), f'![cover]({LINK})'.encode())
        self.apply(token, ok=False)

    def test_output_symlink(self):
        token = self.preview()
        other = self.root / 'other.md'
        other.write_bytes(b'unchanged')
        self.output.symlink_to(other)
        self.apply(token, ok=False)


if __name__ == '__main__':
    unittest.main()
