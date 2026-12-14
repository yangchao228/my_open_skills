"""Exercise the two bundled maps on the exact release archive without installation."""
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

from test_release import RUN
from fixture import hashes, verify


def review(script, article, *args, status=0):
    result = subprocess.run([sys.executable, '-I', '-B', '-c', RUN, script, article, *args],
                            env={}, cwd=article.parent, capture_output=True, timeout=10)
    assert result.returncode == status, result
    return json.loads(result.stdout)


def trial(kit, table):
    with TemporaryDirectory() as d:
        folder = Path(d)
        article = folder / 'trial/tour.md'
        script = folder / 'xingzhi-md-img-r2/scripts/check.py'
        with zipfile.ZipFile(kit) as z:
            with zipfile.ZipFile(io.BytesIO(z.read('离线试用.zip'))) as data:
                data.extractall(article.parent)
            with zipfile.ZipFile(io.BytesIO(z.read(kit.name.replace('-materials-', '-')))) as code:
                code.extractall(folder)
        initial = hashes(article.parent)
        issues = review(script, article.with_name('check.md'), status=2)
        assert [x['行'] for x in issues['待处理']] == [14,15,16,17]
        args = ['--map', article.with_name(table)]
        preview = review(script, article, *args)
        assert preview['引用位置'][1]['行'] == [4, 8]
        assert preview['引用位置'][1]['使用行'] == [4, 6]
        assert preview['引用位置'][1]['逐处对应'] == [
            {'使用行':[4], '地址行':4, '类型':'直接地址'},
            {'使用行':[6], '地址行':8, '类型':'引用定义'}]
        assert preview['跳过行'] == [9] and preview['替换处数'] == 4
        assert hashes(article.parent) == initial
        saved = review(script, article, *args, '--confirm', preview['确认码'])
        assert saved['已核对新稿'] and saved['替换处数'] == 4
        error = review(script, article, *args, status=2)
        assert '同名' in error['错误']
        verify(article.parent, initial)
        return (article.parent / 'tour.linked.md').read_bytes()


if __name__ == '__main__':
    kit = Path(sys.argv[1])
    assert trial(kit, 'links.json') == trial(kit, 'paths.json')
