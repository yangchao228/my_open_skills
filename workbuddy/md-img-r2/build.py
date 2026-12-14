"""Build the free WorkBuddy archive from an explicit file list, entirely offline."""
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

BASE = Path(__file__).resolve().parent
DIST = BASE / 'dist'
SLUG = 'xingzhi-md-img-r2'
SRC = BASE / SLUG
RUNTIME = ('SKILL.md', 'scripts/check.py', 'references/demo.md', 'references/LICENSE.txt')


def check(ok, label):
    if not ok:
        raise ValueError(label)


def checked_meta():
    cfg = json.loads((BASE / 'skill.json').read_bytes())
    repo = BASE.parents[1]
    check(cfg['slug'] == SLUG and cfg['price'] == 0 and cfg['platform'] == 'WorkBuddy',
          'Check the free WorkBuddy listing')
    check(repo / cfg['source_dir'] == SRC and cfg['entry'] == 'SKILL.md', 'Invalid source')
    check((repo / cfg['derived_from'] / 'SKILL.md').is_file(), 'Missing upstream entry')
    check((SRC / 'references/LICENSE.txt').read_bytes() == (repo / 'LICENSE').read_bytes(),
          'Check MIT attribution')
    before, yaml, body = (SRC / 'SKILL.md').read_text(encoding='utf-8').split('---\n', 2)
    check(not before and '@references/demo.md' in body and 'scripts/check.py' in body,
          'Missing runtime references')
    meta = json.loads(subprocess.check_output(
        ['ruby', '-ryaml', '-rjson', '-e', 'puts JSON.generate(YAML.safe_load(STDIN.read))'],
        input=yaml.encode()))
    for key in ('name', 'display_name', 'display_name_en', 'description', 'description_zh',
                'description_en', 'author', 'version'):
        check(isinstance(meta[key], str) and meta[key].strip(), key)
    check(meta['name'] == SLUG and meta['author'] == '行之' and
          meta['display_name'] == '行之 · Markdown 图片助手' and
          meta['display_name_en'] == cfg['title'], 'Check display names')
    check(meta['version'] == cfg['version'] and re.fullmatch(r'\d+\.\d+\.\d+', meta['version']),
          'Mismatched version')
    for lang in ('zh', 'en'):
        examples = meta['examples_' + lang]
        check(isinstance(examples, list) and len(examples) == len(set(examples)) == 3 and
              all(isinstance(x, str) and x.strip() for x in examples), 'Check example prompts')
    return meta


def archive(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for name, data in files.items():
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(buffer) as z:
        check(z.testzip() is None and z.namelist() == list(files) and
              all(z.read(k) == v for k, v in files.items()), 'Archive mismatch')
    return buffer.getvalue()


def build():
    meta = checked_meta()
    files = {}
    for name in RUNTIME:
        path = SRC / name
        check(path.is_file() and path.resolve() == path, name)
        data = path.read_bytes()
        check(not re.search(r'/Users/|/private/tmp/|R2_SECRET|公众号|github\.com/|AKIA|os\.environ|'
                            r'requests\.|urllib\.request|os_[a-f0-9]{16}|\.env\b', data.decode()), name)
        if path.suffix == '.py':
            compile(data, name, 'exec')
        files[f'{SLUG}/{name}'] = data
    data = archive(files)
    check(len(data) < 3_000_000, 'Code ZIP exceeds size limit')
    DIST.mkdir(exist_ok=True)
    target = DIST / f"{SLUG}-{meta['version']}.zip"
    target.write_bytes(data)
    print(target.name, len(data), sha256(data).hexdigest())
    return target


if __name__ == '__main__':
    build()
