"""Observe the public CLI using disposable fixtures and an empty home, without R2 keys."""
from pathlib import Path
import subprocess as sp, sys, base64, json, os, tempfile, shutil
skill=Path(sys.argv[1]).resolve()
print(next(line for line in (skill/'SKILL.md').read_text().splitlines() if line.startswith('version:')))
check = '--check' in sys.argv
failures = []
seen = set()
# Exit code, number of distinct valid files, number of issues, terminal diagnostics.
expected_runs = {
    'no_file': (1, 0, 0, 'Target not found'),
    'example_without_images': (2, 0, 3, 'cover.png', 'diagram.png', 'architecture.png'),
    'example_complete': (0, 3, 0, 'placeholder', 'not verified'),
    'no_confirm': (1, 0, 0, '--confirm-upload'),
    'no_R2': (2, 3, 1, 'R2_ACCOUNT_ID', 'R2_ENDPOINT', 'R2_BUCKET', 'R2_PUBLIC_BASE_URL',
              'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY'),
    'map_preview': (0, 3, 0, 'https://img.example.com/md-assets/cover.png'),
    'map_apply': (0, 3, 0, 'article.md.bak'),
    'rescan': (0, 0, 0, 'skipped_remote=4', 'not verified'),
    'second_apply': (0, 3, 0, 'article.md.bak.1'),
    'draft': (2, 1, 1, 'Line 4', 'images/missing.png', '2, 3'),
    'fixed': (0, 2, 0, 'references=3'),
    'code': (0, 0, 0, 'No image'),
    'inline': (0, 0, 0, 'No image'),
    'bad': (2, 0, 1, 'signature', 'bad.png'),
    'empty': (0, 0, 0, 'No image'),
    'unknown': (2, 0, 1, 'unbound', 'undefined'),
    'remote': (0, 0, 0, 'not verified'),
    'spaced': (2, 0, 1, 'images/封 面.png', '%20'),
    'ref': (2, 0, 1, 'duplicate', '3, 4'),
    'code_rewrite': (0, 0, 0, 'No image'),
    'conflict': (2, 1, 1, 'conflict', '1, 2'),
    'incomplete': (0, 1, 0, 'references=2'),
}
tmp=tempfile.TemporaryDirectory()
root=Path(tmp.name).resolve()
original_cwd=Path.cwd()
home=root/'home'
home.mkdir()
os.chdir(root)
env=dict(PATH=os.environ['PATH'],HOME=str(home))
doc=(skill/'examples/minimal-input.md').read_text()
def block(lang):
    return doc.split(chr(96)*3+lang+'\n')[1].split(chr(96)*3)[0]
def run(label,f,*flags):
    before=f.read_bytes() if f.exists() else None
    report=Path(str(f)+'.image-publish-plan.json')
    p=sp.run(['bash',str(skill/'run.sh'),str(f),*flags],env=env,capture_output=True,text=True)
    j=json.loads(report.read_text()) if report.exists() and p.returncode != 1 else {}
    print(label,p.returncode,(p.stdout+p.stderr).strip().replace('\n',' ').replace(str(root),'<demo>'), 'changed=',f.exists() and before!=f.read_bytes())
    if j.get('issues'):print(' ',j['issues'])
    if check:
        seen.add(label)
        code, count, issues, *messages = expected_runs[label]
        after = f.read_bytes() if f.exists() else None
        valid = (p.returncode == code and len(j.get('planned', [])) == count
                 and len(j.get('issues', [])) == issues
                 and all(msg in p.stdout+p.stderr for msg in messages))
        if label in ('map_apply', 'second_apply'):
            wanted = before.decode()
            for source, target in mapping.items():
                wanted = wanted.replace(source, target)
            valid &= after == wanted.encode() and Path(j.get('backup', 'missing')).is_file()
            valid &= Path(str(f)+'.bak').read_text() == block('md')
            if label == 'second_apply':
                valid &= Path(str(f)+'.bak.1').is_file() and Path(str(f)+'.bak.1').read_bytes() == before
        elif label == 'incomplete':
            valid &= after.decode() == '![A](https://cdn.example.com/a.png)\n![B](https://cdn.example.com/a.png)\n'
        else:
            valid &= before == after
            if label not in ('rescan',):
                valid &= not list(f.parent.glob(f.name+'.bak*'))
        if label == 'draft':
            valid &= j['issues'][0].get('line') == 4 and j['planned'][0].get('lines') == [2,3]
        if label == 'example_complete':
            valid &= all(item['planned_url'] is None for item in j['planned'])
        if label == 'map_preview':
            valid &= j.get('mode') == 'preview-url-map'
            valid &= {item['planned_url'] for item in j['planned']} == set(mapping.values())
        if not valid:
            failures.append(label)
    return j
png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
f=Path('article.md')
run('no_file',f)
f.write_text(block('md'))
run('example_without_images',f)
Path('images').mkdir()
mapping=json.loads(block('json'))
for path in mapping: Path(path).write_bytes(png)
j=run('example_complete',f)
print(j['planned'][0])
run('no_confirm',f,'--apply')
run('no_R2',f,'--apply','--confirm-upload')
print('backup after blocked upload',Path('article.md.bak').exists())
m=Path('map.json')
m.write_text(json.dumps(mapping))
run('map_preview',f,'--url-map',str(m))
flags=['--apply','--confirm-write','--url-map',str(m)]
run('map_apply',f,*flags)
original=block('md')
expected=original
for src,dst in mapping.items(): expected=expected.replace(src,dst)
backup=Path('article.md.bak')
print('exact replacement',f.read_text()==expected,'backup matches',backup.read_text()==original)
run('rescan',f)
shutil.copy2(backup,f)
print('manual restore matches',f.read_text()==original)
f.write_text(original+'\nEdited.\n')
run('second_apply',f,*flags)
print('original backup retained',backup.read_text()==original)
Path('images/封 面.png').write_bytes(png)
Path('bad.png').write_text('plain text')
g=Path('中文 草稿.md')
text='''# 旅行
![封面](<images/封 面.png>)
![重复](images/封%20面.png)
![缺图](images/missing.png)
![外链](https://example.invalid/missing.png)
'''
g.write_text(text)
run('draft',g)
Path('images/missing.png').write_bytes(png)
print('fixed',run('fixed',g)['planned'])
cases={'code':'~~~md\n![demo](missing.png)\n~~~\n','inline':chr(96)+'![demo](missing.png)'+chr(96),'bad':'![坏图](bad.png)','empty':'# 空白','unknown':'![缺定义][unbound]','remote':'![外链](https://example.invalid/missing.png)','spaced':'![cover](images/封 面.png)','ref':'![a][foo]\n\n[foo]: images/cover.png\n[foo]: images/diagram.png'}
for k,v in cases.items():
    path=Path(k+'.md')
    path.write_text(v)
    run(k,path)
h=Path('tutorial.md')
sample='~~~md\n![demo](./images/cover.png)\n~~~\n'
h.write_text(sample)
run('code_rewrite',h,*flags)
print('code after',h.read_text())

dup=Path('aliases.md')
dup.write_text('![A](images/cover.png)\n![B](./images/cover.png)\n')
m.write_text(json.dumps({'images/cover.png':'https://cdn.example.com/a.png','./images/cover.png':'https://cdn.example.com/b.png'}))
run('conflict',dup,*flags)
print('conflict output',dup.read_text())
dup.write_text('![A](images/cover.png)\n![B](./images/cover.png)\n')
m.write_text(json.dumps({'images/cover.png':'https://cdn.example.com/a.png'}))
run('incomplete',dup,*flags)

os.chdir(original_cwd)
tmp.cleanup()

if check:
    if failures or seen != set(expected_runs) or len(seen) != 22:
        raise SystemExit(f"Failed: {failures}, missing: {set(expected_runs)-seen}")
    print("PASS 22/22 first-run scenarios")
